"""Estrategia del motor con la regla de supervivencia (1.5b, revisión 4)."""

from __future__ import annotations

from datetime import date

import numpy as np
import pytest

from inversion.risk.overlay import SurvivalWeights

CLASSES = ("rv", "mon")
IDS = {"rv": 1, "mon": 2}
STEPS = [np.array([0.3, 0.7]), np.array([0.2, 0.8]), np.array([0.1, 0.9]), np.array([0.0, 1.0])]
S = np.array([0.12, 0.08, 0.04, 0.0])


def test_falls_derisk_with_monthly_cap_and_recover() -> None:
    days = [date(2020, 3, d) for d in (2, 3, 4)] + [date(2020, 4, 1), date(2020, 4, 2)]
    # rv −50 % el 3 de marzo: caída de la cartera 15 % → colchón 11,8 %: ya no cabe el escalón 0.
    rets = {days[1]: np.array([-0.5, 0.0])}
    sw = SurvivalWeights(CLASSES, IDS, STEPS, rets, {(2020, 3): S, (2020, 4): S})
    assert sw.is_rebalance_day(days[0], date(2020, 2, 28))  # primer día del mes
    assert sw.step == 0
    assert sw.is_rebalance_day(days[1], days[0])
    assert sw.step == 1 and sw.target_weights(None, days[1]) == pytest.approx({1: 0.2, 2: 0.8})  # type: ignore[arg-type]
    assert sw.order_constraints(days[1]) == (frozenset(), frozenset({1}))
    assert sw.order_constraints(days[1])[1] == frozenset()  # la venta forzada se usa una vez
    sw.is_rebalance_day(days[2], days[1])
    assert sw.step == 1  # tope de 10 puntos en marzo ya gastado (requería el escalón 1: cabe)
    # Recuperación total: vuelve al escalón 0 en abril.
    sw.daily_returns = {**rets, days[3]: np.array([0.9, 0.0])}  # +18 % de la cartera
    sw.is_rebalance_day(days[3], days[2])
    assert sw.step == 0


def test_without_actions_only_tracks() -> None:
    d = date(2020, 3, 3)
    sw = SurvivalWeights(CLASSES, IDS, STEPS, {d: np.array([-0.9, 0.0])}, {(2020, 3): S},
                         act=False)  # fmt: skip
    sw.is_rebalance_day(d, date(2020, 3, 2))
    assert sw.step == 0 and sw.worst_dd == pytest.approx(0.27)
