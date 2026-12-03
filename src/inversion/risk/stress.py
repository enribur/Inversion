"""Estrés de la cartera (hito 1.5): histórico, hipotético e inverso."""

from __future__ import annotations

from collections.abc import Mapping

import numpy as np
import pandas as pd


def hypothetical(
    w: Mapping[str, float], shocks: Mapping[str, Mapping[str, float]]
) -> dict[str, float]:
    """Rentabilidad de la cartera en cada escenario {nombre: {clase: rentabilidad}}."""
    return {n: float(sum(w[k] * s.get(k, 0.0) for k in w)) for n, s in shocks.items()}


def reverse_stress(w: Mapping[str, float], direction: Mapping[str, float], target: float) -> float:
    """Múltiplo del choque `direction` que lleva la cartera a `target` (p. ej. −0,25). inf si el
    choque no hace perder."""
    base = sum(w[k] * direction.get(k, 0.0) for k in w)
    return float(target / base) if base < 0 else float("inf")


def drawdown_in(ret: pd.Series, start: str, end: str) -> tuple[float, float]:
    """(rentabilidad acumulada, caída máxima) de la cartera entre dos fechas."""
    r = ret.loc[start:end]
    lvl = (1 + r).cumprod().to_numpy()
    peak = np.maximum.accumulate(np.maximum(lvl, 1.0))
    return float(lvl[-1] - 1), float((lvl / peak - 1).min())
