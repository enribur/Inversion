"""Lo que se apunta en el diario en el momento de decidir (hito 3.1).

- `record_inputs`: la foto de las entradas de cada decisión de producción del Risk Engine, en la
  misma transacción que la decisión: configuración (sha256 de cada fichero), versión del código,
  último precio de cada clase con su `known_at` (prueba de que no se usó nada posterior), caída,
  tabla S y movimientos del libro leídos. Con ella se puede recalcular la decisión.
- `record_human`: una decisión del titular con su motivo (solo altas).
"""

from __future__ import annotations

import hashlib
import os
import subprocess
from collections.abc import Mapping, Sequence
from datetime import date, datetime
from pathlib import Path
from typing import Any

import sqlalchemy as sa

from inversion.core.config import REPO_ROOT, config_dir
from inversion.db.schema import HUMAN_KINDS, decision_input, human_decision, quality_issue

CODE_REV_ENV = "INVERSION_CODE_REV"  # la pone la imagen de Docker (ARG REVISION)


def code_rev() -> str:
    rev = os.environ.get(CODE_REV_ENV, "")
    if rev:
        return rev
    try:
        out = subprocess.run(
            ["git", "-C", str(REPO_ROOT), "rev-parse", "--short", "HEAD"],
            capture_output=True,
            text=True,
            timeout=5,
            check=True,
        )
        return out.stdout.strip() or "desconocida"
    except (OSError, subprocess.SubprocessError):
        return "desconocida"


def config_fingerprint(root: Path | None = None) -> dict[str, str]:
    """{fichero: sha256} de cada YAML de configuración."""
    base = root or config_dir()
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(base.glob("*.yaml"))}


def _known_at(conn: sa.Connection, iid: int, day: date, known_by: datetime) -> str | None:
    """known_at de la versión del precio que leyó la decisión: la más reciente conocida hasta
    `known_by` (antes, la más reciente al guardar la foto, que podía ser una corrección posterior;
    revisión independiente del 17-12). None si no se puede saber (tests sin la tabla)."""
    try:
        with conn.begin_nested():
            v = conn.execute(
                sa.text(
                    "SELECT max(known_at) FROM price_daily"
                    " WHERE instrument_id = :i AND valid_from = :d AND known_at <= :k"
                ),
                {"i": iid, "d": day, "k": known_by},
            ).scalar()
    except sa.exc.DBAPIError:
        return None
    return None if v is None else (v.isoformat() if hasattr(v, "isoformat") else str(v))


def record_inputs(
    conn: sa.Connection,
    *,
    decision_id: int,
    account: str,
    day: date,
    known_by: datetime,
    clock: datetime,
    ids: Mapping[str, int],
    dates: Mapping[str, date],
    exchanges: Mapping[str, str],
    closes: Mapping[str, float | None],
    drawdown_prev: float,
    s_month: str,
    s_table: Sequence[float] | None,
    ledger: Mapping[str, Any],
    max_age_sessions: int,
    config: Mapping[str, str] | None = None,
) -> None:
    prices: dict[str, Any] = {}
    for c, iid in ids.items():
        d = dates.get(c)
        prices[c] = {
            "instrument_id": iid,
            "bolsa": exchanges.get(c),
            "fecha": d.isoformat() if d else None,
            "cierre": closes.get(c),
            "known_at": _known_at(conn, iid, d, known_by) if d else None,
        }
    # Bloqueos de calidad vigentes en las ETFs de la decisión (revisión 3.5, I3): la reconstrucción
    # sabe así qué datos estaban excluidos ese día aunque las incidencias cambien después.
    blocks: dict[str, list[dict[str, str]]] = {c: [] for c in ids}
    by_id = {str(iid): c for c, iid in ids.items()}
    for entity, day_, check in conn.execute(
        sa.select(quality_issue.c.entity, quality_issue.c.valid_from, quality_issue.c.check_name)
        .where(
            quality_issue.c.table_name == "price_daily",
            quality_issue.c.severity == "bloqueo",
            quality_issue.c.resolved_at.is_(None),
            quality_issue.c.entity.in_(list(by_id)),
        )
        .order_by(quality_issue.c.entity, quality_issue.c.valid_from)
    ).all():
        blocks[by_id[str(entity)]].append({"fecha": day_.isoformat(), "control": str(check)})
    conn.execute(
        decision_input.insert().values(
            risk_decision_id=decision_id,
            account=account,
            day=day,
            known_by=known_by,
            clock=clock,
            code_rev=code_rev(),
            config=dict(config if config is not None else config_fingerprint()),
            data={"precios": prices, "bloqueos": blocks, "max_age_sessions": max_age_sessions},
            drawdown_prev=float(drawdown_prev),
            s_month=s_month,
            s_table=None if s_table is None else [float(x) for x in s_table],
            ledger=dict(ledger),
        )
    )


def record_human(
    conn: sa.Connection,
    *,
    at: datetime,
    kind: str,
    summary: str,
    reason: str,
    account: str | None = None,
    ref: str | None = None,
    recorded_by: str = "claude",
) -> int:
    """Una decisión del titular. `recorded_by`: quién la apunta (el titular la toma siempre)."""
    if kind not in HUMAN_KINDS:
        raise ValueError(f"tipo de decisión humana desconocido: {kind} (válidos: {HUMAN_KINDS})")
    if not summary.strip() or not reason.strip():
        raise ValueError("una decisión humana necesita resumen y motivo")
    if at.tzinfo is None:
        raise ValueError("la hora de la decisión necesita zona horaria")
    res = conn.execute(
        human_decision.insert().values(
            at=at,
            kind=kind,
            account=account,
            summary=summary.strip(),
            reason=reason.strip(),
            ref=ref,
            recorded_by=recorded_by,
        )
    )
    pk = res.inserted_primary_key
    assert pk is not None
    return int(pk[0])
