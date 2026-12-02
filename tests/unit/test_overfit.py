"""Deflated Sharpe, número efectivo de intentos y PBO (hito 0.9).

Los tests principales son de Monte Carlo: con estrategias sin habilidad, el Deflated Sharpe debe
dar pocos falsos positivos (y el Sharpe sin deflactar, muchos) y la PBO debe salir en torno a 0,5.
"""

from __future__ import annotations

import numpy as np
import pytest

from inversion.validation.overfit import (
    cluster_sharpe_variance,
    deflated_sharpe,
    effective_trials,
    expected_max_sharpe,
    pbo,
    probabilistic_sharpe,
    sharpe,
)

RNG = np.random.default_rng(20261202)


def test_false_positive_rate_of_the_best_of_many_skill_less_strategies() -> None:
    n, t, reps = 50, 252, 300
    dsr_hits = psr_hits = 0
    for _ in range(reps):
        r = RNG.normal(0.0, 0.01, size=(t, n))
        srs = np.array([sharpe(r[:, j]) for j in range(n)])
        best = r[:, int(np.argmax(srs))]
        dsr_hits += deflated_sharpe(best, n, float(np.var(srs, ddof=1))) > 0.95
        psr_hits += probabilistic_sharpe(best) > 0.95
    assert dsr_hits / reps <= 0.08  # ≈ 5 % nominal, con margen de Monte Carlo
    assert psr_hits / reps >= 0.5  # sin deflactar, la "mejor" casi siempre parece buena


def test_real_skill_survives_deflation() -> None:
    n, t = 50, 1000
    r = RNG.normal(0.0, 0.01, size=(t, n))
    r[:, 0] += 0.002  # Sharpe diario 0,2 (≈ 3,2 anual): habilidad clara
    srs = np.array([sharpe(r[:, j]) for j in range(n)])
    assert int(np.argmax(srs)) == 0
    assert deflated_sharpe(r[:, 0], n, float(np.var(srs, ddof=1))) > 0.95


def test_single_trial_equals_probabilistic_sharpe() -> None:
    r = RNG.normal(0.0005, 0.01, size=500)
    assert deflated_sharpe(r, 1, 0.01) == pytest.approx(probabilistic_sharpe(r, 0.0))


def test_more_trials_lower_the_deflated_sharpe() -> None:
    r = RNG.normal(0.001, 0.01, size=500)
    values = [deflated_sharpe(r, n, 0.004) for n in (1, 10, 100, 1000)]
    assert values == sorted(values, reverse=True) and values[0] > values[-1]
    assert expected_max_sharpe(10, 0.004) < expected_max_sharpe(100, 0.004)


def test_fat_tails_lower_the_probabilistic_sharpe() -> None:
    normal = RNG.normal(0.0, 1.0, size=2000)
    fat = RNG.standard_t(3, size=2000)
    normal = (normal - normal.mean()) / normal.std() * 0.01 + 0.001
    fat = (fat - fat.mean()) / fat.std() * 0.01 + 0.001
    assert sharpe(fat) == pytest.approx(sharpe(normal), rel=0.05)
    assert probabilistic_sharpe(fat) < probabilistic_sharpe(normal)


def test_effective_trials_groups_near_duplicates() -> None:
    t = 600
    bases = RNG.normal(0, 0.01, size=(t, 3))  # 3 estrategias independientes
    cols = [bases[:, k] + RNG.normal(0, 0.0005, size=t) for k in range(3) for _ in range(5)]
    eff = effective_trials(np.column_stack(cols))  # 15 columnas, 3 familias de casi copias
    assert eff.n == 3


def test_effective_trials_of_identical_copies_is_one() -> None:
    base = RNG.normal(0, 0.01, size=300)
    assert effective_trials(np.column_stack([base] * 6)).n == 1


def test_cluster_variance_uses_one_sharpe_per_group() -> None:
    t = 600
    bases = RNG.normal(0, 0.01, size=(t, 3))
    cols = np.column_stack([bases[:, k] for k in range(3) for _ in range(4)])
    eff = effective_trials(cols)
    v = cluster_sharpe_variance(cols, eff.labels)
    assert v == pytest.approx(np.var([sharpe(bases[:, k]) for k in range(3)], ddof=1))


def test_pbo_of_skill_less_strategies_is_about_one_half() -> None:
    r = RNG.normal(0, 0.01, size=(480, 20))
    value = pbo(r)
    assert value is not None and 0.3 <= value <= 0.7


def test_pbo_with_a_clearly_better_strategy_is_low() -> None:
    r = RNG.normal(0, 0.01, size=(480, 20))
    r[:, 3] += 0.003
    value = pbo(r)
    assert value is not None and value < 0.1


def test_pbo_abstains_without_selection_or_data() -> None:
    assert pbo(RNG.normal(0, 0.01, size=(480, 1))) is None
    assert pbo(RNG.normal(0, 0.01, size=(20, 5))) is None
