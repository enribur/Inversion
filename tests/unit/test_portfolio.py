"""Hito 2.1: libro de movimientos y estado de la cartera real. Casos calculados a mano."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pytest
import sqlalchemy as sa

from inversion.backtest.config import load_tax
from inversion.db.schema import instrument, portfolio_event
from inversion.portfolio.ledger import Event, Kind, append, load, load_all, replay
from inversion.portfolio.performance import (
    MissingPrice,
    drawdown,
    max_drawdown,
    twr_index,
    valuations,
)

A = "paper"
TAX = load_tax()
T0 = datetime(2027, 1, 4, 18, 0, tzinfo=UTC)


def ev(ref: str, kind: Kind, day: date, cash: float, **kw: object) -> Event:
    known = kw.pop("known_at", datetime(day.year, day.month, day.day, 18, 0, tzinfo=UTC))
    return Event(A, ref, kind, day, known, cash, **kw)  # type: ignore[arg-type]


D1, D2, D3 = date(2027, 1, 4), date(2027, 1, 5), date(2027, 1, 6)


def test_replay_cash_positions_and_fifo_tax() -> None:
    evs = [
        ev("a1", Kind.APORTACION, D1, 1000.0),
        ev("c1", Kind.COMPRA, D1, -503.0, instrument_id=1, qty=5, fee_eur=3.0),  # 100 €/título
        # 2,5 títulos a 120 € → 300 € + 3 € de gastos: efecto en caja −303
        ev("c2", Kind.COMPRA, D2, -303.0, instrument_id=1, qty=2.5, fee_eur=3.0),
        ev("v1", Kind.VENTA, D3, 597.0, instrument_id=1, qty=5, fee_eur=3.0),  # 5 × 120 − 3
    ]
    st = replay(evs, load_tax())
    assert st.cash == pytest.approx(1000 - 503 - 303 + 597)
    assert st.positions() == {1: pytest.approx(2.5)}
    assert st.contributed == 1000.0
    assert st.fees == pytest.approx(9.0)
    # FIFO: se venden los 5 del primer lote (coste 503) por 597 netos → ganancia 94
    assert st.tax.realized[-1].gain == pytest.approx(94.0)
    assert st.tax.cost_basis(1) == pytest.approx(303.0)


def test_dividend_cashed_the_same_day_can_pay_a_purchase() -> None:
    evs = [
        ev("a1", Kind.APORTACION, D1, 90.0),
        ev("d1", Kind.DIVIDENDO, D2, 10.0, instrument_id=9, domestic=True),
        ev("c1", Kind.COMPRA, D2, -100.0, instrument_id=1, qty=1),
    ]
    assert replay(evs, TAX).cash == pytest.approx(0.0)


def test_execution_time_orders_a_same_day_round_trip() -> None:
    """Compra y venta el mismo día de lo comprado ese día (deshacer una orden errónea): con la
    hora de ejecución se aplica en su orden real; sin ella, las ventas irían antes y fallaría."""
    t = datetime(2027, 1, 5, 10, 0, tzinfo=UTC)
    evs = [
        ev("a1", Kind.APORTACION, D1, 500.0),
        ev("c1", Kind.COMPRA, D2, -500.0, instrument_id=1, qty=5, executed_at=t),
        ev("v1", Kind.VENTA, D2, 495.0, instrument_id=1, qty=5, executed_at=t + timedelta(hours=1)),
    ]
    st = replay(evs, TAX)
    assert st.cash == pytest.approx(495.0) and st.positions() == {}


def test_fifo_is_deterministic_whatever_the_row_order() -> None:
    evs = [
        ev("a1", Kind.APORTACION, D1, 1000.0),
        ev("c-a", Kind.COMPRA, D1, -100.0, instrument_id=1, qty=1),
        ev("c-b", Kind.COMPRA, D1, -200.0, instrument_id=1, qty=1),
        ev("v1", Kind.VENTA, D2, 150.0, instrument_id=1, qty=1),
    ]
    gains = {replay(order, TAX).tax.realized[-1].gain for order in (evs, evs[::-1])}
    assert gains == {50.0}  # desempate por `ref`: c-a antes que c-b


def test_commission_counted_once_and_negative_fees_rejected() -> None:
    evs = [ev("a1", Kind.APORTACION, D1, 10.0), ev("f1", Kind.COMISION, D1, -3.0, fee_eur=3.0)]
    assert replay(evs, TAX).fees == pytest.approx(3.0)
    with pytest.raises(ValueError, match="positivo"):
        ev("c1", Kind.COMPRA, D1, -10.0, instrument_id=1, qty=1, fee_eur=-1.0)
    with pytest.raises(ValueError, match="zona horaria"):
        Event(A, "x", Kind.APORTACION, D1, datetime(2027, 1, 4, 18), 1.0)  # noqa: DTZ001


def test_same_day_sales_before_purchases_and_overdraft_fails() -> None:
    evs = [
        ev("a1", Kind.APORTACION, D1, 500.0),
        ev("c1", Kind.COMPRA, D1, -500.0, instrument_id=1, qty=5),
        ev("c2", Kind.COMPRA, D2, -400.0, instrument_id=2, qty=4),  # se paga con la venta
        ev("v1", Kind.VENTA, D2, 450.0, instrument_id=1, qty=5),
    ]
    assert replay(evs, load_tax()).cash == pytest.approx(50.0)
    with pytest.raises(ValueError, match="descubierto"):
        replay([*evs, ev("c3", Kind.COMPRA, D3, -100.0, instrument_id=2, qty=1)], load_tax())


def test_two_month_rule_defers_a_loss_on_repurchase() -> None:
    evs = [
        ev("a1", Kind.APORTACION, D1, 1000.0),
        ev("c1", Kind.COMPRA, D1, -1000.0, instrument_id=1, qty=10),
        ev("v1", Kind.VENTA, date(2027, 2, 1), 800.0, instrument_id=1, qty=10),  # pierde 200
        ev("c2", Kind.COMPRA, date(2027, 3, 1), -800.0, instrument_id=1, qty=10),  # recompra
    ]
    st = replay(evs, load_tax())
    assert st.tax.realized[-1].deferred == pytest.approx(-200.0)
    assert st.tax.realized[-1].gain == pytest.approx(0.0)


def test_amounts_are_stored_to_the_cent() -> None:
    e = ev("x", Kind.COMPRA, D1, -100.0049, instrument_id=1, qty=0.123456789, fee_eur=1.005)
    assert (e.cash_eur, e.qty) == (-100.0, 0.12345679)


def test_events_validate_signs_and_instruments() -> None:
    with pytest.raises(ValueError, match="signo"):
        ev("x", Kind.COMPRA, D1, 100.0, instrument_id=1, qty=1)
    with pytest.raises(ValueError, match="sin instrumento"):
        ev("x", Kind.VENTA, D1, 100.0, qty=1)
    with pytest.raises(ValueError, match="nacional"):
        ev("x", Kind.DIVIDENDO, D1, 10.0, instrument_id=1)


def test_unit_value_twr_excludes_contributions() -> None:
    """Día 1: 1.000 € y compra de 10 títulos a 100. Día 2: el precio sube a 110 (+10 %) y entran
    1.000 € más (en caja). Día 3: el precio vuelve a 100."""
    evs = [
        ev("a1", Kind.APORTACION, D1, 1000.0),
        ev("c1", Kind.COMPRA, D1, -1000.0, instrument_id=1, qty=10),
        ev("a2", Kind.APORTACION, D2, 1000.0),
    ]
    px = {D1: {1: 100.0}, D2: {1: 110.0}, D3: {1: 100.0}}
    vals = valuations(evs, px, [D1, D2, D3], load_tax())
    assert [v.nav for v in vals] == pytest.approx([1000.0, 2100.0, 2000.0])
    idx = twr_index(vals)
    # D2: participación 1,10 (el flujo no cuenta). D3: (2.000) / (1.000 + 1.000/1,10) → 1,0476…
    assert idx.iloc[1] == pytest.approx(1.10)
    assert idx.iloc[2] == pytest.approx(1.10 * 2000.0 / 2100.0)
    assert max_drawdown(idx) == pytest.approx(1 - 2000.0 / 2100.0)
    assert drawdown(idx) == pytest.approx(1 - 2000.0 / 2100.0)


def test_missing_price_of_a_held_instrument_abstains() -> None:
    evs = [ev("a1", Kind.APORTACION, D1, 100.0),
           ev("c1", Kind.COMPRA, D1, -100.0, instrument_id=1, qty=1)]  # fmt: skip
    with pytest.raises(MissingPrice):
        valuations(evs, {D1: {}}, [D1], load_tax())


def _engine() -> sa.Engine:
    eng = sa.create_engine("sqlite://")
    instrument.create(eng)
    portfolio_event.create(eng)
    return eng


def test_append_is_idempotent_and_refuses_edits() -> None:
    eng = _engine()
    e = ev("exec-1", Kind.APORTACION, D1, 250.0)
    with eng.begin() as conn:
        assert append(conn, [e], TAX) == 1
        assert append(conn, [e], TAX) == 0  # recargar la misma ejecución no la duplica
        later = Event(A, "exec-1", Kind.APORTACION, D1, e.known_at + timedelta(days=3), 250.004)
        assert append(conn, [later], TAX) == 0  # recargada otro día (y con ruido de coma flotante)
        with pytest.raises(ValueError, match="anúlelo"):
            append(conn, [ev("exec-1", Kind.APORTACION, D1, 300.0)], TAX)


def test_load_has_no_lookahead_on_known_at() -> None:
    """Un movimiento con fecha valor pasada que el sistema conoció después (p. ej., un dividendo
    comunicado tarde) no aparece en el estado a una fecha anterior a su `known_at`."""
    eng = _engine()
    late = ev("div-1", Kind.DIVIDENDO, D1, 8.0, instrument_id=1, withheld_eur=2.0, domestic=False,
              known_at=T0 + timedelta(days=10))  # fmt: skip
    with eng.begin() as conn:
        append(conn, [ev("a1", Kind.APORTACION, D1, 100.0), late], TAX)
        before = load(conn, A, T0 + timedelta(days=1))
        after = load(conn, A, T0 + timedelta(days=11))
    assert [x.ref for x in before] == ["a1"]
    assert {x.ref for x in after} == {"a1", "div-1"}
    assert after[[x.ref for x in after].index("div-1")] == late


def test_append_refuses_a_book_that_could_not_be_replayed_and_cancellation_repairs() -> None:
    """Una venta sin títulos no entra (el libro solo de altas no podría repararse). Un error que
    sí entró (compra con cantidad equivocada) se corrige anulándolo y dando de alta el bueno."""
    eng = _engine()
    with eng.begin() as conn:
        append(conn, [ev("a1", Kind.APORTACION, D1, 1000.0)], TAX)
        with pytest.raises(ValueError, match="venta"):
            append(conn, [ev("v1", Kind.VENTA, D2, 100.0, instrument_id=1, qty=1)], TAX)
        assert [e.ref for e in load(conn, A, T0 + timedelta(days=5))] == ["a1"]
        append(conn, [ev("c1", Kind.COMPRA, D2, -500.0, instrument_id=1, qty=50)], TAX)
        fix = [ev("x1", Kind.ANULACION, D2, 0.0, reverses="c1"),
               ev("c1b", Kind.COMPRA, D2, -500.0, instrument_id=1, qty=5)]  # fmt: skip
        assert append(conn, fix, TAX) == 2
        st = replay(load(conn, A, T0 + timedelta(days=5)), TAX)
        assert st.positions() == {1: pytest.approx(5.0)} and st.cash == pytest.approx(500.0)
        with pytest.raises(ValueError, match="no existe"):
            append(conn, [ev("x2", Kind.ANULACION, D2, 0.0, reverses="nada")], TAX)
        with pytest.raises(ValueError, match="descubierto"):  # anular la aportación: descubierto
            append(conn, [ev("x3", Kind.ANULACION, D2, 0.0, reverses="a1")], TAX)


def test_load_gives_the_live_book_without_cancelled_rows_point_in_time() -> None:
    """Lo que lee el sistema (`load`) no trae ni el anulado ni la anulación, salvo que la anulación
    se conociera después del momento pedido; `load_all` lo trae todo. Así ningún lector (IRPF ya
    pagado, órdenes ejecutadas, colchón, resúmenes) cuenta un movimiento que no ocurrió."""
    eng = _engine()
    later = T0 + timedelta(days=3)
    with eng.begin() as conn:
        append(conn, [ev("a1", Kind.APORTACION, D1, 1000.0),
                      ev("c1", Kind.COMPRA, D2, -137.51, instrument_id=1, qty=1, fee_eur=4.0),
                      ev("t1", Kind.IMPUESTO, D2, -10.0)], TAX)  # fmt: skip
        append(
            conn,
            [
                ev("x1", Kind.ANULACION, D2, 0.0, reverses="c1", known_at=later),
                ev(
                    "c1#c1",
                    Kind.COMPRA,
                    D2,
                    -137.52,
                    instrument_id=1,
                    qty=1,
                    fee_eur=4.0,
                    known_at=later,
                ),
                ev("x2", Kind.ANULACION, D2, 0.0, reverses="t1", known_at=later),
            ],
            TAX,
        )
        before = load(conn, A, T0 + timedelta(days=1))
        now = load(conn, A, later)
        everything = load_all(conn, A, later)
    assert {e.ref for e in before} == {"a1", "c1", "t1"}  # la anulación aún no se conocía
    assert {e.ref for e in now} == {"a1", "c1#c1"}
    assert not any(e.kind == Kind.ANULACION for e in now)
    assert {e.ref for e in everything} == {"a1", "c1", "t1", "x1", "c1#c1", "x2"}
    assert sum(e.cash_eur for e in now) == pytest.approx(replay(everything, TAX).cash)


def test_amounts_roundtrip_through_the_database() -> None:
    eng = _engine()
    e = ev("a1", Kind.APORTACION, D1, 0.1 + 0.2)
    with eng.begin() as conn:
        append(conn, [e], TAX)
        (got,) = load(conn, A, T0 + timedelta(days=1))
    assert got == e and got.cash_eur == 0.3
