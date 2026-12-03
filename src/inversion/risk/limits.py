"""Límites automáticos derivados de la caída máxima del titular (hito 1.5b, revisión 3).

Regla: P(caída desde el máximo ≥ caida_maxima en `horizonte` sesiones | caída actual)
≤ prob_maxima. Para cada trayectoria FHS i, s_i es la menor escala de volatilidad con la que llega
a la caída máxima. La probabilidad con escala s es la fracción de trayectorias con s_i ≤ s, así que
el umbral es s* = cuantil(prob_maxima) de s_i / c (c corrige la subestimación a varios días) y el
ratio ES / ES* = 1 / s*. Supuesto declarado: la caída máxima crece con la escala (casi lineal).
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np
from numpy.typing import NDArray

Array = NDArray[np.float64]


def max_drawdown_scaled(x: Array, scale: Array, dd0: float) -> Array:
    """Caída máxima (positiva) de cada trayectoria `x` (N, H) con su escala (N,), partiendo de
    una caída actual `dd0` respecto del máximo anterior."""
    r = np.maximum(scale[:, None] * x, -0.999)
    lvl = (1 - dd0) * np.cumprod(1 + r, axis=1)
    peak = np.maximum.accumulate(np.maximum(lvl, 1.0), axis=1)
    out: Array = (1 - lvl / peak).max(axis=1)
    return out


def min_breach_scale(x: Array, dd0: float, level: float, iters: int, smax: float) -> Array:
    """(N,) menor escala con la que cada trayectoria llega a una caída ≥ `level` (inf si ni con
    `smax`; 0 si ya se está en ella)."""
    n = len(x)
    if dd0 >= level:
        return np.zeros(n)
    lo, hi = np.zeros(n), np.full(n, smax)
    reach = max_drawdown_scaled(x, hi, dd0) >= level
    for _ in range(iters):
        mid = (lo + hi) / 2
        b = max_drawdown_scaled(x, mid, dd0) >= level
        hi = np.where(b, mid, hi)
        lo = np.where(b, lo, mid)
    out: Array = np.where(reach, hi, np.inf)
    return out


def ratio_from_scales(s: Array, prob: float, c: float) -> float:
    """ES / ES*: 1 / s*, con s* = cuantil `prob` de las escalas mínimas, dividido por c."""
    q = float(np.quantile(s, prob, method="lower"))  # sin interpolar (admite inf); prudente
    if q <= 0:
        return float("inf")
    return c / q if np.isfinite(q) else 0.0


def breach_probability(s: Array, c: float) -> float:
    """Probabilidad prevista de llegar a la caída con la volatilidad prevista × c."""
    return float((s <= c).mean())


def calibration_factor(
    pred_scales: Sequence[Array],
    outcomes: Sequence[bool],
    grid: Sequence[float],
    min_starts: int,
    c0: float,
) -> float:
    """Menor c de la rejilla con el que la probabilidad prevista media (fracción de trayectorias
    con escala mínima ≤ c, promediada sobre los arranques resueltos) no queda por debajo de la
    frecuencia real. Con pocos arranques, c0; si ninguno basta, el mayor de la rejilla."""
    if len(outcomes) < min_starts:
        return c0
    real = float(np.mean(outcomes))
    for c in grid:
        if np.mean([breach_probability(s, c) for s in pred_scales]) >= real - 1e-12:
            return float(c)
    return float(grid[-1])


def degraded_flags(
    hits99: NDArray[np.bool_], hits975: NDArray[np.bool_], basel_window: int, basel_red: int,
    kupiec_window: int, alpha: float,
) -> NDArray[np.bool_]:  # fmt: skip
    """Día t (tras su cierre): modelo degradado si en las últimas `basel_window` sesiones hay
    ≥ `basel_red` excepciones al 99 % o si Kupiec rechaza el 97,5 % en las últimas
    `kupiec_window`. Solo usa excepciones ya ocurridas (≤ t)."""
    from inversion.risk.backtests import kupiec

    n = len(hits99)
    c99 = np.concatenate([[0], np.cumsum(hits99)])
    out = np.zeros(n, dtype=bool)
    for t in range(n):
        a = max(0, t + 1 - basel_window)
        red = t + 1 >= basel_window and c99[t + 1] - c99[a] >= basel_red
        rej = False
        if kupiec_window and t + 1 >= kupiec_window:  # 0 = sin Kupiec (revisión 4)
            rej = kupiec(hits975[t + 1 - kupiec_window : t + 1], 0.025)[1] < alpha
        out[t] = red or rej
    return out


def missing_runs(own: NDArray[np.bool_]) -> NDArray[np.int64]:
    """(T, K) sesiones seguidas sin cierre usable hasta t incluido."""
    run = np.zeros(own.shape, dtype=np.int64)
    for t in range(len(own)):
        prev = run[t - 1] if t else 0
        run[t] = np.where(own[t], 0, prev + 1)
    return run
