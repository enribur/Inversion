"""Extractos Flex aleatorios → libro: lo apuntado coincide SIEMPRE con el neto de IBKR.

Los importes esperados se calculan con aritmética entera de céntimos (independiente del `Decimal`
del código): precio en milésimas, comisión en diezmilésimas, cada ejecución al céntimo con el
medio hacia arriba, como IBKR. Parciales, precios con medio céntimo, varias órdenes y ambos
sentidos. Y la otra cara: un neto de IBKR que se desvía un céntimo no se apunta nunca.
"""

from __future__ import annotations

from datetime import UTC, date, datetime

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from test_ibkr_flex import statement_xml, trade

from inversion.backtest.config import load_tax
from inversion.broker import flex as F
from inversion.portfolio.ledger import Event, Kind, replay

DAY = date(2027, 3, 2)
NOW = datetime(2027, 3, 3, 7, 30, tzinfo=UTC)
IID = {101: 1, 102: 2, 103: 3}
TAX = load_tax()


def _half_up(units: int, per_cent: int) -> int:
    """`units` (positivo) de 1/per_cent de céntimo → céntimos, el medio hacia arriba."""
    return (2 * units + per_cent) // (2 * per_cent)


fill = st.tuples(
    st.integers(1, 40),  # títulos
    st.integers(1_000, 400_000),  # precio en milésimas de euro (1,000 € a 400,000 €)
    st.integers(0, 60_000),  # comisión en diezmilésimas (0 a 6 €)
)
order = st.tuples(st.sampled_from([101, 102, 103]), st.sampled_from(["BUY", "SELL"]),
                  st.lists(fill, min_size=1, max_size=4))  # fmt: skip


def _build(orders: list[tuple[int, str, list[tuple[int, int, int]]]],
           skew: int = 0) -> tuple[bytes, int, int, dict[str, float]]:  # fmt: skip
    """XML del extracto; neto total y comisión total esperados (céntimos); títulos por orden.
    `skew`: céntimos que se suman al neto de la primera ejecución (un extracto que no cuadra)."""
    trades, net, fees, qty = [], 0, 0, {}
    n = 0
    for k, (con, side, fs) in enumerate(orders):
        ref = f"o{k}@{DAY}"
        qty[ref] = float(sum(s for s, _, _ in fs))
        for shares, milli, fee4 in fs:
            money = _half_up(shares * milli, 10)  # milésimas → céntimos
            fee = _half_up(fee4, 100)  # diezmilésimas → céntimos
            cash = (-money if side == "BUY" else money) - fee + (skew if n == 0 else 0)
            n += 1
            net, fees = net + cash, fees + fee
            trades.append(trade(ref, con, side, shares, milli / 1000, fee4 / 10_000,
                                f"{DAY:%Y%m%d};1135{n % 60:02d}", f"E{n}",
                                net_cash=cash / 100))  # fmt: skip
    return statement_xml(DAY, {}, {"EUR": 0.0}, trades), net, fees, qty


@settings(max_examples=300, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(st.lists(order, min_size=1, max_size=5))
def test_the_book_matches_ibkr_net_cash_to_the_cent(orders: list) -> None:
    xml, net, fees, qty = _build(orders)
    events = F.to_events(F.parse(xml), "ibkr", IID, NOW)
    assert round(sum(e.cash_eur for e in events) * 100) == net
    assert round(sum(e.fee_eur for e in events) * 100) == fees
    assert {e.ref: e.qty for e in events} == qty
    assert all(e.cash_eur < 0 if e.kind == Kind.COMPRA else e.cash_eur + e.fee_eur > 0
               for e in events)  # fmt: skip
    # Y en el libro: con caja de sobra y títulos previos, la caja final es exactamente la de IBKR.
    seed = [Event("ibkr", "a0", Kind.APORTACION, date(2027, 3, 1), NOW, 1_000_000.0)]
    seed += [Event("ibkr", f"c{i}", Kind.COMPRA, date(2027, 3, 1), NOW, -1.0, i, 1000.0)
             for i in IID.values()]  # fmt: skip
    start = replay(seed, TAX).cash
    assert round((replay([*seed, *events], TAX).cash - start) * 100) == net


@settings(max_examples=200, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(st.lists(order, min_size=1, max_size=3), st.sampled_from([-1, 1]))
def test_a_net_cash_one_cent_off_is_never_recorded(orders: list, skew: int) -> None:
    xml, *_ = _build(orders, skew)
    with pytest.raises(ValueError, match="neto de IBKR"):
        F.to_events(F.parse(xml), "ibkr", IID, NOW)
