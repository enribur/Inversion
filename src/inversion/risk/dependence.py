"""Dependencia entre activos (hito 1.5): correlación EWMA, Ledoit-Wolf y vigilancia del signo de
la correlación entre bonos y acciones (en 2022 cayeron juntos: el bono deja de proteger)."""

from __future__ import annotations

import numpy as np
from numpy.typing import NDArray
from sklearn.covariance import LedoitWolf

Array = NDArray[np.float64]


def ledoit_wolf_cov(r: Array, t: int, window: int) -> Array:
    """Covarianza de Ledoit-Wolf con las `window` filas anteriores a t."""
    return np.asarray(LedoitWolf().fit(r[t - window : t]).covariance_)


def corr_from_cov(cov: Array) -> Array:
    """(T, K, K) correlaciones a partir de covarianzas (NaN donde no hay previsión)."""
    sd = np.sqrt(np.einsum("tkk->tk", cov))
    out: Array = cov / (sd[:, :, None] * sd[:, None, :])
    return out


def sign_regime(rho: Array, threshold: float = 0.0, days: int = 20) -> NDArray[np.bool_]:
    """True el día t si la correlación prevista lleva `days` sesiones seguidas por encima de
    `threshold` (régimen en que bonos y acciones se mueven juntos). Solo usa previsiones ≤ t."""
    above = np.nan_to_num(rho, nan=-np.inf) > threshold
    run = np.zeros(len(rho), dtype=int)
    for t in range(len(rho)):
        run[t] = run[t - 1] + 1 if above[t] and t else int(above[t])
    out: NDArray[np.bool_] = run >= days
    return out
