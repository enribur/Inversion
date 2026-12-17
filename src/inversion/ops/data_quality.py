"""Controles de calidad programados (hito 3.0, docs/plan_fase3.md).

Cada mañana laborable, después de la carga de EODHD y antes de la mañana de IBKR, se ejecutan los
controles de `quality.checks` sobre toda la base: las incidencias nuevas quedan abiertas y las que
el proveedor corrigió se resuelven (no se borran). Un bloqueo nuevo en un instrumento del sistema
es un aviso para el titular: el backtester y el runtime ya excluyen ese dato, pero conviene saberlo
(si cae en la última sesión, la mañana se abstendrá por precio atrasado).
"""

from __future__ import annotations

from datetime import datetime

import sqlalchemy as sa

from inversion.backtest.data import symbol_ids
from inversion.guard import killswitch as K
from inversion.quality import checks as Q
from inversion.risk.system import load_system


def system_entities(engine: sa.Engine) -> dict[str, str]:
    """{instrument_id como texto: símbolo} de los instrumentos del sistema."""
    symbols = list(load_system().instruments.values())
    return {str(i): s for s, i in symbol_ids(engine, symbols).items()}


def _total(acc: dict[str, dict[str, int]], sev: str) -> int:
    return sum(v.get(sev, 0) for v in acc.values())


def run(engine: sa.Engine, now: datetime, watch: dict[str, str] | None = None) -> str:
    watch = system_entities(engine) if watch is None else watch
    out = Q.refresh(engine, frozenset(watch), at=now)
    if out.watched_blocks:
        lines = [f"{watch[e]} {d} ({check}, {table})" for check, table, e, d in out.watched_blocks]
        msg = (f"{len(lines)} dato(s) nuevo(s) bloqueado(s) en instrumentos del sistema: "
               + "; ".join(lines[:10]) + ("…" if len(lines) > 10 else ""))  # fmt: skip
        with engine.begin() as conn:
            K.raise_alert_once(conn, K.SYSTEM, "aviso", "calidad_bloqueo", msg, now)
    opened, resolved = out.opened, out.resolved
    return (
        f"abiertas: {_total(opened, 'bloqueo')} bloqueos y {_total(opened, 'aviso')} avisos; "
        f"resueltas: {_total(resolved, 'bloqueo')} bloqueos y {_total(resolved, 'aviso')} "
        f"avisos; en el sistema: {len(out.watched_blocks)}"
    )
