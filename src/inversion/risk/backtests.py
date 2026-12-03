"""Tests de backtest del VaR y del ES, pérdida FZ0, Holm y conjunto de confianza de modelos.

Convención: pérdidas positivas. `loss` = −rentabilidad; `var` y `es` son pérdidas (positivas)
previstas para el mismo día; `p` = probabilidad de excepción (1 − nivel).
Una excepción es `loss > var`.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray
from scipy import stats

Array = NDArray[np.float64]


def _xlogy(x: float, y: float) -> float:
    return 0.0 if x == 0 else x * np.log(y)


def kupiec(hits: NDArray[np.bool_], p: float) -> tuple[float, float]:
    """Proporción de excepciones (Kupiec 1995), dos colas: (LR, p-valor) con χ²(1)."""
    n, x = len(hits), int(hits.sum())
    pi = x / n
    lr = -2 * (_xlogy(n - x, 1 - p) + _xlogy(x, p) - _xlogy(n - x, 1 - pi) - _xlogy(x, pi))
    return float(lr), float(stats.chi2.sf(lr, 1))


def christoffersen_ind(hits: NDArray[np.bool_]) -> tuple[float, float]:
    """Independencia de las excepciones (Christoffersen 1998): (LR, p-valor) con χ²(1)."""
    h = hits.astype(int)
    prev, cur = h[:-1], h[1:]
    n00 = int(((prev == 0) & (cur == 0)).sum())
    n01 = int(((prev == 0) & (cur == 1)).sum())
    n10 = int(((prev == 1) & (cur == 0)).sum())
    n11 = int(((prev == 1) & (cur == 1)).sum())
    pi0 = n01 / (n00 + n01) if n00 + n01 else 0.0
    pi1 = n11 / (n10 + n11) if n10 + n11 else 0.0
    pi = (n01 + n11) / (n00 + n01 + n10 + n11)
    ll_null = _xlogy(n00 + n10, 1 - pi) + _xlogy(n01 + n11, pi)
    ll_alt = _xlogy(n00, 1 - pi0) + _xlogy(n01, pi0) + _xlogy(n10, 1 - pi1) + _xlogy(n11, pi1)
    lr = max(-2 * (ll_null - ll_alt), 0.0)
    return float(lr), float(stats.chi2.sf(lr, 1))


def christoffersen_cc(hits: NDArray[np.bool_], p: float) -> tuple[float, float]:
    """Cobertura condicional: LR_pof + LR_ind con χ²(2)."""
    lr = kupiec(hits, p)[0] + christoffersen_ind(hits)[0]
    return float(lr), float(stats.chi2.sf(lr, 2))


def mcneil_frey(
    loss: Array, var: Array, es: Array, reps: int = 10_000, seed: int = 0, min_exc: int = 5
) -> tuple[float, float, int]:
    """Residuos de las excepciones (McNeil y Frey 2000): d = pérdida − ES en los días con excepción.
    H0: media 0; H1: media > 0 (ES subestimado). Bootstrap de los residuos centrados.
    Devuelve (t, p-valor, nº de excepciones). Con menos de `min_exc` excepciones no se puede
    contrastar: p = 1 (declarado)."""
    d = (loss - es)[loss > var]
    n = len(d)
    if n < min_exc:
        return float("nan"), 1.0, n
    sd = d.std(ddof=1)
    t = d.mean() / (sd / np.sqrt(n)) if sd > 0 else (np.inf if d.mean() > 0 else 0.0)
    rng = np.random.default_rng(seed)
    c = d - d.mean()
    s = c[rng.integers(0, n, size=(reps, n))]
    sds = s.std(axis=1, ddof=1)
    tb = np.divide(s.mean(axis=1), sds / np.sqrt(n), out=np.zeros(reps), where=sds > 0)
    return float(t), float((tb >= t).mean()), n


def z2_acerbi_szekely(loss: Array, var: Array, es: Array, p: float) -> float:
    """Z2 (Acerbi y Székely 2014): 0 si el ES es correcto; negativo si se subestima (≈ −0,70 es
    el valor crítico aproximado al 5 % con p = 2,5 %; solo información)."""
    hits = loss > var
    return float(1.0 - np.sum(loss[hits] / es[hits]) / (len(loss) * p))


def basel_zone(exceptions: int) -> str:
    """Semáforo de Basilea con 250 días y VaR 99 %."""
    return "verde" if exceptions <= 4 else ("amarilla" if exceptions <= 9 else "roja")


def fz0_loss(ret: Array, var: Array, es: Array, p: float) -> Array:
    """Pérdida FZ0 (Patton, Ziegel y Chen 2019) del par (VaR, ES) en términos de rentabilidad:
    v = −VaR, e = −ES (e ≤ v < 0). Estrictamente consistente: su media es menor para previsiones
    más correctas, no para previsiones de menos riesgo."""
    v, e = -var, -es
    hit = (ret <= v).astype(float)
    out: Array = -hit * (v - ret) / (p * e) + v / e + np.log(-e) - 1.0
    return out


def holm(pvals: Sequence[float], alpha: float) -> list[bool]:
    """Rechazos de Holm-Bonferroni (control del error de familia en `alpha`)."""
    order = np.argsort(pvals)
    m = len(pvals)
    reject = [False] * m
    for rank, i in enumerate(order):
        if pvals[i] <= alpha / (m - rank):
            reject[i] = True
        else:
            break
    return reject


def stationary_bootstrap_indices(
    n: int, block: float, reps: int, rng: np.random.Generator
) -> NDArray[np.int64]:
    """(reps, n) índices del bootstrap estacionario (Politis y Romano 1994), bloque medio
    `block`."""
    start = rng.integers(0, n, size=(reps, n))
    new = rng.random((reps, n)) < 1.0 / block
    new[:, 0] = True
    idx = np.empty((reps, n), dtype=np.int64)
    idx[:, 0] = start[:, 0]
    for t in range(1, n):
        idx[:, t] = np.where(new[:, t], start[:, t], (idx[:, t - 1] + 1) % n)
    return idx


@dataclass(frozen=True)
class MCSResult:
    included: list[int]  # índices de los modelos del conjunto
    pvalues: dict[int, float]  # p-valor del MCS de cada modelo (monótono)


def model_confidence_set(
    losses: Array, confidence: float, block: float, reps: int, seed: int
) -> MCSResult:
    """Conjunto de confianza de modelos (Hansen, Lunde y Nason 2011), estadístico T_max.
    `losses`: (T, M) pérdidas diarias de cada modelo."""
    n, m = losses.shape
    rng = np.random.default_rng(seed)
    means = losses.mean(axis=0)
    boot = np.empty((reps, m))
    chunk = 500
    for a in range(0, reps, chunk):
        idx = stationary_bootstrap_indices(n, block, min(chunk, reps - a), rng)
        boot[a : a + len(idx)] = losses[idx].mean(axis=1)
    alive = list(range(m))
    pvals: dict[int, float] = {}
    running = 0.0
    while len(alive) > 1:
        lb, bb = means[alive], boot[:, alive]
        d = lb - lb.mean()
        db = bb - bb.mean(axis=1, keepdims=True)
        var = ((db - d) ** 2).mean(axis=0)
        t = d / np.sqrt(var)
        tmax_b = ((db - d) / np.sqrt(var)).max(axis=1)
        p = float((tmax_b >= t.max()).mean())
        running = max(running, p)
        worst = alive[int(np.argmax(t))]
        if p >= 1.0 - confidence:
            break
        pvals[worst] = running
        alive.remove(worst)
    for i in alive:
        pvals[i] = 1.0 if len(alive) == 1 else max(running, pvals.get(i, running))
    return MCSResult(sorted(alive), pvals)
