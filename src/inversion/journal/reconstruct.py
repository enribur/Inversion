"""Recalcular una decisión desde el diario (hito 3.1): «cada decisión, reconstruible».

Con la foto de `decision_input` (caída, tabla S, fecha del último precio de cada clase y su bolsa)
y el estado del Risk Engine restaurado con las decisiones ANTERIORES, se vuelve a decidir y se
compara con lo guardado. Si la configuración del sistema cambió desde entonces, no es comparable y
se dice (no se fuerza un resultado).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import numpy as np
import sqlalchemy as sa

from inversion.calendar.exchanges import exchange_sessions
from inversion.db.schema import decision_input, risk_decision
from inversion.risk.risk_engine import RiskEngine
from inversion.risk.system import System
from inversion.runtime.daily import CALENDAR_AHEAD

TOL = 1e-9


@dataclass(frozen=True)
class Check:
    decision_id: int
    day: date
    status: str  # coincide | difiere | no_comparable | sin_foto
    detail: str


def reconstruct(conn: sa.Connection, decision_id: int, system: System) -> Check:
    d = (
        conn.execute(sa.select(risk_decision).where(risk_decision.c.id == decision_id))
        .mappings()
        .one()
    )
    i = (
        conn.execute(
            sa.select(decision_input).where(decision_input.c.risk_decision_id == decision_id)
        )
        .mappings()
        .first()
    )
    if i is None:
        return Check(decision_id, d["day"], "sin_foto", "decisión anterior al diario (hito 3.1)")
    if d["config_sha"] != system.config_sha:
        return Check(
            decision_id,
            d["day"],
            "no_comparable",
            f"configuración distinta ({str(d['config_sha'])[:8]} → {system.config_sha[:8]})",
        )
    data = i["data"]
    prices = data["precios"]
    dates = {c: date.fromisoformat(p["fecha"]) for c, p in prices.items() if p["fecha"]}
    day = d["day"]
    first = min(dates.values(), default=day)
    sessions = {
        c: exchange_sessions(p["bolsa"], first, day + CALENDAR_AHEAD) for c, p in prices.items()
    }
    eng = RiskEngine.restore(
        system, conn, str(d["account"]), int(data["max_age_sessions"]), before_id=decision_id
    )
    s_table = None if i["s_table"] is None else np.asarray(i["s_table"], dtype=float)
    again = eng.decide(day, float(i["drawdown_prev"]), s_table, dates, sessions)
    diffs = []
    if again.step != d["step"]:
        diffs.append(f"escalón {d['step']} → {again.step}")
    stored = {k: float(v) for k, v in (d["targets"] or {}).items()}
    if set(stored) != set(again.targets) or any(
        abs(stored[k] - again.targets[k]) > TOL for k in stored
    ):
        diffs.append(f"objetivos {stored} → {again.targets}")
    if (d["abstain"] or None) != (again.abstain or None):
        diffs.append(f"abstención «{d['abstain']}» → «{again.abstain}»")
    if list(d["vetoes"] or []) != list(again.vetoes):
        diffs.append(f"vetos {d['vetoes']} → {list(again.vetoes)}")
    if (d["month"] or None) != (again.month or None):
        diffs.append(f"mes {d['month']} → {again.month}")
    if diffs:
        return Check(decision_id, day, "difiere", "; ".join(diffs))
    return Check(decision_id, day, "coincide", again.reason or "sin cambios")


def reconstruct_all(conn: sa.Connection, account: str, system: System) -> list[Check]:
    ids = (
        conn.execute(
            sa.select(risk_decision.c.id)
            .where(risk_decision.c.account == account)
            .order_by(risk_decision.c.id)
        )
        .scalars()
        .all()
    )
    return [reconstruct(conn, int(x), system) for x in ids]
