"""Simulacro de órdenes en la cuenta paper (puerta del 2.5), contra el IBKR FALSO de
test_ibkr_paper: 5 pasos por el adaptador real, el Flex de cada noche y la conciliación con el
colchón medido; termina solo y deja la subcuenta del sistema lista para arrancar."""

from __future__ import annotations

import re
from dataclasses import replace
from datetime import datetime, time
from typing import Any

import pytest
import sqlalchemy as sa
from test_ibkr_paper import MAD, FakeExchange, FakeIB, _db, world  # noqa: F401 (fixture)

import inversion.runtime.ibkr_drill as D
import inversion.runtime.ibkr_paper as IB
from inversion.broker.ibkr import load_ibkr_config
from inversion.db.schema import alert, guard_event, order_submission, portfolio_event
from inversion.guard import killswitch as K
from inversion.portfolio.ledger import load

CUSHION = 1_000_000.0


@pytest.fixture
def drill(world: Any, monkeypatch: pytest.MonkeyPatch) -> Any:  # noqa: F811
    # ronda y fecha fijadas: la configuración real (ronda 2, desde…) no se cuela en los tests
    cfg = replace(
        load_ibkr_config(),
        virtual=True,
        drill=True,
        drill_round=1,
        drill_from=None,
        scale_eur=0.0,
        scale_from=None,
    )
    monkeypatch.setattr(IB, "load_ibkr_config", lambda: cfg)
    monkeypatch.setattr(D, "load_ibkr_config", lambda: cfg)
    fake = IB.build_context  # type: ignore[attr-defined]  # el contexto sintético de `world`
    monkeypatch.setattr(D, "build_context", fake)
    return world, cfg


def _cycle(db: sa.Engine, ex: FakeExchange, days: list[Any], arch: Any,
           ib: Any = None, by_date: bool = False) -> list[Any]:  # fmt: skip
    """Cada sesión: la mañana (Flex de la víspera) y las 11:00, por la puerta de la subcuenta.
    `by_date`: IBKR entrega el extracto de la fecha pedida (la subcuenta recupera los días que
    esperó durante el simulacro); si no, siempre el de la víspera."""
    ib = ib or FakeIB(ex)
    outs: list[Any] = []
    prev = None
    for d in days:
        ex.open(d)
        if prev is not None:
            fetch = ((lambda d: bytes(ex.eod[d])) if by_date
                     else (lambda p: lambda _d: bytes(ex.eod[p]))(prev))  # fmt: skip
            outs.append(IB.morning(db, datetime.combine(d, time(7, 30), MAD), fetch=fetch,
                                   archive=arch))  # fmt: skip
            outs.append(IB.submit_window(db, datetime.combine(d, time(11, 0), MAD), client=ib,
                                         archive=arch))  # fmt: skip
        ex.close()
        prev = d
    return outs


def test_the_drill_runs_five_steps_reconciles_daily_and_closes_flat(drill: Any) -> None:
    (market, days, _ctx, arch), cfg = drill
    db, ex = _db(), FakeExchange(market, cash=CUSHION)
    outs = _cycle(db, ex, days[:9], arch)
    with db.connect() as conn:
        frozen = conn.execute(sa.select(guard_event.c.reason).where(
            guard_event.c.kind.in_([K.TOTAL, K.RISK]))).scalars().all()  # fmt: skip
        assert not frozen, (frozen, outs)
        kinds = conn.execute(sa.select(alert.c.kind, alert.c.message)).all()
        assert [k for k, _ in kinds] == [D.DONE], (kinds, outs)
        assert "completado" in kinds[0][1] and "comisiones" in kinds[0][1]
        assert "mayor diferencia de caja +0.00 €" in kinds[0][1]  # el IBKR falso cuadra al céntimo
        assert len(D._sent_days(conn)) == D.STEPS
        events = load(conn, D.ACCOUNT, datetime.combine(days[8], time(23, 0), MAD))
        # la subcuenta del sistema no apunta nada durante el simulacro: arranca al terminar
        last = D._sent_days(conn)[-1]
        main = load(conn, IB.ACCOUNT, datetime.combine(days[8], time(23, 0), MAD))
        assert all(e.valid_from >= last for e in main)
        checked = conn.execute(sa.select(order_submission.c.detail).where(
            order_submission.c.detail.like("comprobada%"))).scalars().all()  # fmt: skip
        assert len(checked) == 1  # paso 4: la orden reenviada se encuentra por su referencia
    buys = [e for e in events if e.kind.value == "compra"]
    sells = [e for e in events if e.kind.value == "venta"]
    assert len(buys) >= len(market.info) and len(sells) >= 2
    assert not ex.pos or all(q == 0 for q in ex.pos.values())  # cierra sin posiciones
    with db.connect() as conn:
        assert not D.active(db, cfg)


def test_after_the_drill_the_subaccount_starts_with_the_measured_cushion(drill: Any) -> None:
    """Lo que el simulacro dejó en la caja (comisiones, diferencias de precio) entra en el colchón
    medido: la subcuenta arranca y concilia sin descuadre."""
    (market, days, _ctx, arch), _cfg = drill
    db, ex = _db(), FakeExchange(market, cash=CUSHION)
    _cycle(db, ex, days[:60], arch)
    assert ex.cash != CUSHION  # el simulacro dejó huella en la caja
    with db.connect() as conn:
        frozen = conn.execute(sa.select(guard_event.c.reason).where(
            guard_event.c.kind.in_([K.TOTAL, K.RISK]))).scalars().all()  # fmt: skip
        assert not frozen, frozen
        assert conn.execute(sa.select(alert.c.kind)).scalars().all() == [D.DONE]
        mine = load(conn, IB.ACCOUNT, datetime.combine(days[59], time(23, 0), MAD))
    assert any(IB.is_virtual(e) for e in mine)  # la subcuenta ya funciona


def test_a_read_only_gateway_rejects_step_one_and_it_is_retried(drill: Any) -> None:
    (market, days, _ctx, arch), _cfg = drill
    db, ex = _db(), FakeExchange(market, cash=CUSHION)

    class ReadOnly(FakeIB):
        def placeOrder(self, contract: Any, order: Any) -> Any:
            from types import SimpleNamespace as NS

            order.permId = 0
            log = [NS(message="API de solo lectura")]
            return NS(order=order, orderStatus=NS(status="Inactive", filled=0), log=log)

    _cycle(db, ex, days[:3], arch, ib=ReadOnly(ex))
    with db.connect() as conn:
        msgs = conn.execute(sa.select(alert.c.message)).scalars().all()
        assert msgs and all("solo lectura" in m for m in msgs)
        assert D._sent_days(conn) == []  # el paso 1 no cuenta: se reintenta
        assert (
            conn.execute(
                sa.select(sa.func.count())
                .select_from(portfolio_event)
                .where(portfolio_event.c.account == D.ACCOUNT)
            ).scalar()
            == 1
        )  # solo la aportación virtual


class BaseOnly(FakeExchange):
    """El extracto como el primero real (2026-12-09): el Cash Report sin el desglose por divisa,
    solo el resumen en la divisa base."""

    def close(self) -> None:
        day = self.today
        super().close()
        self.eod[day] = re.sub(rb'<CashReportCurrency[^>]*currency="EUR"[^>]*/>', b"",
                               self.eod[day])  # fmt: skip


def test_a_statement_without_eur_cash_stops_the_drill_instead_of_reading_zero(drill: Any) -> None:
    """Antes, sin la fila EUR la caja era 0 y el colchón también: la conciliación del paso 1
    cuadraba por casualidad y se enviaba; ahora el paso espera con aviso y no se envía nada."""
    (market, days, _ctx, arch), _cfg = drill
    db, ex = _db(), BaseOnly(market, cash=CUSHION)
    _cycle(db, ex, days[:3], arch)
    with db.connect() as conn:
        msgs = conn.execute(sa.select(alert.c.message)).scalars().all()
        assert msgs and all("no trae la caja en EUR" in m for m in msgs), msgs
        assert D._sent_days(conn) == []
        sent = conn.execute(sa.select(sa.func.count()).select_from(order_submission)).scalar()
    assert sent == 0 and not ex.placed  # nada llega a IBKR


def test_the_subaccount_cushion_is_never_measured_as_zero(drill: Any, tmp_path: Any) -> None:
    from datetime import date

    from test_ibkr_flex import statement_xml

    from inversion.broker import flex as F
    from inversion.portfolio.ledger import Event, Kind

    (_market, _days, _ctx, _arch), cfg = drill
    arch = F.FlexArchive(tmp_path / "flex")
    day = date(2027, 3, 2)
    arch.save(statement_xml(day, cash={}), cfg.allowed_prefixes)  # solo BASE_SUMMARY
    first = Event(IB.ACCOUNT, f"{IB.VIRTUAL_REFS[0]}1", Kind.APORTACION, day,
                  datetime(2027, 3, 2, 12, tzinfo=MAD), 100.0)  # fmt: skip
    assert IB.is_virtual(first)
    with pytest.raises(F.FlexError, match="desglose por divisa"):
        IB.measured_offset([first], arch, cfg)


def test_a_broken_reconciliation_freezes_the_drill(drill: Any) -> None:
    (market, days, _ctx, arch), _cfg = drill
    db, ex = _db(), FakeExchange(market, cash=CUSHION)
    _cycle(db, ex, days[:3], arch)
    ex.pos[next(iter(ex.pos))] += 1  # un título que el libro no tiene
    ex.eod[days[2]] = ex.eod[days[2]]  # (el extracto del día 2 ya salió sin él)
    _cycle(db, ex, days[3:5], arch)
    with db.connect() as conn:
        assert K.freeze_state(conn, D.ACCOUNT) is not None
        assert any("no cuadra" in m for m in conn.execute(sa.select(alert.c.message)).scalars())


def test_an_uncertain_send_is_never_resent_blindly(drill: Any) -> None:
    """Un fallo que no es «bróker caído» en mitad del envío deja la orden «enviando»: el siguiente
    intento no la reenvía, congela el simulacro y avisa."""
    (market, days, _ctx, arch), _cfg = drill
    db, ex = _db(), FakeExchange(market, cash=CUSHION)

    class Flaky(FakeIB):
        def placeOrder(self, contract: Any, order: Any) -> Any:
            raise RuntimeError("se cortó a mitad")

    _cycle(db, ex, days[:2], arch, ib=Flaky(ex))
    _cycle(db, ex, days[1:3], arch)
    with db.connect() as conn:
        assert "incierto" in (K.freeze_state(conn, D.ACCOUNT) or ("", ""))[1]
        assert D._sent_days(conn) == []
    assert not ex.pos or all(q == 0 for q in ex.pos.values())


def test_a_corrected_execution_is_counted_once_in_the_summary(drill: Any) -> None:
    """Corregir una ejecución con altas (anulación más el apunte bueno, como el céntimo del
    2026-12-09) no cambia el número de ejecuciones ni las comisiones del resumen: el anulado no
    cuenta (antes salían 11 ejecuciones y 39 € en vez de 10 y 35 €)."""
    from datetime import timedelta

    from inversion.portfolio.ledger import Event, Kind, append

    (market, days, ctx, arch), _cfg = drill
    db, ex = _db(), FakeExchange(market, cash=CUSHION)
    _cycle(db, ex, days[:9], arch)
    at = datetime.combine(days[8], time(23, 0), MAD)
    with db.connect() as conn:
        before = D.summary(load(conn, D.ACCOUNT, at), ctx)
        buy = next(e for e in load(conn, D.ACCOUNT, at) if e.kind == Kind.COMPRA)
    later = at + timedelta(hours=1)
    fix = [
        Event(
            D.ACCOUNT,
            "anula-" + buy.ref,
            Kind.ANULACION,
            buy.valid_from,
            later,
            0.0,
            reverses=buy.ref,
        ),
        replace(buy, ref=buy.ref + "#c1", known_at=later, cash_eur=buy.cash_eur - 0.01),
    ]
    with db.begin() as conn:
        assert append(conn, fix, ctx.tax_cfg) == 2
    with db.connect() as conn:
        after = D.summary(load(conn, D.ACCOUNT, later), ctx)
    count = re.compile(r"(\d+) ejecuciones, comisiones ([\d.]+) €")
    assert count.search(after).groups() == count.search(before).groups()  # type: ignore[union-attr]


def test_the_review_drill_runs_after_the_subaccount_started_and_leaves_it_reconciled(
    world: Any,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Ronda 2 (el repaso, condición 1 de la primera orden): la subcuenta ya funciona; el repaso
    va a su propia cuenta del libro, anula la orden fuera de mercado del paso 3, y lo que deja en
    la caja de la cuenta paper entra en el desfase de la subcuenta: al terminar, la subcuenta
    concilia sin congelarse."""
    market, days, _ctx, arch = world
    base = replace(
        load_ibkr_config(),
        virtual=True,
        drill=False,
        drill_round=1,
        drill_from=None,
        scale_eur=0.0,
        scale_from=None,
    )
    cfg = {"now": base}
    monkeypatch.setattr(IB, "load_ibkr_config", lambda: cfg["now"])
    monkeypatch.setattr(D, "load_ibkr_config", lambda: cfg["now"])
    monkeypatch.setattr(D, "build_context", IB.build_context)  # type: ignore[attr-defined]
    db, ex = _db(), FakeExchange(market, cash=CUSHION)
    ib = FakeIB(ex)
    _cycle(db, ex, days[:12], arch, ib=ib, by_date=True)
    with db.connect() as conn:
        assert any(
            IB.is_virtual(e)
            for e in load(conn, IB.ACCOUNT, datetime.combine(days[11], time(23, 0), MAD))
        )
    cfg["now"] = replace(base, drill=True, drill_round=2)
    outs = _cycle(db, ex, days[11:40], arch, ib=ib, by_date=True)
    assert "hombre muerto" not in str(outs[-1]), outs[-4:]
    repaso = D.ACCOUNTS[2]
    with db.connect() as conn:
        frozen = conn.execute(sa.select(guard_event.c.account, guard_event.c.reason).where(
            guard_event.c.kind.in_([K.TOTAL, K.RISK]))).all()  # fmt: skip
        assert not frozen, frozen
        kinds = conn.execute(sa.select(alert.c.account, alert.c.kind)).all()
        assert (repaso, D.DONE) in kinds, kinds
        assert not [k for k in kinds if k[0] == IB.ACCOUNT and k[1] != "hombre_muerto"], kinds
        cancelled = conn.execute(sa.select(order_submission.c.order_ref).where(
            order_submission.c.account == repaso,
            order_submission.c.status == "anulada")).scalars().all()  # fmt: skip
        assert len(cancelled) == 1 and cancelled[0].startswith("sim-3-")
        assert not conn.execute(
            sa.select(sa.func.count())
            .select_from(order_submission)
            .where(order_submission.c.account == D.ACCOUNT)
        ).scalar()  # la ronda 1 no se toca
        effect = D.cash_effect(conn, datetime.combine(days[39], time(23, 0), MAD), _ctx.tax_cfg)(
            days[39]
        )
    assert effect < 0  # comisiones: el repaso deja menos caja
    assert not ex.pos or all(q == 0 for q in ex.pos.values())


def test_the_review_drill_waits_for_its_start_session(drill: Any) -> None:
    from datetime import date

    (_m, _d, _c, _a), cfg = drill
    db = _db()
    later = replace(cfg, drill_round=2, drill_from=date(2027, 1, 15))
    before = datetime(2027, 1, 14, 11, tzinfo=MAD)
    assert not D.active(db, later, before)  # decide con el `now` de quien llama, no con el reloj
    assert D.active(db, later, datetime(2027, 1, 15, 11, tzinfo=MAD))


def test_the_review_drill_does_not_start_over_an_invested_subaccount(
    world: Any,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    market, days, _ctx, arch = world
    start = days[2]
    base = replace(load_ibkr_config(), virtual=True, drill=False, drill_round=1, drill_from=None,
                   scale_eur=4900.0, scale_from=start)  # fmt: skip
    cfg = {"now": base}
    monkeypatch.setattr(IB, "load_ibkr_config", lambda: cfg["now"])
    monkeypatch.setattr(D, "load_ibkr_config", lambda: cfg["now"])
    monkeypatch.setattr(D, "build_context", IB.build_context)  # type: ignore[attr-defined]
    db, ex = _db(), FakeExchange(market, cash=CUSHION)
    ib = FakeIB(ex)
    _cycle(db, ex, days[:30], arch, ib=ib, by_date=True)
    assert any(q for q in ex.pos.values())  # con la escala, la subcuenta ya invirtió
    cfg["now"] = replace(base, drill=True, drill_round=2)
    placed = len(ex.placed)
    _cycle(db, ex, days[29:33], arch, ib=ib, by_date=True)
    with db.connect() as conn:
        msgs = conn.execute(sa.select(alert.c.message).where(
            alert.c.account == D.ACCOUNTS[2])).scalars().all()  # fmt: skip
    assert msgs and all("sin empezar" in m for m in msgs)
    assert not [o for d, _c, o in ex.placed[placed:] if o.orderRef.startswith("sim-")]


def test_a_later_rejection_row_takes_a_day_out_of_the_steps(drill: Any) -> None:
    """El registro solo admite altas (2026-12-21): una orden apuntada como enviada que IBKR había
    rechazado se corrige con una fila posterior «rechazada», y ese día deja de contar como paso.
    La anulación del paso 3 (enviada y luego anulada) sigue contando."""
    from datetime import date

    db = _db()
    d1, d2 = date(2027, 1, 4), date(2027, 1, 5)
    with db.begin() as conn:
        for ref in ("sim-1-A", "sim-1-B"):
            D._record(conn, ref, d1, "enviando")
            D._record(conn, ref, d1, "enviada", "avisos de IBKR: 321 solo lectura")
        D._record(conn, "sim-3-A", d2, "enviada")
        D._record(conn, "sim-3-A", d2, "anulada")
    with db.connect() as conn:
        assert D._sent_days(conn) == [d1, d2]
    with db.begin() as conn:
        D._record(conn, "sim-1-A", d1, "rechazada", "corrección: 321")
    with db.connect() as conn:
        assert D._sent_days(conn) == [d1, d2]  # sim-1-B sigue como enviada
    with db.begin() as conn:
        D._record(conn, "sim-1-B", d1, "rechazada", "corrección: 321")
    with db.connect() as conn:
        assert D._sent_days(conn) == [d2]


def test_a_step_that_goes_out_half_freezes_the_drill(drill: Any) -> None:
    """Revisión 2026-12-21: si en un paso una orden sale y otra no, el día contaba como paso y el
    siguiente arrancaba con posiciones incompletas. Ahora se congela para revisarlo."""
    (market, days, _ctx, arch), _cfg = drill
    db, ex = _db(), FakeExchange(market, cash=CUSHION)

    class OneRejected(FakeIB):
        n = 0

        def placeOrder(self, contract: Any, order: Any) -> Any:
            from types import SimpleNamespace as NS

            self.n += 1
            if self.n == 2:  # la segunda orden del paso: IBKR la rechaza
                order.permId = 1
                return NS(order=order, orderStatus=NS(status="Inactive", filled=0),
                          log=[NS(message="Order rejected - reason: sintético")])  # fmt: skip
            return super().placeOrder(contract, order)

    _cycle(db, ex, days[:4], arch, ib=OneRejected(ex))
    with db.connect() as conn:
        assert len(D._sent_days(conn)) == 1  # el paso 2 no arrancó
        reasons = conn.execute(sa.select(guard_event.c.reason)).scalars().all()
        assert any("a medias" in r for r in reasons), reasons
        msgs = conn.execute(sa.select(alert.c.message)).scalars().all()
        assert any("salió a medias" in m for m in msgs), msgs


def test_a_failed_cancellation_in_step_3_alerts_and_freezes(
    world: Any,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Revisión 2026-12-21: si la anulación del paso 3 lanzaba un error, no había alerta y el día
    contaba como paso hecho, con la orden quizá viva."""
    market, days, _ctx, arch = world
    cfg = replace(load_ibkr_config(), virtual=True, drill=True, drill_round=2, drill_from=None,
                  scale_eur=0.0, scale_from=None)  # fmt: skip
    monkeypatch.setattr(IB, "load_ibkr_config", lambda: cfg)
    monkeypatch.setattr(D, "load_ibkr_config", lambda: cfg)
    monkeypatch.setattr(D, "build_context", IB.build_context)  # type: ignore[attr-defined]
    db, ex = _db(), FakeExchange(market, cash=CUSHION)

    class NoCancel(FakeIB):
        def cancelOrder(self, order: Any) -> Any:
            raise TimeoutError("sin respuesta de IBKR")

    _cycle(db, ex, days[:8], arch, ib=NoCancel(ex))
    repaso = D.ACCOUNTS[2]
    with db.connect() as conn:
        assert len(D._sent_days(conn, repaso)) == 3  # el paso 4 no arranca
        msgs = conn.execute(sa.select(alert.c.message).where(
            alert.c.account == repaso)).scalars().all()  # fmt: skip
        assert any("anulación" in m and "TimeoutError" in m for m in msgs), msgs
        assert K.freeze_state(conn, repaso) is not None


def test_step_4_looks_for_the_resent_order_on_a_new_connection(
    world: Any,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Revisión 2026-12-21: el paso 4 buscaba la orden en la caché de la conexión que acababa de
    enviarla. Ahora, con su propia conexión, se reconecta antes de buscar."""
    market, days, _ctx, arch = world
    cfg = replace(load_ibkr_config(), virtual=True, drill=True, drill_round=2, drill_from=None,
                  scale_eur=0.0, scale_from=None)  # fmt: skip
    monkeypatch.setattr(IB, "load_ibkr_config", lambda: cfg)
    monkeypatch.setattr(D, "load_ibkr_config", lambda: cfg)
    monkeypatch.setattr(D, "build_context", IB.build_context)  # type: ignore[attr-defined]
    db, ex = _db(), FakeExchange(market, cash=CUSHION)
    opened: list[Any] = []

    def fake_connect(c: Any, readonly: bool = False) -> Any:
        opened.append(FakeIB(ex))
        return opened[-1]

    monkeypatch.setattr(D, "connect", fake_connect)
    prev, hit = None, False
    for d in days[:6]:
        ex.open(d)
        if prev is not None:
            fetch = (lambda p: lambda _d: bytes(ex.eod[p]))(prev)
            IB.morning(db, datetime.combine(d, time(7, 30), MAD), fetch=fetch, archive=arch)
            before = len(opened)
            out = D.submit_window(db, datetime.combine(d, time(11, 0), MAD), archive=arch)
            if "paso 4" in out:
                hit = True
                assert len(opened) - before == 2, out  # envío + búsqueda con conexión nueva
        ex.close()
        prev = d
    with db.connect() as conn:
        assert len(D._sent_days(conn, D.ACCOUNTS[2])) >= 4
    assert hit and all(ib.disconnected for ib in opened)
