"""Medidas complementarias del modelo de riesgo (hito 1.5): casos a mano."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from inversion.risk.measures import (
    calibration,
    es_contributions,
    fhs_paths,
    liquidity_days,
    max_drawdown_paths,
)
from inversion.risk.stress import drawdown_in, hypothetical, reverse_stress


def test_es_contributions_add_up_to_es() -> None:
    rng = np.random.default_rng(0)
    scen = rng.standard_normal((20_000, 3)) * [0.01, 0.005, 0.0001]
    w = np.array([0.5, 0.3, 0.2])
    c = es_contributions(scen, w)
    loss = -(scen @ w)
    v = np.quantile(loss, 0.975)
    assert c.sum() == pytest.approx(loss[loss >= v].mean())
    assert c[0] > c[1] > abs(c[2])  # el activo más volátil y pesado aporta más


def test_stress_by_hand() -> None:
    w = {"rv": 0.3, "bonos": 0.35, "oro": 0.15, "mon": 0.2}
    got = hypothetical(w, {"rv −35 %": {"rv": -0.35}, "conjunto": {"rv": -0.2, "bonos": -0.1}})
    assert got["rv −35 %"] == pytest.approx(-0.105)
    assert got["conjunto"] == pytest.approx(-0.095)
    assert reverse_stress(w, {"rv": -0.2, "bonos": -0.1}, -0.25) == pytest.approx(0.25 / 0.095)
    assert reverse_stress(w, {"mon": 0.01}, -0.25) == float("inf")


def test_drawdown_in_window() -> None:
    idx = pd.bdate_range("2020-01-01", periods=4)
    r = pd.Series([0.10, -0.20, 0.05, 0.0], index=idx)
    cum, dd = drawdown_in(r, "2020-01-01", "2020-01-06")
    assert cum == pytest.approx(1.1 * 0.8 * 1.05 - 1)
    assert dd == pytest.approx(-0.20)


def test_paths_and_drawdown_from_current_level() -> None:
    p = np.array([[-0.10, 0.0, 0.0], [0.05, -0.10, 0.0]])
    # Partiendo de una caída del 10 %: −10 % más da 1 − 0,9·0,9 = 19 %.
    dd = max_drawdown_paths(p, 0.10)
    assert dd[0] == pytest.approx(0.19)
    # Sube hasta 0,9·1,05 = 0,945 (por debajo del máximo 1) y cae un 10 %: 1 − 0,8505.
    assert dd[1] == pytest.approx(1 - 0.945 * 0.9)
    z = np.array([[1.0, 0.0], [-1.0, 0.0]])
    sim = fhs_paths(
        z, np.array([0.01, 0.0]), np.array([1.0, 0.0]), 5, 1000, np.random.default_rng(0)
    )
    assert sim.shape == (1000, 5) and set(np.round(np.unique(sim), 6)) == {-0.01, 0.01}


def test_liquidity_and_calibration() -> None:
    assert liquidity_days({"rv": 10_000.0}, {"rv": 1_000_000.0}) == {"rv": 0.05}
    cal = calibration([0.1, 0.1, 0.9, 0.9], [False, False, True, True], [0, 0.5, 1])
    assert cal["observada"].tolist() == [0.0, 1.0] and cal.attrs["brier"] == pytest.approx(0.01)
