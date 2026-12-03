"""Tests de backtest del VaR/ES (hito 1.5): casos a mano y propiedades conocidas."""

from __future__ import annotations

import numpy as np
import pytest
from scipy import stats

from inversion.risk.backtests import (
    basel_zone,
    christoffersen_cc,
    christoffersen_ind,
    fz0_loss,
    holm,
    kupiec,
    mcneil_frey,
    model_confidence_set,
    stationary_bootstrap_indices,
    z2_acerbi_szekely,
)


def test_kupiec_closed_forms() -> None:
    # Sin excepciones en 100 días con p = 5 %: LR = −2·100·ln(0,95).
    lr, pv = kupiec(np.zeros(100, dtype=bool), 0.05)
    assert lr == pytest.approx(-200 * np.log(0.95))
    assert pv == pytest.approx(stats.chi2.sf(lr, 1))
    # Exactamente la proporción esperada: LR = 0, p = 1.
    h = np.zeros(1000, dtype=bool)
    h[:25] = True
    assert kupiec(h, 0.025) == pytest.approx((0.0, 1.0))
    # Demasiado prudente también se rechaza (dos colas): 2 excepciones esperando 25.
    h2 = np.zeros(1000, dtype=bool)
    h2[:2] = True
    assert kupiec(h2, 0.025)[1] < 0.001


def test_christoffersen_detects_clusters_but_not_spread_hits() -> None:
    spread = np.zeros(1000, dtype=bool)
    spread[::40] = True  # 25 excepciones aisladas
    clustered = np.zeros(1000, dtype=bool)
    clustered[500:525] = True  # las mismas 25, seguidas
    assert christoffersen_ind(spread)[1] > 0.05
    assert christoffersen_ind(clustered)[1] < 1e-6
    assert christoffersen_cc(clustered, 0.025)[1] < 1e-6
    # Caso a mano: n00=2, n01=1, n10=1, n11=1 en [0,0,0,1,1,0].
    h = np.array([0, 0, 0, 1, 1, 0], dtype=bool)
    pi0, pi1, pi = 1 / 3, 1 / 2, 2 / 5
    ll0 = 3 * np.log(1 - pi) + 2 * np.log(pi)
    ll1 = 2 * np.log(1 - pi0) + np.log(pi0) + np.log(1 - pi1) + np.log(pi1)
    assert christoffersen_ind(h)[0] == pytest.approx(-2 * (ll0 - ll1))


def test_mcneil_frey_flags_underestimated_es_only() -> None:
    rng = np.random.default_rng(1)
    n = 4000
    loss = rng.standard_normal(n)
    var = np.full(n, stats.norm.ppf(0.975))
    es_true = np.full(n, stats.norm.pdf(stats.norm.ppf(0.975)) / 0.025)
    _, p_ok, nexc = mcneil_frey(loss, var, es_true, reps=2000, seed=0)
    assert nexc > 50 and p_ok > 0.05
    _, p_low, _ = mcneil_frey(loss, var, es_true * 0.85, reps=2000, seed=0)
    assert p_low < 0.01
    # Con muy pocas excepciones no se contrasta.
    assert mcneil_frey(loss[:10], var[:10] + 10, es_true[:10])[1] == 1.0


def test_z2_is_zero_for_correct_es_and_negative_when_underestimated() -> None:
    rng = np.random.default_rng(2)
    loss = rng.standard_normal(200_000)
    q = stats.norm.ppf(0.975)
    var, es = np.full_like(loss, q), np.full_like(loss, stats.norm.pdf(q) / 0.025)
    assert abs(z2_acerbi_szekely(loss, var, es, 0.025)) < 0.03
    assert z2_acerbi_szekely(loss, var, es * 0.8, 0.025) < -0.2


def test_fz0_prefers_the_true_var_es_not_the_smaller() -> None:
    rng = np.random.default_rng(3)
    ret = rng.standard_normal(200_000) * 0.01
    q = stats.norm.ppf(0.975)
    var, es = 0.01 * q, 0.01 * stats.norm.pdf(q) / 0.025
    n = len(ret)
    true = fz0_loss(ret, np.full(n, var), np.full(n, es), 0.025).mean()
    low = fz0_loss(ret, np.full(n, var * 0.8), np.full(n, es * 0.8), 0.025).mean()
    high = fz0_loss(ret, np.full(n, var * 1.25), np.full(n, es * 1.25), 0.025).mean()
    assert true < low and true < high


def test_holm_textbook_example() -> None:
    assert holm([0.01, 0.04, 0.03], 0.05) == [True, False, False]
    assert holm([0.001, 0.012, 0.03], 0.05) == [True, True, True]


def test_basel_zones() -> None:
    assert [basel_zone(x) for x in (0, 4, 5, 9, 10)] == [
        "verde", "verde", "amarilla", "amarilla", "roja",
    ]  # fmt: skip


def test_stationary_bootstrap_keeps_blocks() -> None:
    idx = stationary_bootstrap_indices(1000, 20.0, 50, np.random.default_rng(0))
    assert idx.shape == (50, 1000) and idx.min() >= 0 and idx.max() < 1000
    cont = (np.diff(idx, axis=1) == 1) | (np.diff(idx, axis=1) == -999)
    assert cont.mean() == pytest.approx(1 - 1 / 20, abs=0.01)


def test_mcs_drops_a_clearly_worse_model_and_keeps_ties() -> None:
    rng = np.random.default_rng(4)
    base = rng.standard_normal((2000, 1))
    losses = np.hstack([base + rng.normal(0, 0.1, (2000, 1)),
                        base + rng.normal(0, 0.1, (2000, 1)),
                        base + 0.5 + rng.normal(0, 0.1, (2000, 1))])  # fmt: skip
    res = model_confidence_set(losses, 0.90, 10.0, 1000, 0)
    assert res.included == [0, 1]
    assert res.pvalues[2] < 0.10


def test_evaluate_and_choose_follow_the_preregistration() -> None:
    import pandas as pd

    from inversion.core.config import config_dir
    from inversion.risk.evaluation import choose, evaluate
    from inversion.simulation.selection import load_prereg

    pr = load_prereg(config_dir() / "preregistro_1_5.yaml").raw
    rng = np.random.default_rng(7)
    n = 3000
    ret = rng.standard_normal(n) * 0.01
    idx = pd.bdate_range("2014-01-01", periods=n)

    def fc(scale: float) -> pd.DataFrame:
        cols = {
            f"var_{q}": np.full(n, 0.01 * scale * stats.norm.ppf(q)) for q in (0.95, 0.975, 0.99)
        }
        cols["es_0.975"] = np.full(n, 0.01 * scale * stats.norm.pdf(stats.norm.ppf(0.975)) / 0.025)
        return pd.DataFrame(cols, index=idx)

    forecasts = {"bueno": fc(1.0), "corto": fc(0.7), "casi": fc(1.02)}
    ev = {m: evaluate(m, ret, f, pr) for m, f in forecasts.items()}
    assert ev["bueno"].passes and ev["casi"].passes and not ev["corto"].passes
    assert ev["bueno"].expected[0.975] == pytest.approx(75.0)
    got = choose(ev, ret, forecasts, ["casi", "bueno", "corto"], pr)
    # Los dos que pasan son indistinguibles: el MCS los conserva y decide el orden.
    assert got.passing == ["casi", "bueno"] and got.chosen == "casi"
    none = choose({"corto": ev["corto"]}, ret, forecasts, ["corto"], pr)
    assert none.chosen is None
