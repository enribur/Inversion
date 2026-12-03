"""Auditorías automáticas de la puerta de la Fase 1 (hito 1.6, docs/plan_hito_1_6.md §3).

Cada auditoría devuelve una lista de hallazgos (cadenas); vacía = pasa. Son funciones puras sobre
datos ya leídos (commits, filas del registro), para poder probarlas con casos a mano; la lectura de
git y de la base de datos está en `scripts/puerta_fase1.py`.
"""

from __future__ import annotations

import itertools
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime

import numpy as np
from numpy.typing import NDArray

Array = NDArray[np.float64]


@dataclass(frozen=True)
class Commit:
    sha: str
    at: datetime
    version: int | None  # campo `version` del preregistro en ese commit (None si no lo tiene)


@dataclass(frozen=True)
class Trial:
    familia: str
    configuracion: str
    recorded_at: datetime
    git_sha: str
    borrador: bool


def audit_ledger(
    trials: Sequence[Trial], missing_in_ledger: set[str], missing_in_mlflow: set[str],
    family_declared_at: Mapping[str, datetime], commit_time: Mapping[str, datetime],
) -> list[str]:  # fmt: skip
    """Registro completo y honesto: MLflow = registro; ningún ensayo borrador decide; ninguno
    anterior a la declaración de su familia; cada ensayo con un commit conocido."""
    out: list[str] = []
    if missing_in_ledger:
        out.append(f"{len(missing_in_ledger)} runs de MLflow sin alta en el registro")
    if missing_in_mlflow:
        out.append(f"{len(missing_in_mlflow)} altas del registro sin run en MLflow")
    for t in trials:
        if t.borrador:
            out.append(f"{t.familia}/{t.configuracion}: ensayo con código sin commit (borrador)")
        declared = family_declared_at.get(t.familia)
        if declared is None:
            out.append(f"{t.familia}: familia no declarada en config/familias.yaml")
        elif t.recorded_at < declared:
            out.append(
                f"{t.familia}/{t.configuracion}: ensayo anterior a la declaración de la familia"
            )
        if t.git_sha not in commit_time:
            out.append(f"{t.familia}/{t.configuracion}: commit {t.git_sha[:10]} desconocido")
    return out


def audit_prereg(name: str, commits: Sequence[Commit], first_trial: datetime | None) -> list[str]:
    """Preregistro intacto: subido antes del primer ensayo de su familia, y todo cambio posterior
    sube la versión (cambio declarado). `commits` en orden cronológico; fechas con zona horaria."""
    if not commits:
        return [f"{name}: no está en git"]
    if first_trial is None:
        return []
    out: list[str] = []
    if commits[0].at > first_trial:
        out.append(f"{name}: subido a git después del primer ensayo de su familia")
    prev = commits[0].version
    for c in commits[1:]:
        if c.at > first_trial and (c.version is None or prev is None or c.version <= prev):
            out.append(f"{name}: commit {c.sha[:10]} cambia el preregistro sin subir la versión")
        prev = c.version
    return out


def block_drawdowns(returns: Array, blocks: int) -> Array:
    """Caída máxima (positiva) de cada columna dentro de cada bloque contiguo: (bloques, N). Se
    descartan las primeras filas que no llenan un bloque (como en `overfit.pbo`)."""
    t, n = returns.shape
    size = t // blocks
    m = returns[t - size * blocks :].reshape(blocks, size, n)
    lvl = np.cumprod(1.0 + m, axis=1)
    lvl = np.concatenate([np.ones((blocks, 1, n)), lvl], axis=1)
    return np.asarray((1.0 - lvl / np.maximum.accumulate(lvl, axis=1)).max(axis=1))


@dataclass(frozen=True)
class RulePbo:
    p_violation: float  # P(la elegida dentro de muestra rompe su límite fuera de muestra)
    p_none_feasible: float  # combinaciones en las que ninguna cumple dentro de muestra
    combos: int


def rule_pbo(
    returns: Array, preference: Array, limits: Array, blocks: int = 16, margin: float = 0.0
) -> RulePbo:
    """Proxy histórico del sobreajuste de la regla del 1.3 (CSCV de Bailey et al. 2017 con un
    criterio de caída en vez del Sharpe). NO es la regla del 1.3, que mira la probabilidad simulada
    sin margen: aquí se usa la peor caída mensual histórica por bloque con el margen del 1.2, y las
    caídas que cruzan la frontera de un bloque se truncan (se subestiman).

    En cada partición de los bloques en mitades, dentro de muestra se elige la mezcla de mayor
    `preference` (rentabilidad declarada) cuya peor caída por bloque no pasa de su límite; fuera de
    muestra se mira si esa mezcla lo rompe. `limits`: límite − margen mensual, por mezcla.
    `margin`: margen de seguridad ADICIONAL exigido solo dentro de muestra (fuera se mira
    `limits`)."""
    dd = block_drawdowns(returns, blocks)
    order = np.argsort(-preference, kind="stable")
    viol = none = total = 0
    for is_blocks in itertools.combinations(range(blocks), blocks // 2):
        mask = np.zeros(blocks, dtype=bool)
        mask[list(is_blocks)] = True
        ok = dd[mask].max(axis=0) <= limits - margin
        total += 1
        feasible = order[ok[order]]
        if len(feasible) == 0:
            none += 1
            continue
        best = feasible[0]
        viol += bool(dd[~mask, best].max() > limits[best])
    chosen = total - none
    return RulePbo(viol / chosen if chosen else float("nan"), none / total, total)


MARGIN_GRID = tuple(i / 200 for i in range(41))  # 0 a 0,20 de 0,005 en 0,005


def calibrated_margin(
    returns: Array, preference: Array, limits: Array, target: float = 0.05,
    grid: Sequence[float] = MARGIN_GRID, blocks: int = 16,
) -> tuple[float, RulePbo] | None:  # fmt: skip
    """Menor margen de seguridad dentro de muestra (de `grid`, en orden) con el que la tasa de
    fallo fuera de muestra de `rule_pbo` no pasa de `target`; None si ninguno de la rejilla lo
    consigue."""
    for m in grid:
        res = rule_pbo(returns, preference, limits, blocks, m)
        if not np.isnan(res.p_violation) and res.p_violation <= target:
            return m, res
    return None


def data_fingerprint(*parts: Array | Sequence[str]) -> str:
    """sha256 de los datos de entrada (arrays en float64 y etiquetas como fechas), en orden. Misma
    huella y número distinto = fallo de código; huella distinta = datos revisados (§3.3)."""
    import hashlib

    h = hashlib.sha256()
    for part in parts:
        if isinstance(part, np.ndarray):
            arr = np.ascontiguousarray(part, dtype=np.float64)
            h.update(str(arr.shape).encode())
            h.update(arr.tobytes())
        else:
            h.update("\x1f".join(map(str, part)).encode())
        h.update(b"\x1e")
    return h.hexdigest()
