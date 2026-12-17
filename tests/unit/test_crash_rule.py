"""Preregistro 4.9: regla de salida tras una caída fuerte (funciones puras)."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from inversion.validation.crash_rule import arm_stats, rule_returns, stationary_bootstrap_p

IDX = pd.bdate_range("2020-01-01", periods=10)


def test_the_rule_sells_the_next_close_and_comes_back_after_k_sessions() -> None:
    r = pd.Series([0.0, -0.06, 0.02, 0.03, -0.01, 0.01, 0.0, 0.0, 0.0, 0.0], index=IDX)
    cash = pd.Series(0.0001, index=IDX)
    res, out = rule_returns(r, cash, x=0.05, k=2, cost=0.001)
    # El día de la caída sigue dentro (no se puede vender antes de verla); el t+1 también: venta a
    # su cierre con coste; t+2 y t+3 fuera (liquidez), con la recompra al cierre del t+3.
    assert res.iloc[1] == pytest.approx(-0.06)
    assert res.iloc[2] == pytest.approx(1.02 * 0.999 - 1)
    assert res.iloc[3] == pytest.approx(0.0001)
    assert res.iloc[4] == pytest.approx(1.0001 * 0.999 - 1)
    assert res.iloc[5] == pytest.approx(0.01)
    assert out.tolist() == [False, False, False, True, True] + [False] * 5


def test_no_lookahead_future_returns_do_not_change_past_decisions() -> None:
    rng = np.random.default_rng(1)
    r = pd.Series(rng.normal(0, 0.03, 300), index=pd.bdate_range("2000-01-03", periods=300))
    cash = pd.Series(0.0, index=r.index)
    full, _ = rule_returns(r, cash, 0.05, 20, 0.0015)
    for cut in (50, 120, 250):
        part, _ = rule_returns(r.iloc[:cut], cash.iloc[:cut], 0.05, 20, 0.0015)
        # Lo ya decidido hasta el corte no depende de lo que viene después (salvo el coste de una
        # recompra que en la serie corta aún no ha ocurrido, en el último día).
        assert np.allclose(part.iloc[:-1], full.iloc[: cut - 1])


def test_stats_and_bootstrap_see_a_clear_difference_and_not_an_invented_one() -> None:
    rng = np.random.default_rng(2)
    base = rng.normal(0.0003, 0.01, 3000)
    assert stationary_bootstrap_p(base + 0.001, base, reps=500) < 0.01
    assert stationary_bootstrap_p(base, base, reps=500) > 0.4
    s = arm_stats(pd.Series(base), pd.Series(0.0, index=range(3000)))
    assert 0 < s.max_dd < 1 and s.triggers == 0
