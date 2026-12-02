"""Sobreajuste en la selección (hito 0.9; docs/diseno.md §7).

- Sharpe probabilístico y Deflated Sharpe: Bailey y López de Prado (2012, 2014).
- Número efectivo de intentos: agrupación por correlación al estilo ONC de López de Prado y Lewis
  (2019), simplificada: clustering jerárquico (enlace medio) sobre d = √(½(1 − ρ)) y número de
  grupos que maximiza la calidad media/desviación de la silueta.
- PBO por CSCV: Bailey, Borwein, López de Prado y Zhu (2017).

Todos los Sharpe de este módulo son por periodo (sin anualizar), como en los artículos.
"""

from __future__ import annotations

import itertools
import math
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray
from scipy import stats
from scipy.cluster.hierarchy import fcluster, linkage
from scipy.spatial.distance import squareform
from sklearn.metrics import silhouette_samples

EULER_GAMMA = 0.5772156649015329
Array = NDArray[np.float64]


def sharpe(r: Array) -> float:
    sd = float(np.std(r, ddof=1))
    return float(np.mean(r)) / sd if sd > 0 else 0.0


def probabilistic_sharpe(r: Array, benchmark_sr: float = 0.0) -> float:
    """P(SR verdadero > benchmark_sr) con la corrección por asimetría y curtosis de la serie."""
    t = len(r)
    if t < 3:
        raise ValueError("hacen falta al menos 3 observaciones")
    sr = sharpe(r)
    skew = float(stats.skew(r))
    kurt = float(stats.kurtosis(r, fisher=False))  # curtosis (no exceso): normal = 3
    denom = 1 - skew * sr + (kurt - 1) / 4 * sr**2
    if denom <= 0:
        raise ValueError("momentos incompatibles con el Sharpe (denominador ≤ 0)")
    z = (sr - benchmark_sr) * math.sqrt(t - 1) / math.sqrt(denom)
    return float(stats.norm.cdf(z))


def expected_max_sharpe(n_trials: int, sharpe_variance: float) -> float:
    """Sharpe máximo esperado entre n intentos sin habilidad (SR verdadero 0)."""
    if n_trials < 1:
        raise ValueError("n_trials ≥ 1")
    if n_trials == 1:
        return 0.0
    e = math.e
    z1 = float(stats.norm.ppf(1 - 1 / n_trials))
    z2 = float(stats.norm.ppf(1 - 1 / (n_trials * e)))
    return math.sqrt(sharpe_variance) * ((1 - EULER_GAMMA) * z1 + EULER_GAMMA * z2)


def deflated_sharpe(r: Array, n_trials: int, sharpe_variance: float) -> float:
    """Probabilidad de que el Sharpe de `r` supere el máximo esperado por azar tras n intentos.

    `sharpe_variance`: varianza de los Sharpe (por periodo) de los intentos de la familia.
    """
    return probabilistic_sharpe(r, expected_max_sharpe(n_trials, sharpe_variance))


@dataclass(frozen=True)
class EffectiveTrials:
    n: int
    labels: tuple[int, ...]


def effective_trials(returns: Array) -> EffectiveTrials:
    """Número efectivo de intentos independientes. `returns`: matriz T × N (columnas = intentos)."""
    n = returns.shape[1]
    if n <= 2:
        return EffectiveTrials(n, tuple(range(1, n + 1)))
    corr = np.corrcoef(returns, rowvar=False)
    corr = np.nan_to_num(corr, nan=0.0)
    dist = np.sqrt(np.clip(0.5 * (1 - corr), 0.0, None))
    np.fill_diagonal(dist, 0.0)
    if float(dist.max()) < 0.05:  # todos con ρ > 0,99: un solo intento efectivo
        return EffectiveTrials(1, (1,) * n)
    tree = linkage(squareform(dist, checks=False), method="average")
    best: tuple[float, NDArray[np.int32]] | None = None
    for k in range(2, n):
        labels = fcluster(tree, k, criterion="maxclust")
        if len(set(labels)) < 2:
            continue
        s = silhouette_samples(dist, labels, metric="precomputed")
        mean, sd = float(np.mean(s)), float(np.std(s))
        # Silueta idéntica en todos (sd = 0): agrupación perfecta (o pésima).
        q = mean / sd if sd > 1e-12 else (math.inf if mean > 0 else -math.inf)
        if best is None or q > best[0]:
            best = (q, labels)
    if best is None:
        return EffectiveTrials(1, (1,) * n)
    labels = best[1]
    return EffectiveTrials(len(set(labels)), tuple(int(x) for x in labels))


def cluster_sharpe_variance(returns: Array, labels: tuple[int, ...]) -> float:
    """Varianza de los Sharpe de las carteras de cada grupo (pesos iguales dentro del grupo)."""
    lab = np.array(labels)
    srs = [sharpe(returns[:, lab == g].mean(axis=1)) for g in sorted(set(labels))]
    return float(np.var(srs, ddof=1)) if len(srs) > 1 else 0.0


def pbo(returns: Array, blocks: int = 16) -> float | None:
    """Probabilidad de sobreajuste en la selección (CSCV). `returns`: T × N.

    None si hay un solo intento (no hay selección) o muy pocas filas por bloque.
    """
    t, n = returns.shape
    if n < 2 or blocks % 2 or t // blocks < 2:
        return None
    size = t // blocks
    m = returns[t - size * blocks :].reshape(blocks, size, n)
    s1, s2, cnt = m.sum(axis=1), (m**2).sum(axis=1), size  # por bloque y columna
    logits = []
    for is_blocks in itertools.combinations(range(blocks), blocks // 2):
        mask = np.zeros(blocks, dtype=bool)
        mask[list(is_blocks)] = True
        sr_is = _sr_from_sums(s1[mask].sum(0), s2[mask].sum(0), cnt * mask.sum())
        sr_oos = _sr_from_sums(s1[~mask].sum(0), s2[~mask].sum(0), cnt * (~mask).sum())
        best = int(np.argmax(sr_is))
        rank = float(stats.rankdata(sr_oos)[best])  # 1 = peor fuera de muestra
        w = rank / (n + 1)
        logits.append(math.log(w / (1 - w)))
    return float(np.mean(np.array(logits) <= 0))


def _sr_from_sums(s1: Array, s2: Array, k: int) -> Array:
    mean = s1 / k
    var = np.maximum(s2 / k - mean**2, 0.0) * k / (k - 1)
    sd = np.sqrt(var)
    out: Array = np.divide(mean, sd, out=np.zeros_like(mean), where=sd > 0)
    return out
