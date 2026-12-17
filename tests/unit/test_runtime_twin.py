"""Gemelo del runtime: el código real del runtime, reiniciado cada día desde la base de datos.

1. Sin fallos y con la regla en reposo, hace exactamente las mismas operaciones que el motor
   validado: todo el camino libro → caída real → Risk Engine → plan → ejecución es el validado.
2. Con la regla activa y fallos inyectados el día de la decisión (los precios no llegan al plan),
   ninguna venta forzosa de la regla se pierde: se hace el primer día con datos.
3. Un cambio de configuración que deja el estado guardado sin sentido se abstiene con alerta.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

import numpy as np
import polars as pl
import pytest
import sqlalchemy as sa
from test_orders_runtime import IDS, _market

import inversion.backtest.engine as E
from inversion.backtest.config import load_costs, load_delisting, load_tax
from inversion.backtest.synthetic import pit_reader
from inversion.db.schema import (
    decision_input,
    instrument,
    order_plan,
    portfolio_event,
    quality_issue,
    risk_decision,
)
from inversion.portfolio.ledger import load, replay
from inversion.portfolio.orders import FORCED_BY_RULE
from inversion.risk.overlay import SurvivalWeights
from inversion.risk.risk_engine import month_key
from inversion.risk.system import load_system
from inversion.runtime.daily import Context
from inversion.runtime.twin import run_twin
from inversion.simulation.validate import owner_config
from inversion.validation.tracking import SinRegistro

SYS = load_system()
TAX, COSTS = load_tax(), load_costs()
A = "paper"


def _db() -> sa.Engine:
    eng = sa.create_engine("sqlite://")
    for t in (instrument, portfolio_event, risk_decision, order_plan):
        t.create(eng)
    return eng


def _tables(days: list[date], s: np.ndarray) -> dict[str, np.ndarray]:
    return {month_key(d): s for d in days}


def test_twin_makes_exactly_the_validated_engine_trades() -> None:
    market, rets = _market()
    days = sorted(rets)
    calm = np.zeros(len(SYS.steps))  # la regla en reposo: siempre el escalón 0
    # Motor validado
    strat = SurvivalWeights(SYS.classes, IDS, list(SYS.steps), rets,
                            {(d.year, d.month): calm for d in days}, SYS.max_dd,
                            SYS.max_change)  # fmt: skip
    cfg = owner_config(IDS, SYS.classes, window=(days[0], days[-1]), fractional=False,
                       limits=True, tariff=SYS.tariff, min_order=SYS.min_order_eur,
                       min_liquidity=SYS.min_cash, spain_cap=SYS.spain_cap,
                       class_cap=SYS.class_cap, cap_band=SYS.cap_band)  # fmt: skip
    res = E.run_backtest(cfg, strat, market, pit_reader(market), COSTS, TAX, load_delisting(),
                         tracker=SinRegistro("gemelo"))  # fmt: skip
    # Gemelo
    db = _db()
    ctx = Context(market, pit_reader(market), IDS, COSTS, TAX, _tables(days, calm))
    run_twin(db, A, SYS, ctx, days, cfg.initial_capital, cfg.monthly_contribution)
    with db.connect() as conn:
        evs = load(conn, A, E.decision_as_of(days[-1]))
    twin = sorted((e.valid_from, e.instrument_id, 1 if e.kind.value == "compra" else -1, e.qty)
                  for e in evs if e.kind.value in ("compra", "venta"))  # fmt: skip
    engine = sorted((t.day, t.iid, t.side, t.qty) for t in res.trades)
    assert len(engine) >= 10 and twin == engine
    st = replay(evs, TAX)
    assert st.cash == pytest.approx(res.records[-1].cash, abs=0.10)
    assert st.taxes_paid == pytest.approx(res.records[-1].taxes_paid, abs=0.05)


class _LateReader:
    """Lector PIT al que no le llegan los precios en los días indicados (fallo del proveedor)."""

    def __init__(self, inner: Any, bad: set[date]) -> None:
        self.inner, self.bad = inner, bad

    def read(self, table: str, as_of: datetime, **kw: Any) -> pl.DataFrame:
        out: pl.DataFrame = self.inner.read(table, as_of, **kw)
        return out.head(0) if as_of.date() in self.bad else out


def _forced(db: sa.Engine) -> dict[str, list[tuple[str, int]]]:
    with db.connect() as conn:
        rows = conn.execute(sa.select(order_plan).where(order_plan.c.abstain.is_(None))).mappings()
        return {r["month"]: sorted((o["asset_class"], o["qty"]) for o in r["orders"]
                                   if o["reason"] == FORCED_BY_RULE) for r in rows}  # fmt: skip


def test_forced_sales_survive_a_failed_plan_on_the_decision_day() -> None:
    market, rets = _market()
    days = sorted(rets)
    hard = np.linspace(0.20, 0.02, len(SYS.steps))  # la regla actúa con la caída
    tables = _tables(days, hard)
    clean = _db()
    run_twin(clean, A, SYS, Context(market, pit_reader(market), IDS, COSTS, TAX, tables), days,
             100.0, 250.0)  # fmt: skip
    expected = {m: f for m, f in _forced(clean).items() if f}
    assert expected, "la prueba tiene que ejercitar ventas forzosas"
    firsts = {d for i, d in enumerate(days) if i == 0 or d.month != days[i - 1].month}
    faulty = _db()
    reader = _LateReader(pit_reader(market), firsts - {days[0]})
    out = run_twin(faulty, A, SYS, Context(market, reader, IDS, COSTS, TAX, tables), days,
                   100.0, 250.0)  # fmt: skip
    got = {m: f for m, f in _forced(faulty).items() if f}
    # Ninguna venta forzosa se pierde por el fallo: cada mes y clase del recorrido limpio está en el
    # del fallo. Puede haber alguna más: con el fallo se opera un día más tarde y la cartera real
    # difiere un poco, así que un peso al filo del escalón puede cruzarlo (con 3,75 € de comisión
    # mínima, en 2028-04 la renta variable; comprobado el 2026-12-09).
    clean_forced = {(m, c) for m, f in expected.items() for c, _ in f}
    faulty_forced = {(m, c) for m, f in got.items() for c, _ in f}
    assert clean_forced <= faulty_forced, clean_forced - faulty_forced
    plans = [o.plan for o in out if o.plan is not None]
    assert any(p.abstain for p in plans) and all(
        p.day not in firsts or p.abstain for p in plans if p.day != days[0]
    )


def test_a_config_change_that_breaks_the_saved_state_blocks_with_an_alert() -> None:
    from dataclasses import replace

    from inversion.risk.risk_engine import Decision, RiskEngine, save

    db = _db()
    with db.begin() as conn:
        save(conn, A, Decision(date(2027, 1, 4), 3, SYS.weights(3), True, changed=True,
                               config_sha=SYS.config_sha, month="2027-01"))  # fmt: skip
    same = replace(SYS, config_sha="otra-huella-con-la-misma-escalera")
    with db.connect() as conn:
        eng = RiskEngine.restore(same, conn, A)
    assert eng.blocked is None and eng.step == 3  # solo cambió un límite ajeno a la escalera
    shifted = replace(SYS, config_sha="otra", steps=(*SYS.steps[:3], *SYS.steps[4:]))
    with db.connect() as conn:
        eng = RiskEngine.restore(shifted, conn, A)
    assert eng.blocked and "revisión del titular" in eng.blocked
    d = eng.decide(date(2027, 2, 1), 0.0, np.zeros(len(shifted.steps)),
                   {c: date(2027, 2, 1) for c in SYS.classes},
                   {c: [date(2027, 2, 1)] for c in SYS.classes})  # fmt: skip
    assert d.abstain and "configuración cambiada" in d.abstain


def test_twin_through_the_real_submission_path_is_never_vetoed() -> None:
    """Cada plan del gemelo sale por el circuito real (guardarraíles, verificador, títulos al
    límite): ningún bloqueo en el escenario sin fallos, y lo enviado se ejecuta."""
    from inversion.db.schema import alert, guard_event, order_submission
    from inversion.guard.killswitch import load_guard_config

    market, rets = _market()
    days = sorted(rets)[:160]
    eng = sa.create_engine("sqlite://")
    for t in (instrument, portfolio_event, risk_decision, order_plan, order_submission,
              guard_event, alert, decision_input, quality_issue):  # fmt: skip
        t.create(eng)
    subs: list = []
    ctx = Context(market, pit_reader(market), IDS, COSTS, TAX,
                  _tables(days, np.zeros(len(SYS.steps))))  # fmt: skip
    run_twin(eng, "b", SYS, ctx, days, 100.0, 250.0, via_broker=load_guard_config(),
             on_submit=lambda d, s: subs.append(s))  # fmt: skip
    real = [s for s in subs if s.blocked not in (None, "plan caducado")]
    assert not real, [(s.day, s.blocked, s.reasons) for s in real]
    assert sum(len(s.sent) for s in subs) > 0


def test_an_extra_plan_runs_end_to_end_once_when_orders_expire(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Revisión del 2026-12-04 (M4): con las órdenes del primer plan sin ejecutarse nunca, el día en
    que caducan `run_day` guarda un plan extra «<mes>+replan» (uno solo), y sus órdenes salen por
    el circuito real y se ejecutan. El motivo se fuerza (la condición de banda tiene sus tests en
    test_replan.py); la caducidad, el guardado y el envío son los reales."""
    import inversion.runtime.daily as D
    import inversion.runtime.twin as T
    from inversion.db.schema import alert, guard_event, order_submission
    from inversion.guard.killswitch import load_guard_config

    monkeypatch.setattr(D, "replan_due", lambda *a, **k: "forzado por el test")
    blocked: set[str] = set()
    real_execute = T.execute

    def execute(conn: Any, account: str, system: Any, ctx: Any, day: date, prev: Any,
                submitted: Any = None) -> Any:  # fmt: skip
        if submitted is not None:
            submitted = [o for o in submitted if o["order_ref"] not in blocked]
        return real_execute(conn, account, system, ctx, day, prev, submitted=submitted)

    monkeypatch.setattr(T, "execute", execute)

    def on_submit(day: date, s: Any) -> None:
        if s.sent and not blocked:
            blocked.update(s.sent)  # el primer plan enviado nunca se ejecuta

    market, rets = _market()
    days = sorted(rets)[:160]
    eng = sa.create_engine("sqlite://")
    for t in (instrument, portfolio_event, risk_decision, order_plan, order_submission,
              guard_event, alert, decision_input, quality_issue):  # fmt: skip
        t.create(eng)
    ctx = Context(market, pit_reader(market), IDS, COSTS, TAX,
                  _tables(days, np.zeros(len(SYS.steps))))  # fmt: skip
    run_twin(eng, "e", SYS, ctx, days, 100.0, 250.0, via_broker=load_guard_config(),
             on_submit=on_submit)  # fmt: skip
    assert blocked
    with eng.connect() as conn:
        plans = conn.execute(sa.select(order_plan.c.month, order_plan.c.orders)
                             .order_by(order_plan.c.id)).all()  # fmt: skip
        evs = load(conn, "e", E.decision_as_of(days[-1]))
    extra = [p for p in plans if p.month.endswith(D.REPLAN)]
    first_month = next(p.month for p in plans
                       if {o["order_ref"] for o in p.orders} & blocked)  # fmt: skip
    assert extra and extra[0].month == first_month + D.REPLAN
    assert len({p.month for p in extra}) == len(extra)  # uno por mes como mucho
    refs = {o["order_ref"] for o in extra[0].orders}
    assert refs and refs & {e.ref for e in evs}  # el plan extra se ejecuta
    assert not blocked & {e.ref for e in evs}
