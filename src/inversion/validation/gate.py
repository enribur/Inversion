"""Auditorías automáticas de la puerta de la Fase 1 (hito 1.6, docs/plan_hito_1_6.md §3).

Cada auditoría devuelve una lista de hallazgos (cadenas); vacía = pasa. Son funciones puras sobre
datos ya leídos (commits, filas del registro), para poder probarlas con casos a mano; la lectura de
git y de la base de datos está en `scripts/puerta_fase1.py`.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime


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
