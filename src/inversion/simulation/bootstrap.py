"""Bootstrap por bloques desmediado (docs/plan_hito_1_2.md §2).

A cada clase se le quita su media histórica de rentabilidades logarítmicas y se le pone
ln(1 + g) / 12, con g la rentabilidad compuesta anual declarada: la mediana del crecimiento de
cada clase es la declarada. Se remuestrean bloques de meses consecutivos, los mismos meses para
todas las clases (conserva correlaciones y rachas). Semilla fija y las mismas trayectorias para
todas las mezclas (números aleatorios comunes).
"""

from __future__ import annotations

import numpy as np
from numpy.typing import NDArray

Array = NDArray[np.float64]


def block_indices(
    n_hist: int, paths: int, months: int, min_len: int, max_len: int, seed: int
) -> NDArray[np.intp]:
    """(paths, months) índices de filas históricas: bloques consecutivos de longitud uniforme
    en [min_len, max_len], con inicio uniforme entre los que caben enteros."""
    if not 1 <= min_len <= max_len <= n_hist:
        raise ValueError("longitudes de bloque no válidas para la historia disponible")
    rng = np.random.default_rng(seed)
    out = np.empty((paths, months), dtype=np.intp)
    for i in range(paths):
        t = 0
        while t < months:
            length = int(rng.integers(min_len, max_len + 1))
            start = int(rng.integers(0, n_hist - length + 1))
            take = min(length, months - t)
            out[i, t : t + take] = np.arange(start, start + take)
            t += take
    return out


def demeaned(history: Array, annual_targets: Array, demean: bool = True) -> Array:
    """Rentabilidades mensuales (T, K) con la media logarítmica de cada clase sustituida por la
    declarada. Con `demean=False` devuelve la historia tal cual (calibración, §7b)."""
    logs = np.log1p(history)
    if not demean:
        return history.copy()
    target = np.log1p(np.asarray(annual_targets, dtype=float)) / 12.0
    adjusted = logs - logs.mean(axis=0) + target
    out: Array = np.expm1(adjusted)
    return out


def paths(history: Array, idx: NDArray[np.intp]) -> Array:
    """(P, M, K) rentabilidades de las trayectorias a partir de las filas elegidas."""
    out: Array = history[idx]
    return out
