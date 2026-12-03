"""Límites automáticos del 1.5b: casos a mano."""

from __future__ import annotations

import numpy as np
import pytest

from inversion.risk.limits import (
    GoldOverlay,
    breach_probability,
    calibration_factor,
    degraded_flags,
    gold_weights,
    max_drawdown_scaled,
    min_breach_scale,
    missing_runs,
    normal_ratio_table,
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


def test_gold_overlay_steps_month_cap_and_reentry() -> None:
    ov = GoldOverlay((0.15, 0.10, 0.05, 0.0))
    over = [2.0, 2.0, 2.0, 2.0]
    assert ov.update("d1", (2020, 3), over) and ov.gold == 0.10
    ov.update("d2", (2020, 3), over)
    ov.update("d3", (2020, 3), over)  # tope de 2 escalones en el mes
    assert ov.gold == 0.05
    ov.update("d4", (2020, 4), over)  # mes nuevo
    assert ov.gold == 0.0
    calm = [0.5, 0.5, 0.5, 0.5]
    for i in range(9):
        assert not ov.update(f"c{i}", (2020, 5), calm)
    assert ov.gold == 0.0
    ov.update("c9", (2020, 5), calm)  # décima sesión seguida por debajo del 80 %
    assert ov.gold == 0.05
    veto_only = GoldOverlay((0.15, 0.10), reduce=False)
    assert veto_only.update("d", (2020, 3), [2.0, 2.0]) and veto_only.gold == 0.15


def test_gold_weights_and_monthly_table() -> None:
    w = gold_weights({"rv": 0.27, "oro": 0.15, "mon": 0.20}, 0.05)
    assert w == pytest.approx({"rv": 0.27, "oro": 0.05, "mon": 0.30})
    table = {0.0: 0.02, 0.10: 0.01}
    r = normal_ratio_table(table, np.array([0.0, 0.05, 0.175, 0.30]),
                           np.array([0.01, 0.015, 0.005, 0.001]), 0.25)  # fmt: skip
    assert r[0] == pytest.approx(0.5) and r[1] == pytest.approx(1.0)
    assert r[2] == pytest.approx(0.005 / 0.005) and np.isinf(r[3])
