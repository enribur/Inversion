"""Medidas complementarias del modelo de riesgo (hito 1.5, información y base del Risk Engine).

Contribuciones al ES (Euler), trayectorias FHS (horizonte de 10 días y probabilidad de caída),
calibración y días para deshacer posiciones. El estrés está en `stress.py`.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

import numpy as np
import pandas as pd
from numpy.typing import NDArray

Array = NDArray[np.float64]


def es_contributions(scen: Array, w: Array, level: float = 0.975) -> Array:
    """Contribución de cada activo al ES de la cartera con escenarios `scen` (N, K) de
    rentabilidades: media de −w_k·r_k en los escenarios de cola (Euler). Suman el ES."""
    loss = -(scen @ w)
    var = np.quantile(loss, level)
    tail = loss >= var
    out: Array = -(scen[tail] * w).mean(axis=0)
    return out


def fhs_paths(
    z_win: Array, sd: Array, w: Array, horizon: int, n: int, rng: np.random.Generator
) -> Array:
    """(n, horizon) rentabilidades de la cartera remuestreando días enteros de residuos
    estandarizados conjuntos `z_win` (N, K) y escalándolos a la volatilidad prevista `sd` (K,)
    (constante en el horizonte: supuesto declarado)."""
    rows = rng.integers(0, len(z_win), size=(n, horizon))
    out: Array = z_win[rows] @ (w * sd)
    return out


def max_drawdown_paths(paths: Array, current_dd: float) -> Array:
    """Caída máxima (positiva) desde el máximo de cada trayectoria, partiendo de una caída actual
    `current_dd` (≥ 0) respecto del máximo anterior."""
    lvl = (1 - current_dd) * np.cumprod(1 + paths, axis=1)
    peak = np.maximum.accumulate(np.maximum(lvl, 1.0), axis=1)
    out: Array = (1 - lvl / peak).max(axis=1)
    return out


def realized_drawdown(ret: Array, current_dd: float) -> float:
    return float(max_drawdown_paths(ret[None, :], current_dd)[0])


def liquidity_days(values: Mapping[str, float], adv_eur: Mapping[str, float],
                   share: float = 0.2) -> dict[str, float]:  # fmt: skip
    """Días para deshacer cada posición negociando como mucho `share` del volumen medio diario."""
    return {k: (v / (share * adv_eur[k]) if adv_eur.get(k) else float("inf"))
            for k, v in values.items()}  # fmt: skip


def calibration(
    pred: Sequence[float] | pd.Series, hit: Sequence[bool] | pd.Series, bins: Sequence[float]
) -> pd.DataFrame:
    """Probabilidades previstas frente a frecuencias observadas, por tramos (y Brier)."""
    df = pd.DataFrame({"p": pred, "y": np.asarray(hit, dtype=float)})
    df["tramo"] = pd.cut(df["p"], bins=list(bins), include_lowest=True)
    out = df.groupby("tramo", observed=True).agg(n=("y", "size"), prevista=("p", "mean"),
                                                   observada=("y", "mean"))  # fmt: skip
    out.attrs["brier"] = float(((df["p"] - df["y"]) ** 2).mean())
    return out
