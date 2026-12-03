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


def _days(n: int, start: date) -> list[date]:
    import pandas as pd

    return [d.date() for d in pd.bdate_range(start, periods=n)]


def test_monthly_cap_binds_in_the_engine_and_resets_next_month() -> None:
    """Caída enorme: se requiere el último escalón (3), pero el tope de 10 puntos al mes solo deja
    bajar uno en marzo; en abril se libera el tope y baja otro."""
    days = _days(3, date(2020, 3, 2)) + _days(2, date(2020, 4, 1))
    rets = {days[1]: np.array([-0.9, 0.0])}  # caída de la cartera del 27 %: solo cabe el 3
    sw = SurvivalWeights(CLASSES, IDS, STEPS, rets, {(2020, 3): S, (2020, 4): S})
    prev = date(2020, 2, 28)
    steps_seen = []
    for d in days:
        sw.is_rebalance_day(d, prev)
        steps_seen.append(sw.step)
        prev = d
    assert steps_seen == [0, 1, 1, 2, 2]


def test_survival_weights_have_no_lookahead() -> None:
    """Rentabilidades envenenadas desde un día no cambian escalones ni órdenes anteriores."""
    rng = np.random.default_rng(2)
    days = _days(120, date(2020, 1, 1))
    base = {d: np.array([rng.normal(0, 0.03), 0.0]) for d in days}
    cut = days[60]
    bad = {d: (np.array([-0.3, 0.0]) if d >= cut else r) for d, r in base.items()}
    tables = {(y, m): S for y in (2020,) for m in range(1, 13)}

    def trace(r: dict[date, np.ndarray]) -> list[tuple[int, frozenset[int]]]:
        sw = SurvivalWeights(CLASSES, IDS, STEPS, r, tables)
        out, prev = [], None
        for d in days:
            sw.is_rebalance_day(d, prev)
            out.append((sw.step, sw.order_constraints(d)[1]))
            prev = d
        return out

    clean, dirty = trace(base), trace(bad)
    k = days.index(cut)
    assert clean[:k] == dirty[:k]


def test_missing_month_table_fails_loudly() -> None:
    sw = SurvivalWeights(CLASSES, IDS, STEPS, {}, {(2020, 3): S})
    with pytest.raises(KeyError, match="sin tabla S"):
        sw.is_rebalance_day(date(2020, 4, 1), date(2020, 3, 31))
