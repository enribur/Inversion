"""Volatilidades y covarianzas previstas, punto en el tiempo.

Convención de índices: la fila t de cada salida es la PREVISIÓN para el día t hecha con las
rentabilidades de las filas < t (cierres hasta t−1). Antes de tener datos suficientes: NaN.
"""

from __future__ import annotations

import itertools
import warnings
from dataclasses import dataclass

import numpy as np
from arch import arch_model
from numpy.typing import NDArray
from sklearn.covariance import LedoitWolf

Array = NDArray[np.float64]


def ewma_cov(r: Array, lam: float, seed: int = 250) -> Array:
    """(T, K, K) covarianza EWMA (RiskMetrics, media cero) prevista para cada día.
    Arranca con la covarianza muestral (media cero) de las `seed` primeras filas."""
    t_len, k = r.shape
    out = np.full((t_len, k, k), np.nan)
    if t_len <= seed:
        return out
    s = r[:seed].T @ r[:seed] / seed
    for t in range(seed, t_len):
        out[t] = s
        s = lam * s + (1 - lam) * np.outer(r[t], r[t])
    return out


@dataclass(frozen=True)
class GarchFit:
    omega: float
    alpha: float
    gamma: float
    beta: float
    ok: bool  # False si la estimación no convergió (se usan los parámetros anteriores)


def _fit_gjr(y: Array) -> tuple[GarchFit, float]:
    """GJR-GARCH(1,1) de media cero sobre `y` reescalada a desviación 1. Devuelve los parámetros en
    la escala original y la varianza condicional del último día de la muestra."""
    scale = float(np.std(y)) or 1.0
    z = y / scale
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        res = arch_model(z, mean="zero", vol="garch", p=1, o=1, q=1, dist="normal",
                         rescale=False).fit(disp="off")  # fmt: skip
    p = res.params
    ok = res.convergence_flag == 0 and p["alpha[1]"] + p["gamma[1]"] / 2 + p["beta[1]"] < 1
    s2 = scale**2
    fit = GarchFit(float(p["omega"]) * s2, float(p["alpha[1]"]), float(p["gamma[1]"]),
                   float(p["beta[1]"]), bool(ok))  # fmt: skip
    last = float(res.conditional_volatility[-1]) ** 2 * s2
    return fit, last


def gjr_garch_var(
    r: Array, refit: list[int], window_max: int, window_min: int
) -> tuple[Array, int]:
    """(T,) varianza GJR-GARCH prevista para cada día, con los parámetros reestimados en cada
    índice de `refit` (inicio de mes) con las `window_max` rentabilidades anteriores como máximo.
    Si una estimación no converge, se siguen usando los parámetros anteriores (y se cuenta)."""
    t_len = len(r)
    out = np.full(t_len, np.nan)
    starts = [s for s in refit if s >= window_min] + [t_len]
    fit: GarchFit | None = None
    failed = 0
    h = np.nan
    for a, b in itertools.pairwise(starts):
        new, last = _fit_gjr(r[max(0, a - window_max) : a])
        if new.ok or fit is None:
            fit = new
            h = last
        else:
            failed += 1
        # Previsión para el día a con los parámetros vigentes: parte de la varianza del día a−1.
        for t in range(a, b):
            prev = r[t - 1]
            h = fit.omega + (fit.alpha + fit.gamma * (prev < 0)) * prev**2 + fit.beta * h
            out[t] = h
    return out, failed


def ledoit_wolf_cov(r: Array, t: int, window: int) -> Array:
    """Covarianza de Ledoit-Wolf con las `window` filas anteriores a t."""
    return np.asarray(LedoitWolf().fit(r[t - window : t]).covariance_)
