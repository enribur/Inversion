"""Límites automáticos del 1.5b: casos a mano."""

from __future__ import annotations

import numpy as np
import pytest

from inversion.risk.limits import (
    breach_probability,
    calibration_factor,
    degraded_flags,
    max_drawdown_scaled,
    min_breach_scale,
    missing_runs,
    ratio_from_scales,
)
from inversion.risk.measures import max_drawdown_paths


def test_scaled_drawdown_matches_unscaled_and_min_scale_by_hand() -> None:
    rng = np.random.default_rng(0)
    x = rng.normal(0, 0.01, (200, 63))
    np.testing.assert_allclose(max_drawdown_scaled(x, np.ones(200), 0.03),
                               max_drawdown_paths(x, 0.03))  # fmt: skip
    one = np.array([[-0.10, 0.0, 0.0], [0.01, 0.01, 0.01]])
    s = min_breach_scale(one, 0.0, 0.25, 40, 20.0)
    assert s[0] == pytest.approx(2.5, abs=1e-6)  # una caída de 10 % × 2,5 = 25 %
    assert np.isinf(s[1])  # nunca cae
    # Con una caída actual del 10 % basta 1 − 0,75 / 0,9 = 16,7 % más: escala 1,667.
    assert min_breach_scale(one, 0.10, 0.25, 40, 20.0)[0] == pytest.approx(1 / 0.6, abs=1e-6)
    assert (min_breach_scale(one, 0.25, 0.25, 40, 20.0) == 0).all()


def test_ratio_probability_and_calibration() -> None:
    s = np.linspace(0.01, 10.0, 1000)
    q = np.quantile(s, 0.05, method="lower")
    assert ratio_from_scales(s, 0.05, 1.0) == pytest.approx(1 / q)
    assert ratio_from_scales(s, 0.05, 1.5) == pytest.approx(1.5 / q)
    assert ratio_from_scales(np.full(10, np.inf), 0.05, 1.0) == 0.0
    assert breach_probability(np.array([0.5, 1.0, 2.0, np.inf]), 1.0) == 0.5
    # Real 50 %: con c = 1 la prevista es 25 %, con c = 1,5 llega al 50 %.
    starts = [np.array([0.8, 1.4, 3.0, 5.0])] * 40
    outcomes = [True, False] * 20
    assert calibration_factor(starts, outcomes, [1.0, 1.25, 1.5, 2.0], 36, 1.25) == 1.5
    assert calibration_factor(starts[:10], outcomes[:10], [1.0, 2.0], 36, 1.25) == 1.25
    assert calibration_factor(starts, [True] * 40, [1.0, 2.0], 36, 1.25) == 2.0


def test_degraded_flags_and_missing_runs() -> None:
    h99 = np.zeros(300, dtype=bool)
    h99[100:110] = True  # 10 excepciones al 99 %
    flags = degraded_flags(h99, np.zeros(300, dtype=bool), 250, 10, 500, 0.05)
    assert not flags[:249].any()  # ventana incompleta
    assert flags[249] and flags[299]
    own = np.array([[True, True], [False, True], [False, False], [True, False]])
    assert missing_runs(own).tolist() == [[0, 0], [1, 0], [2, 1], [0, 2]]
