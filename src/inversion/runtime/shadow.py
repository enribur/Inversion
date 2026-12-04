"""Cuenta sombra (hito 2.6): el ciclo diario completo con datos reales, hasta que exista la cuenta
paper de IBKR. Las aportaciones son las del titular (100 € al inicio, 250 €/mes); las ejecuciones,
simuladas al cierre con el precio límite (como el gemelo). Sirve para probar la operación diaria sin
intervención: datos → Risk Engine → plan → verificador → envío → ejecución → libro.

Dos momentos por sesión (hora de Madrid):
- `morning` (antes de la apertura, con los cierres de ayer ya ingeridos): ejecuta lo enviado ayer,
  apunta aportaciones y operaciones corporativas, y decide (`run_day`) el plan para hoy;
- `submit_window` (media mañana, antes de la subasta de cierre): envía el plan por el circuito real.
Idempotentes: repetir un momento no duplica nada (referencias deterministas, un plan por mes).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

import sqlalchemy as sa

from inversion.backtest.engine import decision_as_of
from inversion.calendar.exchanges import is_session, previous_session
from inversion.portfolio.ledger import load
from inversion.runtime.context import build_context
from inversion.runtime.daily import DayOutcome, run_day
from inversion.runtime.submit import SubmitOutcome, submit_plan
from inversion.runtime.twin import (
    corporate_events,
    execute,
    live_orders,
    owner_flows,
    paper_broker_from_ledger,
)

ACCOUNT = "sombra"
INITIAL, MONTHLY = 100.0, 250.0  # docs/diseno.md §14.3 (titular, 2026-12-02)


@dataclass(frozen=True)
class Skipped:
    reason: str


def morning(engine: sa.Engine, now: datetime, account: str = ACCOUNT) -> DayOutcome | Skipped:
    """Antes de la apertura de `now.date()`: cierra la sesión anterior y decide."""
    today = now.astimezone(UTC).date()
    if not is_session(today):
        return Skipped(f"{today}: sin sesión")
    day = previous_session(today)  # la última sesión cerrada: su cierre ya está ingerido
    system, ctx = build_context(engine, today, now)
    with engine.begin() as conn:
        events = load(conn, account, decision_as_of(day))
        first = min((e.valid_from for e in events), default=day)
        prev = None if not events else previous_session(day)
        if prev is not None and prev < first:
            prev = None
        if prev is not None:
            corporate_events(conn, account, ctx, day, prev)
        owner_flows(conn, account, ctx, day, prev, first.year, INITIAL, MONTHLY)
        if prev is not None:
            execute(conn, account, system, ctx, day, prev,
                    submitted=live_orders(conn, account, system, ctx, day))  # fmt: skip
        return run_day(conn, account, system, ctx, day, clock=now)


def submit_window(engine: sa.Engine, now: datetime,
                  account: str = ACCOUNT) -> SubmitOutcome | Skipped:  # fmt: skip
    """A media mañana de `now.date()`: envía el plan por el circuito real al bróker simulado."""
    today = now.astimezone(UTC).date()
    if not is_session(today):
        return Skipped(f"{today}: sin sesión")
    prev = previous_session(today)
    system, ctx = build_context(engine, today, now)
    assert ctx.guard is not None
    with engine.connect() as conn:  # como en producción: un commit por cambio de estado
        broker = paper_broker_from_ledger(conn, account, system, ctx, today, prev)
        out = submit_plan(conn, account, system, broker, ctx.market, ctx.ids, today, prev, now,
                          ctx.guard, ctx.tax_cfg, durable=conn.commit)  # fmt: skip
        conn.commit()
    return out
