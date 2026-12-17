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

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta
from typing import Any

import numpy as np
import pandas as pd
import sqlalchemy as sa
from numpy.typing import NDArray

from inversion.backtest.config import CostConfig, TaxConfig
from inversion.backtest.engine import decision_as_of
from inversion.backtest.market import Market
from inversion.calendar.exchanges import exchange_sessions, sessions_since
from inversion.guard import killswitch as K
from inversion.guard.killswitch import GuardConfig
from inversion.journal.record import record_inputs
from inversion.pit.api import PitReader
from inversion.portfolio.ledger import Event, load, order_ref_of, replay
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
    # Precio de ejecución del gemelo: «cierre» (lo validado; la cuenta real ejecuta lo que da el
    # bróker) o «apertura» de la sesión (variante D del preregistro 2.7e, solo en la puerta).
    execution: str = "cierre"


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


CALENDAR_AHEAD = timedelta(days=15)  # sesiones futuras del calendario que ve la frescura
REPLAN = "+replan"  # sufijo del mes de un plan extra (preregistro 2.7c)


def class_weights(system: System, positions: Mapping[int, float], cash: float,
                  prices: Mapping[int, float | None],
                  ids: Mapping[str, int]) -> tuple[dict[str, float], float, float]:  # fmt: skip
    """(peso real por clase de risk_limits.yaml, patrimonio, peso de España dentro de la renta
    variable). Una posición sin precio hace la valoración imposible: patrimonio 0."""
    cls_of = {i: c for c, i in ids.items()}
    vals: dict[str, float] = {}
    for i, q in positions.items():
        px = prices.get(i)
        if px is None:
            return {}, 0.0, 0.0
        vals[cls_of[i]] = vals.get(cls_of[i], 0.0) + q * px
    nav = cash + sum(vals.values())
    if nav <= 0:
        return {}, 0.0, 0.0
    w: dict[str, float] = {"liquidez": cash / nav}
    for c, v in vals.items():
        lc = system.limit_class[c].value
        w[lc] = w.get(lc, 0.0) + v / nav
    eq = sum(v for c, v in vals.items() if c in system.equity)
    return w, nav, (vals.get(system.spain, 0.0) / eq if eq > 0 else 0.0)


def plan_expired_unfilled(plan: Mapping[str, object], filled: set[str], day: date,
                          retry_sessions: int) -> list[str]:  # fmt: skip
    """Órdenes del plan sin ejecutar si HOY es la sesión en que caduca su último intento (la
    quinta tras el plan: a la hora de decidir ya se conoce su cierre); si no, ninguna. Solo ese día
    (revisión del 2026-12-04: no semanas después, por una orden vetada que nunca se ejecutará)."""
    orders = plan.get("orders") or []
    assert isinstance(orders, list)
    plan_day = plan["day"]
    assert isinstance(plan_day, date)
    if sessions_since(plan_day, day) != retry_sessions:
        return []
    return [str(o["order_ref"]) for o in orders if o["order_ref"] not in filled]


def band_breaches(system: System, weights: Mapping[str, float], spain_share: float,
                  emergency: bool = False) -> list[tuple[str, float]]:  # fmt: skip
    """Clases con el peso real fuera de [mínimo − banda, máximo + banda] (con los límites de
    emergencia si la decisión lo es) y España fuera de su banda dentro de la renta variable."""
    from inversion.simulation.validate import BAND

    dd = system.limits.drawdown
    out = []
    for cls, band in system.limits.outer_limits.items():
        lo, hi = band.min, band.max
        if emergency and cls.value == "renta_variable":
            lo = min(lo, dd.emergency_min_equity)
        if emergency and cls.value == "liquidez":
            hi = max(hi, dd.emergency_max_liquidity)
        x = weights.get(cls.value, 0.0)
        if x < lo - BAND - 1e-9 or x > hi + BAND + 1e-9:
            out.append((cls.value, x))
    if spain_share > system.limits.spain_band_within_equity.max + BAND + 1e-9:
        out.append(("España (dentro de la renta variable)", spain_share))
    return out


def _band_watch(conn: sa.Connection, account: str, system: System, ctx: Context, day: date,
                events: Sequence[Any], emergency: bool, at: datetime) -> None:  # fmt: skip
    """Fase 4 (plan 4.5): aviso, SIN operar, cuando el peso real sale de la banda entre dos
    revisiones mensuales. Se mide con lo conocido hasta la decisión del día (libro y cierres hasta
    `day`) y desde el patrimonio en que la orden mínima permite corregir (≈ 6.667 €, como la puerta
    de la Fase 2); por debajo, el peso real no es corregible y no se avisa. Una vez por episodio
    (mismas clases) en 31 días."""
    from inversion.simulation.validate import BAND

    state = replay(list(events), ctx.tax_cfg, until=day)
    prices = {i: last_close_eur(ctx.market, i, day) for i in state.positions()}
    w, nav, spain = class_weights(system, state.positions(), state.cash, prices, ctx.ids)
    if not w or nav < system.min_order_eur / BAND:
        return
    out = band_breaches(system, w, spain, emergency)
    if out:
        names = ", ".join(name for name, _x in out)
        K.raise_alert_once(conn, account, "aviso", "fuera_de_banda",
                           f"peso real fuera de banda entre revisiones (solo aviso): {names}", at,
                           within=timedelta(days=31))  # fmt: skip


STRONG_DROP = 0.05  # preregistro 4.9: el umbral de la hipótesis del titular; aquí solo avisa


def _drop_watch(conn: sa.Connection, account: str, system: System, ctx: Context, day: date,
                at: datetime) -> None:  # fmt: skip
    """Aviso, SIN operar, cuando un ETF de renta variable cae un 5 % o más en su última sesión
    conocida (cierre a cierre, con cierres hasta `day`). Petición del titular (2026-12-17); la
    prueba del preregistro 4.9 no encontró ventaja en vender tras esas caídas, así que el sistema
    sigue su regla. Una vez por ETF y sesión."""
    for c in system.equity:
        iid = ctx.ids.get(c)
        if iid is None:
            continue
        last = ctx.market.last_valid(iid, day)
        if last is None or (day - last[0]).days > 5:
            continue
        prev = ctx.market.last_valid(iid, last[0] - timedelta(days=1))
        if prev is None or prev[1] <= 0:
            continue
        r = last[1] / prev[1] - 1.0
        if r <= -STRONG_DROP:
            K.raise_alert_once(conn, account, "aviso", "caida_fuerte",
                               f"{c}: {r:+.1%} en la sesión del {last[0]} (solo aviso; el sistema "
                               "sigue su regla)", at, within=timedelta(days=7))  # fmt: skip


def replan_due(system: System, plan: Mapping[str, object], filled: set[str], day: date,
               weights: Mapping[str, float], nav: float, spain_share: float,
               retry_sessions: int, emergency: bool = False) -> str | None:  # fmt: skip
    """Preregistro 2.7c-2.7d: motivo para un plan extra hoy, o None. Hace falta que hoy caduque
    alguna orden del último plan sin ejecutarse y que el peso real quede fuera de [mínimo − banda,
    máximo + banda] de alguna clase (con los límites de emergencia si la decisión lo es) o España
    fuera de su banda dentro de la renta variable + la banda, con patrimonio ≥ compra mínima / banda
    (≈ 6.667 €)."""
    from inversion.simulation.validate import BAND

    unfilled = plan_expired_unfilled(plan, filled, day, retry_sessions)
    if not unfilled or nav < system.min_order_eur / BAND:
        return None
    out = [f"{name} {x:.3f}" for name, x in band_breaches(system, weights, spain_share, emergency)]
    if not out:
        return None
    return f"{len(unfilled)} órdenes caducadas sin ejecutar y fuera de banda: " + ", ".join(out)


def run_day(
    conn: sa.Connection,
    account: str,
    system: System,
    ctx: Context,
    day: date,
    clock: datetime | None = None,
    known_by: datetime | None = None,
) -> DayOutcome:
    """`clock`: hora real para la señal de vida (en producción, obligatoria: auditoría I3); sin
    ella, la hora de decisión del día (simulación).

    `known_by`: hasta cuándo se lee el libro. Por defecto, la hora de decisión del día (el gemelo
    y la sombra apuntan sus movimientos a esa hora). En la cuenta del bróker el extracto del día
    llega a la mañana siguiente y se apunta con su hora real de llegada: se lee hasta `known_by`
    (la hora real de la decisión) y solo lo que tiene fecha valor hasta `day` (nada de la sesión
    siguiente)."""
    risk = RiskEngine.restore(system, conn, account, ctx.max_age_sessions)
    events = load(conn, account, known_by or decision_as_of(day))
    if known_by is not None:
        events = [e for e in events if e.valid_from <= day]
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
            K.raise_alert(
                conn, account, "urgente", "datos_corruptos", "; ".join(bad), clock or now
            )  # hora real: con la de decisión no salía en el resumen
    # Calendario publicado de cada bolsa, con las sesiones futuras conocidas (así un festivo local
    # no parece un calendario desactualizado). No sale de los días con precio: en el backtest
    # incluirían barras futuras y un hueco de datos pasaría por festivo (auditoría 2026-12-08, D2).
    first = min(dates.values(), default=day)
    sessions = {c: exchange_sessions(ctx.market.info[i].exchange, first, day + CALENDAR_AHEAD)
                for c, i in ctx.ids.items()}  # fmt: skip
    decision = risk.decide(day, dd, ctx.s_tables.get(month), dates, sessions)
    decision_id = save(conn, account, decision)
    if ctx.guard is not None:  # producción: foto de las entradas para el diario (hito 3.1)
        s_table = ctx.s_tables.get(month)
        last = max(events, key=lambda e: e.known_at, default=None)
        try:
            # En un savepoint: si la foto falla, se pierde la foto, no la decisión de producción
            # (revisión independiente 3.5). El fallo se avisa para corregirlo ese mismo día.
            with conn.begin_nested():
                _record_photo(conn, ctx, decision_id, account, day, dates, dd, month, s_table,
                              events, last, known_by or now, clock or now)  # fmt: skip
        except Exception as e:
            K.raise_alert_once(conn, account, "aviso", "diario_sin_foto",
                               f"{day}: no se pudo guardar la foto de la decisión {decision_id}: "
                               f"{type(e).__name__}: {e}"[:500], clock or now)  # fmt: skip
    if ctx.guard is not None and (decision.abstain or decision.vetoes):  # no en el backtest
        # El Risk Engine se abstiene o veta: sin plan nuevo, así que el resumen no lo mostraba y
        # nadie se enteraba (segunda revisión independiente 2026-12-16, 2). Una vez al día.
        what = decision.abstain or "; ".join(decision.vetoes)
        K.raise_alert_once(conn, account, "aviso", "abstencion" if decision.abstain else "veto",
                           f"{day}: el Risk Engine {'se abstiene' if decision.abstain else 'veta'}"
                           f": {what}", clock or now)  # fmt: skip
    plan = None
    ps = plan_state(conn, account)
    base_month = (ps.month or "").split("+")[0] or None
    if (decision.abstain is None and decision.targets and risk.decided_month == month
            and base_month != month):  # fmt: skip
        state = replay(events, ctx.tax_cfg, until=day)
        plan = plan_orders(system, decision, ps.targets, state, events, ctx.market, ctx.reader,
                           ctx.ids, ctx.costs, ctx.tax_cfg, account)  # fmt: skip
        save_plan(conn, account, month, plan, decision.targets)
    elif (decision.abstain is None and decision.targets and ps.last is not None
          and base_month == month and not str(ps.month).endswith(REPLAN)):  # fmt: skip
        # Preregistro 2.7c: una orden caducó sin ejecutarse y la cartera quedó fuera de banda →
        # un plan extra hoy, con la misma política, en vez de esperar al mes siguiente.
        retry = ctx.guard.retry_sessions if ctx.guard is not None else 5
        filled = {order_ref_of(e.ref) for e in events if e.ref}
        why = None
        if plan_expired_unfilled(ps.last, filled, day, retry):  # lo barato primero
            state = replay(events, ctx.tax_cfg, until=day)
            prices = {i: last_close_eur(ctx.market, i, day) for i in state.positions()}
            w, nav, spain = class_weights(system, state.positions(), state.cash, prices, ctx.ids)
            why = replan_due(system, ps.last, filled, day, w, nav, spain, retry,
                             emergency=decision.emergency)  # fmt: skip
        if why:
            plan = plan_orders(system, decision, ps.targets, state, events, ctx.market,
                               ctx.reader, ctx.ids, ctx.costs, ctx.tax_cfg, account)  # fmt: skip
            plan = replace(plan, notes=(*plan.notes, f"plan extra (preregistro 2.7c): {why}"))
            save_plan(conn, account, month + REPLAN, plan, decision.targets)
    if ctx.guard is not None:
        _drop_watch(conn, account, system, ctx, day, clock or now)
    if ctx.guard is not None and decision.abstain is None:
        _band_watch(conn, account, system, ctx, day, events, decision.emergency, clock or now)
    if ctx.guard is not None:
        loss = _daily_loss(events, ctx, day, ctx.guard)
        if loss and not K.frozen(conn, account):
            K.freeze(conn, account, loss, clock or now, K.RISK)
        K.heartbeat(conn, account, clock or now)
    return DayOutcome(day, dd, decision, plan)


def _record_photo(
    conn: sa.Connection,
    ctx: Context,
    decision_id: int,
    account: str,
    day: date,
    dates: dict[str, date],
    dd: float,
    month: str,
    s_table: Any,
    events: Sequence[Any],
    last: Any,
    known_by: datetime,
    clock: datetime,
) -> None:
    """Foto de las entradas de una decisión de producción para el diario (hito 3.1)."""
    record_inputs(
        conn, decision_id=decision_id, account=account, day=day,
        known_by=known_by, clock=clock, ids=ctx.ids, dates=dates,
        exchanges={c: ctx.market.info[i].exchange for c, i in ctx.ids.items()},
        closes={c: last_close_eur(ctx.market, i, day) for c, i in ctx.ids.items()},
        drawdown_prev=dd, s_month=month,
        s_table=None if s_table is None else [float(x) for x in s_table],
        ledger={"movimientos": len(events), "ultima_ref": last.ref if last else None,
                "ultimo_known_at": last.known_at.isoformat() if last else None},
        max_age_sessions=ctx.max_age_sessions,
    )  # fmt: skip
