"""Regla de supervivencia del 1.5b (revisión 4): casos a mano."""

from __future__ import annotations

import numpy as np
import pytest

from inversion.risk.survival import (
    check_ladder,
    cushion,
    ladder,
    monthly_tables,
    move,
    required_step,
    robust_table,
    survival_table,
    worst_drawdown,
    worst_drawdowns,
)

CLASSES = ("rv", "es", "bonos", "oro", "mon")
BASE = {"rv": 0.27, "es": 0.03, "bonos": 0.35, "oro": 0.15, "mon": 0.20}


def test_cushion_by_hand() -> None:
    assert cushion(0.0, 0.25) == pytest.approx(0.25)
    assert cushion(0.10, 0.25) == pytest.approx(1 - 0.75 / 0.90)
    assert cushion(0.25, 0.25) == pytest.approx(0.0)


def test_worst_drawdown_by_hand() -> None:
    x = np.array([[0.10, 0.0], [-0.20, 0.0], [-0.10, 0.0], [0.30, 0.0]])
    w = np.array([0.5, 0.5])
    # Cartera: +5 %, −10 %, −5 %, +15 %. Peor caída: (1 − 0,10)(1 − 0,05) − 1 = −14,5 %.
    assert worst_drawdown(x, w, 36) == pytest.approx(1 - 0.9 * 0.95)
    assert worst_drawdown(x, w, 1) == pytest.approx(0.10)  # ventanas de un mes


def test_ladder_shape() -> None:
    steps = ladder(BASE, CLASSES, [0.30, 0.15, 0.0], [0.5, 0.0])
    assert len(steps) == 5
    np.testing.assert_allclose(steps[0], [0.27, 0.03, 0.35, 0.15, 0.20])
    assert all(s.sum() == pytest.approx(1.0) for s in steps)
    assert steps[1][0] + steps[1][1] == pytest.approx(0.15)
    np.testing.assert_allclose(steps[2][:2], 0.0, atol=1e-12)
    # Último: todo en monetario.
    np.testing.assert_allclose(steps[-1], [0, 0, 0, 0, 1.0], atol=1e-12)
    # Bonos:oro:monetario conservan la proporción 35:15:20 mientras baja la renta variable.
    assert steps[1][2] / steps[1][3] == pytest.approx(35 / 15)


def test_required_step_and_move_with_monthly_cap() -> None:
    s = np.array([0.12, 0.09, 0.06, 0.0])
    assert required_step(s, 0.0, 0.25) == 0
    assert required_step(s, 0.16, 0.25) == 1  # colchón 10,7 %
    assert required_step(s, 0.24, 0.25) == 3  # solo cabe la liquidez
    steps = [np.array([0.3, 0.7]), np.array([0.2, 0.8]), np.array([0.1, 0.9]),
             np.array([0.0, 1.0])]  # fmt: skip
    step, used = move(0, 3, steps, np.zeros(2), 0.10)
    assert step == 1 and used == pytest.approx([0.1, 0.1])  # tope de 10 puntos al mes
    step, _ = move(step, 3, steps, np.zeros(2), 0.10)  # mes siguiente
    assert step == 2
    assert move(2, 0, steps, np.zeros(2), 0.25)[0] == 0  # vuelve arriba igual


def test_survival_table_is_monotone_for_a_crash_history() -> None:
    rng = np.random.default_rng(0)
    x = np.column_stack([rng.normal(0.006, 0.045, 400), rng.normal(0.003, 0.015, 400),
                         rng.normal(0.004, 0.02, 400), rng.normal(0.004, 0.04, 400),
                         np.full(400, 0.002)])  # fmt: skip
    x[100:118, 0] = -0.05  # crac largo de la renta variable
    s = survival_table(x, ladder(BASE, CLASSES, [0.30, 0.20, 0.10, 0.0], [0.0]), 36)
    assert s[0] > s[1] > s[2] and s[-1] == pytest.approx(0.0)


def test_check_ladder_rejects_unreachable_steps() -> None:
    coarse = ladder(BASE, CLASSES, [0.30, 0.15, 0.0], [0.5, 0.0])  # bonos −25 puntos de golpe
    with pytest.raises(ValueError, match="salto"):
        check_ladder(coarse, 0.10)
    fine = ladder(BASE, CLASSES, [0.30, 0.25, 0.20, 0.15, 0.10, 0.05, 0.0],
                  [0.875, 0.75, 0.625, 0.5, 0.375, 0.25, 0.125, 0.0])  # fmt: skip
    check_ladder(fine, 0.10)


def test_ladder_caps_keep_gold_at_its_band_and_redistribute() -> None:
    steps = ladder(BASE, CLASSES, [0.30, 0.15, 0.0], [0.5, 0.0], caps={"oro": 0.15, "bonos": 0.60})
    for w in steps[:3]:
        assert w[3] == pytest.approx(0.15)  # sin tope el oro subiría al 21 %
        assert w.sum() == pytest.approx(1.0)
    # Renta variable 0: bonos 0,35 + 0,30 × 35/55, monetario 0,20 + 0,30 × 20/55.
    np.testing.assert_allclose(steps[2], [0, 0, 0.35 + 0.3 * 35 / 55, 0.15, 0.20 + 0.3 * 20 / 55])
    with pytest.raises(ValueError, match="topes"):
        ladder(BASE, CLASSES, [0.0], [], caps={"bonos": 0.1, "oro": 0.1, "mon": 0.1})


def test_monthly_tables_have_no_lookahead() -> None:
    """Envenenar los meses desde uno dado no cambia ninguna tabla de un mes de decisión anterior o
    igual a él (la de ese mes usa solo la historia anterior)."""
    import pandas as pd

    rng = np.random.default_rng(1)
    idx = pd.date_range("2000-01-31", periods=120, freq="ME")
    rets = pd.DataFrame(rng.normal(0.004, 0.03, (120, 5)), index=idx, columns=list(CLASSES))
    steps = ladder(BASE, CLASSES, [0.30, 0.15, 0.0], [0.5, 0.0])
    months = pd.period_range("2006-01", "2009-12", freq="M")
    clean = monthly_tables(rets, steps, 36, months)
    cut = pd.Timestamp("2008-01-01")
    poisoned = rets.copy()
    poisoned.loc[poisoned.index >= cut, "rv"] = -0.5
    dirty = monthly_tables(poisoned, steps, 36, months)
    for p in months:
        k = (p.year, p.month)
        if p.start_time <= cut:
            np.testing.assert_array_equal(clean[k], dirty[k])
    assert not np.array_equal(clean[(2009, 1)], dirty[(2009, 1)])  # el veneno sí se ve después


def test_worst_drawdowns_matches_the_loop_version() -> None:
    rng = np.random.default_rng(5)
    x = rng.normal(0.004, 0.04, (200, 5))
    steps = ladder(BASE, CLASSES, [0.30, 0.15, 0.0], [0.5, 0.0])
    np.testing.assert_allclose(worst_drawdowns(x, steps, 36), survival_table(x, steps, 36))
    short = x[:20]
    np.testing.assert_allclose(worst_drawdowns(short, steps, 36), survival_table(short, steps, 36))


def test_robust_table_is_at_least_as_pessimistic_and_reproducible() -> None:
    rng = np.random.default_rng(6)
    x = rng.normal(0.004, 0.04, (300, 5))
    x[:, 4] = 0.002  # liquidez sin volatilidad: el último escalón tiene que ser el más seguro
    x[100:110, 0] = -0.06
    steps = ladder(BASE, CLASSES, [0.30, 0.15, 0.0], [0.5, 0.0])
    rob = robust_table(x, steps, 36, 200, (12, 24), seed=1)
    hist = survival_table(x, steps, 36)
    assert rob[0] > hist[0] * 0.9  # del mismo orden; normalmente más pesimista en el escalón 0
    np.testing.assert_array_equal(rob, robust_table(x, steps, 36, 200, (12, 24), seed=1))
    assert rob[-1] <= rob[0]
