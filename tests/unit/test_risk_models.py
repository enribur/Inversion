"""Volatilidades y modelos de VaR/ES (hito 1.5): casos a mano, propiedades y no-lookahead."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from scipy import stats

from inversion.risk.models import (
    MODELS,
    Params,
    empirical,
    fhs,
    fit_nu,
    forecast_all,
    month_starts,
    normal,
    student,
)
from inversion.risk.volatility import ewma_cov, gjr_garch_var

SMALL = Params(hs_window=100, fhs_window=100, lw_short=20, lw_long=150, garch_max=400,
               garch_min=200, t_min=100)  # fmt: skip


def _data(
    n: int = 700, k: int = 3, seed: int = 0
) -> tuple[np.ndarray, np.ndarray, pd.DatetimeIndex]:
    rng = np.random.default_rng(seed)
    vol = 0.01 * np.exp(np.cumsum(rng.normal(0, 0.05, (n, 1)), axis=0))  # volatilidad cambiante
    r = rng.standard_t(5, (n, k)) * vol * np.array([1.0, 0.5, 0.8])
    w = np.tile([0.5, 0.3, 0.2], (n, 1))
    return r, w, pd.bdate_range("2015-01-01", periods=n)


def test_ewma_by_hand() -> None:
    r = np.array([[1.0], [1.0], [2.0], [0.0]])
    out = ewma_cov(r, 0.94, seed=2)
    assert np.isnan(out[1]).all()
    assert out[2, 0, 0] == pytest.approx(1.0)  # (1² + 1²) / 2
    assert out[3, 0, 0] == pytest.approx(0.94 * 1.0 + 0.06 * 4.0)


def test_closed_form_var_es() -> None:
    n = normal(0.01)
    assert n["var_0.99"] == pytest.approx(0.01 * stats.norm.ppf(0.99))
    assert n["es_0.975"] == pytest.approx(0.01 * stats.norm.pdf(stats.norm.ppf(0.975)) / 0.025)
    # t con muchos grados de libertad ≈ normal; con pocos, la cola es más gorda.
    assert student(0.01, 1000.0)["es_0.975"] == pytest.approx(n["es_0.975"], rel=0.01)
    assert student(0.01, 4.0)["var_0.99"] > n["var_0.99"]
    e = empirical(np.arange(1, 1001, dtype=float))
    assert e["var_0.975"] == pytest.approx(np.quantile(np.arange(1, 1001), 0.975))
    assert e["es_0.975"] == pytest.approx(
        np.arange(1, 1001)[np.arange(1, 1001) >= e["var_0.975"]].mean()
    )


def test_nu_and_garch_recover_known_parameters() -> None:
    rng = np.random.default_rng(1)
    nu = 5.0
    u = rng.standard_t(nu, 20_000) * np.sqrt((nu - 2) / nu)
    assert fit_nu(u, 2.5) == pytest.approx(nu, rel=0.15)
    # GJR-GARCH simulado: la varianza prevista sigue a la verdadera.
    n, om, a, g, b = 3000, 0.02, 0.05, 0.10, 0.85
    h, r = np.empty(n), np.empty(n)
    h[0] = om / (1 - a - g / 2 - b)
    for t in range(n):
        if t:
            h[t] = om + (a + g * (r[t - 1] < 0)) * r[t - 1] ** 2 + b * h[t - 1]
        r[t] = np.sqrt(h[t]) * rng.standard_normal()
    est, failed = gjr_garch_var(r, list(range(1000, n, 250)), 2000, 500)
    ok = np.isfinite(est)
    assert failed == 0 and np.corrcoef(est[ok], h[ok])[0, 1] > 0.9


def test_month_starts() -> None:
    d = pd.DatetimeIndex(["2020-01-30", "2020-01-31", "2020-02-03", "2020-02-04", "2020-03-02"])
    assert month_starts(d) == [0, 2, 4]


def test_all_models_produce_ordered_positive_forecasts() -> None:
    r, w, d = _data()
    fc = forecast_all(r, w, d, SMALL)
    assert set(fc.by_model) == set(MODELS)
    for m, df in fc.by_model.items():
        assert df.notna().all().all(), m
        assert (df["var_0.95"] < df["var_0.975"]).all() and (df["var_0.975"] < df["var_0.99"]).all()
        assert (df["es_0.975"] >= df["var_0.975"] - 1e-12).all(), m
    g = fc.by_model["G_combinado"]
    assert (g["es_0.975"] >= fc.by_model["E_fhs_garch"]["es_0.975"] - 1e-15).all()
    assert (g["es_0.975"] >= fc.by_model["C_ewma_t"]["es_0.975"] - 1e-15).all()


def test_no_lookahead_in_any_model() -> None:
    # Cambiar las rentabilidades desde el día c no cambia ninguna previsión anterior a c.
    r, w, d = _data()
    base = forecast_all(r, w, d, SMALL)
    c = 600
    r2 = r.copy()
    r2[c:] *= 5.0
    r2[c:, 0] = -r2[c:, 0]
    alt = forecast_all(r2, w, d, SMALL)
    cut = d[c]
    for m in MODELS:
        a = base.by_model[m].loc[: cut - pd.Timedelta(days=1)]
        b = alt.by_model[m].loc[: cut - pd.Timedelta(days=1)]
        pd.testing.assert_frame_equal(a, b, check_exact=False, rtol=1e-12), m
        # El día c sí puede cambiar como mucho por la rentabilidad del día c-1 (no cambiada): igual.
        assert np.allclose(
            base.by_model[m].loc[cut].to_numpy(), alt.by_model[m].loc[cut].to_numpy()
        )


def test_fhs_with_constant_volatility_reproduces_historical() -> None:
    rng = np.random.default_rng(5)
    r = rng.standard_t(4, (500, 3)) * 0.01
    w = np.array([0.5, 0.3, 0.2])
    sd = np.array([0.012, 0.007, 0.003])
    assert fhs(r / sd, sd, w) == pytest.approx(empirical(-(r @ w)))


def test_ledoit_wolf_matches_sklearn_and_sign_regime() -> None:
    from sklearn.covariance import LedoitWolf

    from inversion.risk.dependence import corr_from_cov, ledoit_wolf_cov, sign_regime

    rng = np.random.default_rng(6)
    r = rng.standard_normal((300, 3))
    np.testing.assert_allclose(ledoit_wolf_cov(r, 300, 100), LedoitWolf().fit(r[200:]).covariance_)
    cov = ewma_cov(r, 0.94, seed=50)
    c = corr_from_cov(cov)
    assert np.allclose(c[100, [0, 1, 2], [0, 1, 2]], 1.0)
    rho = np.array([np.nan, 0.1, 0.2, -0.1, 0.3, 0.4, 0.5])
    assert sign_regime(rho, 0.0, 2).tolist() == [False, False, True, False, False, True, True]
