"""Contexto de producción del runtime (hito 2.6): lo que la puerta construía en sus scripts, con los
datos de hoy y sin fecha de fin fija.

- Instrumentos: los de `config/sistema_fase1.yaml` (oro 8PSG desde 2020-04).
- Mercado: barras desde tres años antes (riesgo diario, caída real y operaciones corporativas de la
  cuenta), hasta hoy.
- Tabla S de la regla: la del mes de la decisión con la historia mensual ANTERIOR al mes
  (`monthly_tables`), como la regla que corre en la puerta (historia creciente; declarado).
"""

from __future__ import annotations

from datetime import UTC, date, datetime

import pandas as pd
import sqlalchemy as sa

from inversion.backtest.config import load_costs, load_tax
from inversion.backtest.data import load_market, symbol_ids
from inversion.db import schema as S
from inversion.guard.killswitch import load_guard_config
from inversion.pit.api import SqlPitReader
from inversion.risk.survival import monthly_tables
from inversion.risk.system import System, load_system
from inversion.runtime.daily import Context
from inversion.simulation.inputs import load_history


def build_context(engine: sa.Engine, today: date, now: datetime | None = None,
                  months_back: int = 2) -> tuple[System, Context]:  # fmt: skip
    """Sistema y contexto para decidir con los datos conocidos en `now` (por defecto, ahora)."""
    now = now or datetime.now(UTC)
    system = load_system()
    reader = SqlPitReader(engine, S.metadata)
    ids_by_symbol = symbol_ids(engine, list(system.instruments.values()))
    ids = {c: ids_by_symbol[s] for c, s in system.instruments.items()}
    market = load_market(engine, list(ids.values()), date(today.year - 3, 1, 1), today)
    rets = load_history(engine, reader, now).returns[list(system.classes)]
    months = pd.period_range(pd.Period(today, "M") - months_back, pd.Period(today, "M"), freq="M")
    tables = {f"{y:04d}-{m:02d}": s for (y, m), s in
              monthly_tables(rets, list(system.steps), system.horizon, months).items()}  # fmt: skip
    guard = load_guard_config()
    ctx = Context(market, reader, ids, load_costs(), load_tax(), tables, guard=guard,
                  max_age_sessions=guard.max_age_sessions)  # fmt: skip
    return system, ctx
