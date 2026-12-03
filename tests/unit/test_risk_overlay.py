"""Estrategia del motor con la regla de caída (1.5b)."""

from __future__ import annotations

from datetime import date

import pytest

from inversion.risk.limits import GoldOverlay
from inversion.risk.overlay import RiskLimitedWeights

BASE = {"rv": 0.27, "es": 0.03, "bonos": 0.35, "oro": 0.15, "mon": 0.20}
IDS = {"rv": 1, "es": 2, "bonos": 3, "oro": 4, "mon": 5}
LEVELS = (0.15, 0.10, 0.05, 0.0)


def _row(r: float, no_data: bool = False) -> dict[str, object]:
    return {**{f"ratio_{g}": r for g in LEVELS}, "sin_datos": no_data}


def test_strategy_reduces_gold_forces_sale_and_vetoes() -> None:
    d1, d2, d3 = date(2020, 3, 10), date(2020, 3, 11), date(2020, 3, 12)
    s = RiskLimitedWeights(BASE, IDS, {d1: _row(0.5), d2: _row(1.5), d3: _row(0.5, True)},
                           GoldOverlay(LEVELS))  # fmt: skip
    assert not s.is_rebalance_day(d1, date(2020, 3, 9))  # sin cambio y no es primer día de mes
    assert s.is_rebalance_day(d2, d1)  # baja un escalón: rebalancea ese día
    w = s.target_weights(None, d2)  # type: ignore[arg-type]
    assert w[4] == pytest.approx(0.10) and w[5] == pytest.approx(0.25)
    no_buy, force = s.order_constraints(d2)
    assert no_buy == {4} and force == {4}
    assert s.order_constraints(d2)[1] == frozenset()  # la venta forzada se usa una vez
    s.is_rebalance_day(d3, d2)
    assert s.order_constraints(d3)[0] == {1, 2, 3, 4}  # sin datos: solo XEON


def test_without_actions_nothing_changes() -> None:
    d = date(2020, 3, 11)
    s = RiskLimitedWeights(BASE, IDS, {d: _row(3.0)}, GoldOverlay(LEVELS), act=False)
    s.is_rebalance_day(d, date(2020, 3, 10))
    assert s.target_weights(None, d)[4] == pytest.approx(0.15)  # type: ignore[arg-type]
    assert s.order_constraints(d) == (frozenset(), frozenset())
