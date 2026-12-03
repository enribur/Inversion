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


def test_decides_only_on_first_session_with_previous_close() -> None:
    """Un crac a mitad de mes no cambia nada hasta la primera sesión del mes siguiente, que
    decide con la caída del cierre anterior; la venta forzada se usa una vez."""
    days = [date(2020, 3, d) for d in (2, 3, 4)] + [date(2020, 4, 1), date(2020, 5, 1)]
    # rv −50 % el 3 de marzo: caída de la cartera del 15 % → colchón 11,8 %: ya no cabe el 0.
    rets = {days[1]: np.array([-0.5, 0.0]), days[4]: np.array([0.9, 0.0])}
    tables = {(2020, 3): S, (2020, 4): S, (2020, 5): S}
    sw = SurvivalWeights(CLASSES, IDS, STEPS, rets, tables)
    assert sw.is_rebalance_day(days[0], date(2020, 2, 28))  # primera sesión: decide (nada)
    assert not sw.is_rebalance_day(days[1], days[0]) and sw.step == 0  # crac: espera
    assert not sw.is_rebalance_day(days[2], days[1]) and sw.step == 0
    assert sw.is_rebalance_day(days[3], days[2])
    assert sw.step == 1 and sw.target_weights(None, days[3]) == pytest.approx({1: 0.2, 2: 0.8})  # type: ignore[arg-type]
    assert sw.order_constraints(days[3]) == (frozenset(), frozenset({1}))
    assert sw.order_constraints(days[3])[1] == frozenset()  # la venta forzada se usa una vez
    # El 1 de mayo decide con el cierre del 30 de abril (aún en caída): la subida de ese mismo día
    # no cuenta hasta junio.
    sw.is_rebalance_day(days[4], days[3])
    assert sw.step == 1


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
    bajar uno por decisión mensual: abril al 1, mayo al 2."""
    days = _days(3, date(2020, 3, 2)) + _days(2, date(2020, 4, 1)) + _days(1, date(2020, 5, 1))
    rets = {days[1]: np.array([-0.9, 0.0])}  # caída de la cartera del 27 %: solo cabe el 3
    sw = SurvivalWeights(CLASSES, IDS, STEPS, rets, {(2020, m): S for m in (3, 4, 5)})
    prev = date(2020, 2, 28)
    steps_seen = []
    for d in days:
        sw.is_rebalance_day(d, prev)
        steps_seen.append(sw.step)
        prev = d
    assert steps_seen == [0, 0, 0, 1, 1, 2]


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
