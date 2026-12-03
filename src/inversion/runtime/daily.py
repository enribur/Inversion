"""Un día del runtime (Fase 2): libro → caída real → Risk Engine → plan de órdenes.

TODO el estado se reconstruye desde la base de datos en cada llamada (libro de movimientos,
decisiones del Risk Engine y planes de órdenes, las tres tablas solo de altas). No hay estado en
memoria que se pierda con un reinicio: reiniciar cada día es el modo normal de funcionamiento, y el
gemelo (`runtime.twin`) lo ejerce así.

Reglas de calendario, como el motor validado:
- la decisión mensual del Risk Engine se toma una vez por mes, pendiente hasta que hay datos;
- el plan de órdenes del mes también queda pendiente hasta que sale con éxito (una abstención el
  día de la decisión no deja el mes sin la compra de la aportación ni pierde una venta forzosa);
- la caída que usa la regla es la de la cartera REAL al cierre de la sesión anterior.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import date

import numpy as np
import sqlalchemy as sa
from numpy.typing import NDArray

from inversion.backtest.config import CostConfig, TaxConfig
from inversion.backtest.engine import decision_as_of
from inversion.backtest.market import Market
from inversion.pit.api import PitReader
from inversion.portfolio.ledger import Event, load, replay
from inversion.portfolio.orders import OrderPlan, plan_orders, plan_state, save_plan
from inversion.portfolio.performance import drawdown, twr_index, valuations
from inversion.risk.risk_engine import Decision, RiskEngine, month_key, save
from inversion.risk.system import System

Array = NDArray[np.float64]


@dataclass(frozen=True)
class Context:
    market: Market
    reader: PitReader
    ids: Mapping[str, int]  # clase → instrumento
    costs: CostConfig
    tax_cfg: TaxConfig
    s_tables: Mapping[str, Array]  # mes (AAAA-MM) → tabla S con historia anterior al mes
    max_age_sessions: int = 0
    # Fecha del último precio de cada clase al cierre (por defecto, la del mercado). Los simulacros
    # la sustituyen para inyectar datos atrasados.
    data_dates: Callable[[date], dict[str, date]] | None = field(default=None)


@dataclass(frozen=True)
class DayOutcome:
    day: date
    drawdown_prev: float
    decision: Decision
    plan: OrderPlan | None  # None si hoy no tocaba plan


def last_close_eur(market: Market, iid: int, day: date) -> float | None:
    """Último cierre válido con fecha ≤ `day`, en euros (un festivo de su bolsa no lo pierde)."""
    lv = market.last_valid(iid, day)
    return None if lv is None else market.to_eur(lv[1], market.info[iid].currency, day)


def real_drawdown(events: list[Event], ctx: Context, day: date) -> float:
    """Caída de la cartera real al cierre de la última sesión ANTERIOR a `day`."""
    if not events:
        return 0.0
    start = min(e.valid_from for e in events)
    days = [d for d in ctx.market.sessions(start, day) if d < day]
    if not days:
        return 0.0
    iids = set(ctx.ids.values())
    prices = {d: {i: p for i in iids if (p := last_close_eur(ctx.market, i, d)) is not None}
              for d in days}  # fmt: skip
    vals = valuations([e for e in events if e.valid_from < day], prices, days, ctx.tax_cfg)
    return drawdown(twr_index(vals))


def run_day(
    conn: sa.Connection, account: str, system: System, ctx: Context, day: date
) -> DayOutcome:
    risk = RiskEngine.restore(system, conn, account, ctx.max_age_sessions)
    events = load(conn, account, decision_as_of(day))
    dd = real_drawdown(events, ctx, day)
    month = month_key(day)
    if ctx.data_dates is not None:
        dates = ctx.data_dates(day)
    else:
        dates = {}
        for c, iid in ctx.ids.items():
            lv = ctx.market.last_valid(iid, day)
            if lv is not None:
                dates[c] = lv[0]
    # Calendario publicado de cada bolsa (incluye sesiones futuras conocidas).
    sessions = {c: sorted(ctx.market.bars.get(i, {})) for c, i in ctx.ids.items()}
    decision = risk.decide(day, dd, ctx.s_tables.get(month), dates, sessions)
    save(conn, account, decision)
    plan = None
    ps = plan_state(conn, account)
    if (decision.abstain is None and decision.targets and risk.decided_month == month
            and ps.month != month):  # fmt: skip
        state = replay(events, ctx.tax_cfg, until=day)
        plan = plan_orders(system, decision, ps.targets, state, events, ctx.market, ctx.reader,
                           ctx.ids, ctx.costs, ctx.tax_cfg, account)  # fmt: skip
        save_plan(conn, account, month, plan, decision.targets)
    return DayOutcome(day, dd, decision, plan)
