"""Preregistro 4.9: salir de la renta variable tras un día de caída fuerte frente a mantener.

Funciones puras sobre series diarias. Sin lookahead: el disparo usa el cierre del día t, que el
sistema conoce a la mañana del t+1; la venta se hace al cierre del t+1, así que la rentabilidad del
t+1 todavía es de renta variable. Fuera, se cobra la liquidez; la recompra es al cierre del día
t+1+k, y desde el t+2+k vuelve la renta variable.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import pandas as pd

DAYS = 252


@dataclass(frozen=True)
class ArmStats:
    cagr: float
    vol: float
    sharpe: float  # anualizado, sobre la rentabilidad en exceso de la liquidez
    max_dd: float  # positiva
    out_share: float  # parte de las sesiones fuera
    triggers: int


def rule_returns(index_r: pd.Series, cash_r: pd.Series, x: float, k: int,
                 cost: float) -> tuple[pd.Series, pd.Series]:  # fmt: skip
    """(rentabilidad diaria de la regla, indicador de estar fuera). `index_r` y `cash_r` con el
    mismo índice de sesiones; `cost`: coste por lado (fracción)."""
    r = index_r.to_numpy(float)
    c = cash_r.reindex(index_r.index).fillna(0.0).to_numpy(float)
    n = len(r)
    out = np.zeros(n, dtype=bool)
    res = r.copy()
    t = 0
    while t < n:
        if r[t] <= -x and t + 1 < n and not out[t]:
            sell = t + 1  # venta al cierre del t+1: su rentabilidad es aún de la renta variable
            res[sell] = (1 + r[sell]) * (1 - cost) - 1
            back = min(n - 1, sell + k)  # recompra al cierre del t+1+k
            for d in range(sell + 1, back + 1):
                out[d] = True
                res[d] = c[d]
            if back == sell + k:  # la recompra ocurre dentro de la serie
                res[back] = (1 + res[back]) * (1 - cost) - 1
            t = back + 1
            continue
        t += 1
    return pd.Series(res, index=index_r.index), pd.Series(out, index=index_r.index)


def triggers(out: pd.Series) -> int:
    o = out.to_numpy(bool)
    return int(np.sum(o[1:] & ~o[:-1]) + (1 if len(o) and o[0] else 0))


def arm_stats(r: pd.Series, cash_r: pd.Series, out: pd.Series | None = None) -> ArmStats:
    years = len(r) / DAYS
    level = np.cumprod(1 + r.to_numpy(float))
    cagr = float(level[-1] ** (1 / years) - 1) if years > 0 else float("nan")
    ex = r - cash_r.reindex(r.index).fillna(0.0)
    vol = float(r.std(ddof=1) * math.sqrt(DAYS))
    sd = float(ex.std(ddof=1))
    sharpe = float(ex.mean() / sd * math.sqrt(DAYS)) if sd > 0 else float("nan")
    peak = np.maximum.accumulate(np.concatenate([[1.0], level]))
    max_dd = float((1 - np.concatenate([[1.0], level]) / peak).max())
    o = out if out is not None else pd.Series(False, index=r.index)
    return ArmStats(cagr, vol, sharpe, max_dd, float(o.mean()), triggers(o))


def _sharpe(ex: np.ndarray) -> float:
    sd = ex.std(ddof=1)
    return float(ex.mean() / sd) if sd > 0 else 0.0


def stationary_bootstrap_p(rule_ex: np.ndarray, hold_ex: np.ndarray, block: float = 60.0,
                           reps: int = 10_000, seed: int = 20261217) -> float:  # fmt: skip
    """p unilateral de H0: Sharpe(regla) <= Sharpe(mantener), con bootstrap estacionario (Politis y
    Romano) de las dos series a la vez y centrado en la diferencia observada."""
    n = len(rule_ex)
    obs = _sharpe(rule_ex) - _sharpe(hold_ex)
    rng = np.random.default_rng(seed)
    p = 1.0 / block
    count = 0
    pos = np.arange(n)
    for _ in range(reps):
        jumps = rng.random(n) < p
        jumps[0] = True
        block_id = np.cumsum(jumps) - 1
        first = np.flatnonzero(jumps)
        starts = rng.integers(n, size=len(first))
        idx = (starts[block_id] + pos - first[block_id]) % n
        d = _sharpe(rule_ex[idx]) - _sharpe(hold_ex[idx])
        if d - obs >= obs:  # distribución centrada: d − obs aproxima la de H0 (diferencia 0)
            count += 1
    return (count + 1) / (reps + 1)
