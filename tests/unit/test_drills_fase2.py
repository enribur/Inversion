"""Simulacros preregistrados de la Fase 2 (config/preregistro_fase2.yaml, `simulacros`).

Un test por fallo, con la acción comprometida en el preregistro. El escenario: el runtime real
recorre un mercado sintético hasta un plan mensual con órdenes; al día siguiente se envía al
bróker simulado con todos los guardarraíles delante (`runtime.submit`), con el verificador en un
proceso aparte.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime, timedelta
from typing import Any

import pandas as pd
import pytest
import sqlalchemy as sa
import yaml
from test_orders_runtime import IDS, _market

from inversion.backtest.config import load_costs, load_tax
from inversion.backtest.engine import decision_as_of
from inversion.backtest.market import Bar, Market
from inversion.backtest.synthetic import pit_reader
from inversion.core.config import config_dir
from inversion.db.schema import (
    alert,
    decision_input,
    guard_event,
    instrument,
    order_plan,
    order_submission,
    portfolio_event,
    quality_issue,
    risk_decision,
)
from inversion.guard import killswitch as K
from inversion.portfolio.ledger import load, replay
from inversion.risk.risk_engine import month_key
from inversion.risk.system import load_system
from inversion.runtime.daily import Context, run_day
from inversion.runtime.submit import PaperBroker, submit_plan
from inversion.runtime.twin import run_twin

SYS = load_system()
TAX, COSTS = load_tax(), load_costs()
CFG = K.load_guard_config()
A = "paper"
_PRE = yaml.safe_load((config_dir() / "preregistro_fase2.yaml").read_text("utf-8"))
DRILLS = {d["fallo"] for d in _PRE["puerta"][3]["simulacros"]}


def _db() -> sa.Engine:
    eng = sa.create_engine("sqlite://")
    for t in (instrument, portfolio_event, risk_decision, order_plan, order_submission,
              guard_event, alert, decision_input, quality_issue):  # fmt: skip
        t.create(eng)
    return eng


def _ctx(market: Market, **kw: Any) -> Context:
    days = market.sessions(date(1900, 1, 1), date(2100, 1, 1))
    import numpy as np

    tables = {month_key(d): np.zeros(len(SYS.steps)) for d in days}
    return Context(market, pit_reader(market), IDS, COSTS, TAX, tables, guard=CFG, **kw)


class Setup:
    """Runtime hasta un plan con órdenes (día P); bróker simulado con lo mismo que el libro."""

    def __init__(self) -> None:
        self.market, rets = _market()
        self.days = sorted(rets)
        probe = _db()
        outs = run_twin(probe, A, SYS, _ctx(self.market), self.days[:140], 100.0, 250.0)
        p = max(i for i, o in enumerate(outs) if o.plan is not None and o.plan.orders
                and len({x.side for x in o.plan.orders}) >= 1 and i > 60)  # fmt: skip
        self.plan_day, self.today = self.days[p], self.days[p + 1]
        self.db = _db()
        run_twin(self.db, A, SYS, _ctx(self.market), self.days[: p + 1], 100.0, 250.0)
        with self.db.connect() as conn:
            st = replay(load(conn, A, decision_as_of(self.plan_day)), TAX)
        sym = {IDS[c]: s for c, s in SYS.instruments.items()}
        self.broker = PaperBroker({sym[i]: q for i, q in st.positions().items()}, st.cash)
        self.now = decision_as_of(self.plan_day) + timedelta(hours=10)

    def submit(self, market: Market | None = None, day: date | None = None,
               prev: date | None = None, now: datetime | None = None) -> Any:  # fmt: skip
        # Como en producción: conexión sin begin() exterior y un commit por cambio de estado.
        with self.db.connect() as conn:
            out = submit_plan(conn, A, SYS, self.broker, market or self.market, IDS,
                              day or self.today, prev or self.plan_day, now or self.now, CFG,
                              TAX, durable=conn.commit)  # fmt: skip
            conn.commit()
            return out

    def rows(self, table: sa.Table) -> list[dict[str, Any]]:
        with self.db.connect() as conn:
            return [dict(r) for r in conn.execute(sa.select(table)).mappings()]


@pytest.fixture(scope="module")
def base() -> Setup:
    return Setup()


@pytest.fixture
def s(base: Setup) -> Setup:
    """Cada simulacro con su propia base de datos (copia del escenario) y su bróker."""
    import copy

    new = copy.copy(base)
    new.db = _db()
    with base.db.connect() as src, new.db.begin() as dst:
        for t in (portfolio_event, risk_decision, order_plan, order_submission, guard_event,
                  alert):  # fmt: skip
            rows = [dict(r) for r in src.execute(sa.select(t)).mappings()]
            if rows:
                dst.execute(t.insert(), rows)
    new.broker = copy.deepcopy(base.broker)
    return new


def _scaled(market: Market, day: date, cls: str, factor: float) -> Market:
    iid = IDS[cls]
    bars = {i: dict(b) for i, b in market.bars.items()}
    b = bars[iid][day]
    bars[iid][day] = Bar(b.open, b.close * factor, b.volume)
    return replace(market, bars=bars)


def _alive(conn: sa.Connection, day: date, at: datetime) -> None:
    """El proceso diario corrió para `day`: señal de vida y decisión del Risk Engine."""
    K.heartbeat(conn, A, at)
    conn.execute(risk_decision.insert().values(
        account=A, day=day, month=None, step=0, targets={}, emergency=False, abstain=None,
        vetoes=[], changed=False, reason="simulacro", config_sha="0" * 64))  # fmt: skip


def test_every_preregistered_drill_has_a_test() -> None:
    names = {n.removeprefix("test_drill_") for n in globals() if n.startswith("test_drill_")}
    assert names == DRILLS


def test_normal_day_sends_the_plan(s: Setup) -> None:
    out = s.submit()
    assert out.blocked is None and out.sent and s.broker.calls == len(out.sent)


def test_drill_precio_absurdo(s: Setup) -> None:
    sym_cls = next(o["asset_class"] for o in s.rows(order_plan)[-1]["orders"])
    out = s.submit(market=_scaled(s.market, s.plan_day, sym_cls, 10.0))
    assert not out.sent and s.broker.calls == 0
    assert any("anómalo" in r for r in out.reasons)
    assert {r["status"] for r in s.rows(order_submission)} == {"vetada"}


def test_drill_datos_desactualizados(s: Setup) -> None:
    day = s.today
    ctx = _ctx(
        s.market, data_dates=lambda d: {c: d for c in SYS.classes} | {"oro": d - timedelta(days=7)}
    )
    with s.db.begin() as conn:
        out = run_day(conn, A, SYS, ctx, day)
    assert out.decision.abstain and out.plan is None
    # y se avisa (antes la abstención quedaba solo en la tabla: segunda revisión 2026-12-16, 2)
    assert [a["kind"] for a in s.rows(alert)] == ["abstencion"]


def test_drill_datos_corruptos(s: Setup) -> None:
    day = s.today
    bad = _scaled(s.market, day, "bonos", 0.0001)
    with s.db.begin() as conn:
        out = run_day(conn, A, SYS, _ctx(bad), day)
    assert out.decision.abstain and "bonos" in out.decision.abstain and out.plan is None
    assert any(a["kind"] == "datos_corruptos" for a in s.rows(alert))


def test_drill_discrepancia_motor_verificador(s: Setup) -> None:
    """El motor valoró con otros precios que los que ve el verificador (3 %: no es un salto
    anómalo, pero lo invertido no cuadra): la orden no sale."""
    held = {s.rows(order_plan)[-1]["orders"][0]["asset_class"]} | {
        c for c, i in IDS.items() if s.broker.positions.get(SYS.instruments[c], 0) > 0
    }
    m = s.market
    for c in held:
        m = _scaled(m, s.plan_day, c, 1.03)
    out = s.submit(market=m)
    assert not out.sent and any("discrepancia" in r for r in out.reasons)


def test_drill_orden_duplicada_tras_reinicio(s: Setup) -> None:
    first = s.submit()
    calls = s.broker.calls
    again = s.submit()  # reinicio: se vuelve a lanzar el envío
    assert first.sent and not again.sent and s.broker.calls == calls
    assert set(again.skipped) == set(first.sent)


def test_duplicate_after_a_restart_in_the_middle_of_sending(s: Setup) -> None:
    """Caída entre «enviando» y la respuesta: el bróker sí la recibió. Al reiniciar se pregunta
    por la referencia y no se reenvía."""
    o = s.rows(order_plan)[-1]["orders"][0]
    with s.db.begin() as conn:
        conn.execute(order_submission.insert().values(account=A, order_ref=o["order_ref"],
                                                      day=s.today, status="enviando"))  # fmt: skip
    s.broker.orders[o["order_ref"]] = {"broker_id": "B-previa"}
    out = s.submit()
    assert s.broker.calls == len(s.rows(order_plan)[-1]["orders"]) - 1 - len(out.deferred)
    assert any(r["detail"].startswith("recuperada") for r in s.rows(order_submission)
               if r["detail"])  # fmt: skip


def test_drill_reconciliacion_fallida(s: Setup) -> None:
    sym = next(iter(s.broker.positions))
    s.broker.positions[sym] += 1
    out = s.submit()
    assert not out.sent and out.blocked == "reconciliación fallida" and s.broker.calls == 0
    s.broker.positions[sym] -= 1  # aunque se arregle, sigue congelado hasta el titular
    assert s.submit().blocked.startswith("congelado")
    with s.db.begin() as conn, pytest.raises(PermissionError):
        K.unfreeze(conn, A, "sistema", "intento automático", s.now)
    with s.db.begin() as conn:
        K.unfreeze(conn, A, "titular", "revisado: era un error del simulacro", s.now)
    assert s.submit().sent


def test_drill_perdida_diaria_mayor_4_sigma(s: Setup) -> None:
    """σ ex ante de la cartera de ayer (60 % bolsa con σ diaria del 1 %): −3 % es más de 4σ. Se
    congela SIN RIESGO NUEVO: las compras de clases con riesgo se retienen; las ventas y las compras
    de liquidez siguen (una congelación en plena caída no bloquea las reducciones de la regla)."""
    import numpy as np

    rng = np.random.default_rng(1)
    rets = pd.DataFrame({"eq": rng.normal(0, 0.01, 250), "liq": rng.normal(0, 0.0001, 250)})
    w = {"eq": 0.6, "liq": 0.4}
    why = K.daily_loss(-0.03, w, rets, CFG)
    assert why and "ex ante" in why
    assert K.daily_loss(-0.01, w, rets, CFG) is None  # dentro de lo esperable
    assert K.daily_loss(-0.03, w, rets.iloc[:30], CFG) is None  # sin historia suficiente
    with s.db.begin() as conn:
        K.freeze(conn, A, why, s.now, K.RISK)
    out = s.submit()
    plan = s.rows(order_plan)[-1]["orders"]
    liquid = {SYS.instruments[c] for c in SYS.classes if SYS.limit_class[c].value == "liquidez"}
    sym = {IDS[c]: SYS.instruments[c] for c in SYS.classes}
    allowed = {o["order_ref"] for o in plan if o["side"] < 0 or sym[o["instrument_id"]] in liquid}
    # El plan del escenario tiene venta y compra de mon; la compra espera a que se ejecute la venta
    # que la paga (auditoría, I2).
    assert set(out.sent) | set(out.deferred) == allowed and allowed
    held = [r for r in s.rows(order_submission) if r["status"] == "vetada"]
    assert all("sin riesgo nuevo" in r["detail"] for r in held)


def test_drill_broker_caido(s: Setup) -> None:
    s.broker.down = True
    out = s.submit()
    assert not out.sent and "bróker caído" in (out.blocked or "")
    assert any(a["kind"] == "broker_caido" for a in s.rows(alert))
    with s.db.connect() as conn:
        assert K.frozen(conn, A) is None  # no congela: reintenta en la siguiente ventana
    s.broker.down = False
    nxt = s.days[s.days.index(s.today) + 1]
    with s.db.begin() as conn:
        _alive(conn, s.today, s.now + timedelta(days=1))
    retry = s.submit(day=nxt, prev=s.today, now=s.now + timedelta(days=1))
    assert retry.sent


def test_drill_sin_senal_de_vida(s: Setup) -> None:
    """El proceso diario no corrió para la sesión anterior (última señal: el día del plan): al día
    siguiente no se envía nada."""
    nxt = s.days[s.days.index(s.today) + 1]
    out = s.submit(day=nxt, prev=s.today, now=decision_as_of(s.today) + timedelta(hours=10))
    assert not out.sent and "hombre muerto" in (out.blocked or "") and s.broker.calls == 0
    assert any(a["kind"] == "hombre_muerto" for a in s.rows(alert))


def test_a_fresh_heartbeat_without_yesterdays_decision_blocks(s: Setup) -> None:
    """Auditoría 2026-12-08, O1: en la cuenta del bróker se decide la mañana siguiente; si hoy
    falla la importación, la señal de vida de ayer sigue dentro del plazo. Sin la decisión de la
    sesión anterior no se envía."""
    nxt = s.days[s.days.index(s.today) + 1]
    with s.db.begin() as conn:
        K.heartbeat(conn, A, decision_as_of(s.today) - timedelta(hours=12))  # mañana de ayer
    out = s.submit(day=nxt, prev=s.today, now=decision_as_of(s.today) + timedelta(hours=12))
    assert not out.sent and "sin decisión" in (out.blocked or "") and s.broker.calls == 0


def test_drill_tasa_de_rechazos(s: Setup) -> None:
    with s.db.begin() as conn:
        for n in range(CFG.max_rejections - 1):
            row = {"account": A, "order_ref": f"vieja-{n}", "day": s.plan_day,
                   "status": "rechazada"}  # fmt: skip
            conn.execute(order_submission.insert().values(**row))
    s.broker.reject = True
    out = s.submit()
    assert not out.sent and out.reasons
    with s.db.connect() as conn:
        assert "rechazos" in (K.frozen(conn, A) or "")


def test_a_contribution_after_the_cutoff_does_not_freeze(s: Setup) -> None:
    """Una transferencia llega hoy (después del extracto de ayer): la conciliación compara a la
    misma hora de corte, así que no congela; la caja de más no se invierte hasta el plan
    siguiente, como en el motor."""
    s.broker.deposit(250.0)
    out = s.submit()
    assert out.blocked is None and out.sent
    with s.db.connect() as conn:
        assert K.frozen(conn, A) is None


def test_buys_are_sized_at_the_limit_price() -> None:
    """El bróker comprueba la caja con el límite (cierre + 1 %), no con el cierre: una compra que
    usa toda la caja al cierre se recorta una acción; lo que sale cabe siempre con sus costes."""
    from inversion.portfolio.ledger import Event, Kind
    from inversion.runtime.submit import SubmitOutcome, _size_to_limit

    day = date(2027, 3, 1)
    ev = Event(A, "ap", Kind.APORTACION, day, decision_as_of(day), 500.0)
    state = replay([ev], TAX)
    orders = [{"ref": "c", "symbol": "EUNL.XETRA", "side": 1, "qty": 5.0, "limit_eur": 99.0 * 1.01}]
    out = SubmitOutcome(day)
    with _db().begin() as conn:
        _size_to_limit(orders, {}, [], [], conn, A, 500.0, state, [ev], day, TAX, out)
    assert out.adjusted == {"c": (5.0, 4.0)} and orders[0]["qty"] == 4.0


def test_unfilled_day_limit_orders_are_resent_daily_until_the_window_ends(s: Setup) -> None:
    """Preregistro 2.7d: limitada del día (en sesión: IBKR no admite LOC). Sin ejecutar, al día
    siguiente se reenvía con los mismos títulos, el límite sobre el nuevo cierre y otra referencia
    de bróker; el mismo día no se reenvía; pasada la quinta sesión tras el plan, caduca."""
    first = s.submit()
    assert first.sent
    rows = [r for r in s.rows(order_submission) if r["status"] == "enviada"]
    assert all(r["order"]["tif"] == "DAY" and r["order"]["good_till"] == str(s.today)
               for r in rows)  # fmt: skip
    calls = s.broker.calls
    assert not s.submit().sent and s.broker.calls == calls  # mismo día: no se reenvía
    nxt = s.days[s.days.index(s.today) + 1]
    with s.db.begin() as conn:
        _alive(conn, s.today, s.now + timedelta(days=1))
    again = s.submit(day=nxt, prev=s.today, now=s.now + timedelta(days=1))
    assert set(again.sent) == set(first.sent), again
    new = {r["order_ref"]: r["order"] for r in s.rows(order_submission)
           if r["status"] == "enviada" and r["day"] == nxt}  # fmt: skip
    old = {r["order_ref"]: r["order"] for r in rows}
    for ref, o in new.items():
        assert o["qty"] == old[ref]["qty"] and o["broker_ref"] != old[ref]["broker_ref"]
        assert o["good_till"] == str(nxt)
    late = s.days[s.days.index(s.plan_day) + CFG.retry_sessions + 1]
    prev = s.days[s.days.index(late) - 1]
    with s.db.begin() as conn:
        _alive(conn, prev, decision_as_of(prev))
    assert (
        s.submit(day=late, prev=prev, now=decision_as_of(prev) + timedelta(hours=10)).blocked
        == "plan caducado"
    )


def test_limits_never_leave_the_verifier_collar_after_rounding() -> None:
    """El límite se redondea hacia el cierre: con el collar del 3 % igual a `limite_precio`, un
    redondeo hacia fuera vetaba la orden."""
    import math

    for last in (44.32, 99.99, 0.37, 1234.567, 7.005):
        for side in (1, -1):
            raw = last * (1 + CFG.limit_price * side) * 100
            limit = (math.floor(raw + 1e-9) if side > 0 else math.ceil(raw - 1e-9)) / 100
            assert abs(limit / last - 1) <= 0.03 + 1e-12, (last, side, limit)


def _known_only(market: Market, upto: date) -> Market:
    """El mercado tal como se conoce por la mañana del envío: sin barras de hoy ni posteriores."""
    return replace(market, bars={i: {d: b for d, b in bs.items() if d <= upto}
                                 for i, bs in market.bars.items()})  # fmt: skip


def test_sending_works_with_only_the_prices_known_in_the_morning(s: Setup) -> None:
    """Auditoría 2026-12-04, C1: sin barras de hoy ni futuras, el plan sale en su sesión (calendario
    de las bolsas, no días con precio), como orden del día de hoy."""
    out = s.submit(market=_known_only(s.market, s.plan_day))
    assert out.sent and not out.blocked
    rows = [r for r in s.rows(order_submission) if r["status"] == "enviada"]
    assert rows and all(str(r["order"]["good_till"]) == str(s.today) for r in rows)


def test_a_timeout_mid_batch_does_not_duplicate_with_a_broker_that_accepts_repeated_refs(
    s: Setup,
) -> None:
    """Auditoría, C2-C3: el bróker acepta la orden y no responde (timeout). El intento queda
    registrado (commit antes de llamar), y el reintento pregunta al bróker en vez de reenviar,
    aunque el bróker —como IBKR— acepte referencias repetidas."""
    s.broker.unique_refs, s.broker.timeout_on_call = False, 1
    first = s.submit()
    assert first.blocked and "TimeoutError" in first.blocked
    assert [r["status"] for r in s.rows(order_submission)][-1] == "enviando"
    s.broker.timeout_on_call = None
    s.submit()
    refs = [k.split("#")[0] for k in s.broker.orders]
    assert len(refs) == len(set(refs)), f"orden duplicada en el bróker: {sorted(s.broker.orders)}"
    assert any((r["detail"] or "").startswith("recuperada") for r in s.rows(order_submission))


def test_broker_down_while_sending_is_checked_before_resending(s: Setup) -> None:
    """Auditoría, C3: tras un fallo al enviar, la orden no se reenvía sin preguntar; si el bróker no
    responde ni a la consulta, no sale nada (sin excepción sin capturar, I5)."""
    s.broker.unique_refs, s.broker.timeout_on_call = False, 1
    s.submit()
    from inversion.runtime.submit import BrokerDown

    def no_answer(ref: str) -> Any:
        raise BrokerDown("sin respuesta a la consulta")

    s.broker.find = no_answer  # type: ignore[method-assign]
    calls = s.broker.calls
    out = s.submit()
    assert s.broker.calls == calls  # no se reenvía nada
    assert "bróker caído al consultar" in (out.blocked or "")
    assert any(a["kind"] == "broker_caido" for a in s.rows(alert))


def test_a_buy_paid_by_a_sale_waits_until_the_sale_is_filled(s: Setup) -> None:
    """Auditoría, I2: el escenario vende renta variable y compra monetario con lo obtenido. La
    venta limitada puede no ejecutarse: la compra no sale hasta que se ejecute la venta; si llega la
    última sesión del plazo sin ejecutarse, sale con la caja que haya (sin descubierto)."""
    plan = s.rows(order_plan)[-1]["orders"]
    buy = next(o["order_ref"] for o in plan if o["side"] > 0)
    out = s.submit()
    assert buy in out.deferred and buy not in out.sent
    assert all(o["order_ref"] in out.sent for o in plan if o["side"] < 0)
    last = s.days[s.days.index(s.plan_day) + CFG.retry_sessions]
    prev = s.days[s.days.index(last) - 1]
    with s.db.begin() as conn:
        _alive(conn, prev, decision_as_of(last) - timedelta(hours=12))
    final = s.submit(day=last, prev=prev, now=decision_as_of(prev) + timedelta(hours=10))
    assert buy not in final.deferred
    sent = [
        r for r in s.rows(order_submission) if r["order_ref"] == buy and r["status"] == "enviada"
    ]
    assert final.blocked is None, final.blocked
    # En la última sesión sale con la caja disponible (sin contar la venta pendiente): 2 títulos
    # de monetario caben en los 345 € de caja; el plan pedía más con el producto de la venta.
    assert buy in final.sent and sent
    o = sent[-1]["order"]
    planned = next(x["qty"] for x in plan if x["order_ref"] == buy)
    assert 0 < o["qty"] < planned and o["qty"] * o["limit_eur"] <= s.broker.cash + 1e-6


def test_dead_man_does_not_block_mondays_but_catches_a_missed_session(s: Setup) -> None:
    """Auditoría, I3: viernes 23:00 → lunes 07:00 son 56 h (> 36 h), pero no faltó ninguna sesión:
    no bloquea. Si el proceso no corrió para la sesión anterior, bloquea aunque haya pocas horas."""
    from datetime import UTC

    with s.db.begin() as conn:
        conn.execute(guard_event.delete().where(guard_event.c.kind == "vida"))
        K.heartbeat(conn, A, datetime(2027, 6, 4, 23, 0, tzinfo=UTC))  # viernes
    with s.db.connect() as conn:
        monday = datetime(2027, 6, 7, 7, 0, tzinfo=UTC)
        assert K.dead_man(conn, A, monday, CFG.dead_man_hours, date(2027, 6, 4)) is None
        assert K.dead_man(conn, A, monday, CFG.dead_man_hours) is not None  # la regla antigua
        tuesday = datetime(2027, 6, 8, 7, 0, tzinfo=UTC)
        assert "no corrió" in (K.dead_man(conn, A, tuesday, CFG.dead_man_hours,
                                          date(2027, 6, 7)) or "")  # fmt: skip


def _ibkr(s: Setup, flex: bool) -> Any:
    """El adaptador de IBKR del 2.5 sobre un IBKR falso con la misma cartera que el bróker simulado;
    `flex`: el extracto de cierre se sustituye por la foto (hasta que exista Flex)."""
    from test_ibkr_adapter import CON, FakeIB

    from inversion.broker.ibkr import IbkrBroker, load_ibkr_config

    class WithStatement(IbkrBroker):
        def statement(self, day: date) -> Any:
            return self.snapshot()

    assert set(SYS.instruments.values()) <= set(CON)  # el falso conoce los del sistema
    ib = FakeIB(pos=dict(s.broker.positions), cash={"EUR": s.broker.cash})
    cls = WithStatement if flex else IbkrBroker
    return ib, cls(ib, load_ibkr_config(), list(SYS.instruments.values()),
                   make_contract=lambda x: type("C", (), {"symbol": x})())  # fmt: skip


def test_a_plan_goes_out_through_the_ibkr_adapter_as_day_limit_orders(s: Setup) -> None:
    """Hito 2.5: el circuito real de envío con el adaptador de IBKR: limitadas del día, títulos
    enteros, `orderRef` = referencia de bróker del sistema y límite dentro del collar."""
    ib, s.broker = _ibkr(s, flex=True)
    out = s.submit()
    assert out.blocked is None and out.sent, out
    assert len(ib.placed) == len(out.sent)
    rows = {r["order"]["broker_ref"]: r["order"] for r in s.rows(order_submission)
            if r["status"] == "enviada"}  # fmt: skip
    for _, o in ib.placed:
        assert o.orderType == "LMT" and o.tif == "DAY" and o.totalQuantity == int(o.totalQuantity)
        mine = rows[o.orderRef]
        assert abs(o.lmtPrice / mine["limit_eur"] - 1) < 0.001  # solo el redondeo al tick
        assert (o.action == "BUY") == (mine["side"] > 0)


def test_without_the_flex_statement_nothing_is_sent_to_ibkr(s: Setup) -> None:
    ib, s.broker = _ibkr(s, flex=False)
    out = s.submit()
    assert out.blocked and not out.sent and not ib.placed, out


def test_rejections_already_reviewed_at_a_thaw_do_not_freeze_again(s: Setup) -> None:
    """El titular descongela tras revisar los rechazos: esos no vuelven a congelar en el envío
    siguiente (antes se contaban 20 sesiones y la cuenta se recongelaba a diario); los nuevos,
    sí (segunda revisión independiente 2026-12-16, 1)."""
    t0 = decision_as_of(s.today)
    since = s.days[0]
    with s.db.begin() as conn:
        for n in range(CFG.max_rejections):
            conn.execute(order_submission.insert().values(
                account=A, order_ref=f"r{n}", day=s.today, status="rechazada",
                recorded_at=t0))  # fmt: skip
        assert K.rejections(conn, A, since, CFG)
        K.freeze(conn, A, "tasa de rechazos", t0)
        K.unfreeze(conn, A, "titular", "revisados", t0 + timedelta(hours=1))
        assert K.rejections(conn, A, since, CFG) is None
        for n in range(CFG.max_rejections):
            conn.execute(order_submission.insert().values(
                account=A, order_ref=f"n{n}", day=s.today, status="rechazada",
                recorded_at=t0 + timedelta(hours=2)))  # fmt: skip
        assert K.rejections(conn, A, since, CFG)


def test_the_configured_price_age_reaches_the_context(tmp_path: Any) -> None:
    """`datos.antiguedad_maxima_sesiones` de config/operacion.yaml se lee (antes se ignoraba y
    regía siempre 0); un valor no entero o negativo no arranca."""
    import shutil

    shutil.copy(config_dir() / "operacion.yaml", tmp_path / "operacion.yaml")
    assert K.load_guard_config(tmp_path).max_age_sessions == 0
    for bad in ("-1", "1.5", "true"):
        text = (config_dir() / "operacion.yaml").read_text("utf-8")
        (tmp_path / "operacion.yaml").write_text(
            text.replace("antiguedad_maxima_sesiones: 0", f"antiguedad_maxima_sesiones: {bad}")
        )
        with pytest.raises(ValueError, match="antiguedad"):
            K.load_guard_config(tmp_path)
