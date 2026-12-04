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
from datetime import date, datetime

import numpy as np
import pandas as pd
import sqlalchemy as sa
from numpy.typing import NDArray

from inversion.backtest.config import CostConfig, TaxConfig
from inversion.backtest.engine import decision_as_of
from inversion.backtest.market import Market
from inversion.guard import killswitch as K
from inversion.guard.killswitch import GuardConfig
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
    # Guardarraíles del proceso diario (hito 2.4): datos corruptos, pérdida diaria > kσ y señal de
    # vida. None en el gemelo de fidelidad (que reproduce el motor, sin guardarraíles).
    guard: GuardConfig | None = None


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


def real_twr(events: list[Event], ctx: Context, upto: date) -> pd.Series:
    """Índice TWR de la cartera real hasta el cierre de `upto` incluido (últimos cierres ≤ día)."""
    if not events:
        return pd.Series(dtype=float)
    start = min(e.valid_from for e in events)
    days = ctx.market.sessions(start, upto)
    if not days:
        return pd.Series(dtype=float)
    iids = set(ctx.ids.values())
    prices = {d: {i: p for i in iids if (p := last_close_eur(ctx.market, i, d)) is not None}
              for d in days}  # fmt: skip
    vals = valuations([e for e in events if e.valid_from <= upto], prices, days, ctx.tax_cfg)
    return twr_index(vals)


def real_drawdown(events: list[Event], ctx: Context, day: date) -> float:
    """Caída de la cartera real al cierre de la última sesión ANTERIOR a `day`."""
    prior = [d for d in ctx.market.sessions(date(1900, 1, 1), day) if d < day]
    if not prior:
        return 0.0
    idx = real_twr([e for e in events if e.valid_from < day], ctx, prior[-1])
    return drawdown(idx) if len(idx) else 0.0


def _daily_loss(events: list[Event], ctx: Context, day: date, cfg: GuardConfig) -> str | None:
    """Rentabilidad de hoy de la cartera real frente a su σ ex ante con los pesos de ayer."""
    sessions = ctx.market.sessions(date(1900, 1, 1), day)
    if len(sessions) < 2 or sessions[-1] != day:
        return None
    idx = real_twr(events, ctx, day)
    if len(idx) < 2:
        return None
    day_ret = float(idx.iloc[-1] / idx.iloc[-2] - 1)
    prev = sessions[-2]
    st = replay([e for e in events if e.valid_from <= prev], ctx.tax_cfg, until=prev)
    px = {i: last_close_eur(ctx.market, i, prev) for i in st.positions()}
    if any(v is None for v in px.values()):  # sin precio no se valora a 0 (auditoría, M6)
        return None
    nav = st.cash + sum(q * (px[i] or 0.0) for i, q in st.positions().items())
    if nav <= 0:
        return None
    weights = {str(i): q * (px[i] or 0.0) / nav for i, q in st.positions().items()}
    window = sessions[-(cfg.loss_window + 2) : -1]
    closes = pd.DataFrame({str(i): [last_close_eur(ctx.market, i, d) for d in window]
                           for i in st.positions()}, index=window)  # fmt: skip
    return K.daily_loss(day_ret, weights, closes.astype(float).pct_change(), cfg)


def run_day(
    conn: sa.Connection,
    account: str,
    system: System,
    ctx: Context,
    day: date,
    clock: datetime | None = None,
) -> DayOutcome:
    """`clock`: hora real para la señal de vida (en producción, obligatoria: auditoría I3); sin
    ella, la hora de decisión del día (simulación)."""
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
    now = decision_as_of(day)
    if ctx.guard is not None:
        closes = {c: [(d, b.close) for d, b in sorted(ctx.market.bars.get(i, {}).items())
                      if d <= day and ctx.market.valid_bar(i, d) is not None][-6:]
                  for c, i in ctx.ids.items()}  # fmt: skip
        bad = K.data_anomalies(closes, day, ctx.guard)
        if bad:
            # Datos corruptos: esa clase queda sin precio del día → el Risk Engine se abstiene.
            for c in ctx.ids:
                if any(b.startswith(f"{c}:") for b in bad):
                    dates.pop(c, None)
            K.raise_alert(conn, account, "urgente", "datos_corruptos", "; ".join(bad), now)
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
    if ctx.guard is not None:
        loss = _daily_loss(events, ctx, day, ctx.guard)
        if loss and not K.frozen(conn, account):
            K.freeze(conn, account, loss, now, K.RISK)
        K.heartbeat(conn, account, clock or now)
    return DayOutcome(day, dd, decision, plan)
