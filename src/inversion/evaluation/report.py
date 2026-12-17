"""Informe mensual y trimestral de evaluación (hito 3.2).

Mide; no ajusta nada (una idea que salga de aquí es una hipótesis que se preregistra). Para cada
cuenta: rentabilidad (TWR) del periodo, valor y aportaciones, caída máxima, pesos reales frente a
objetivos y bandas, costes previstos frente a reales, abstenciones, vetos, congelaciones y alertas.
Para el sistema:
- **benchmark** (decisión 8 de la Fase 1): la mezcla fija del escalón 0 reequilibrada cada mes, con
  las series mensuales empalmadas de las clases (las mismas de la regla), sin costes: ESTIMACIÓN;
- **intervalo esperado**: percentiles 5-50-95 de la rentabilidad de esa mezcla en todas las
  ventanas históricas de la misma duración (meses), con la historia conocida al final del periodo:
  sirve para decir si el resultado es normal, no para predecir;
- **fidelidad**: si la cuenta paper y la sombra tomaron la misma decisión mensual;
- **atribución** (trimestral): contribución de cada clase a la mezcla y lo que se aparta la cuenta
  de ella (asignación frente a lo demás: deriva, caja sin invertir y costes).

Con 100 € y sin operaciones, el informe lo dice: durante meses solo mide que el sistema hace lo que
dice (docs/plan_fase3.md §0.4).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import sqlalchemy as sa

from inversion.db.schema import alert, guard_event, order_plan, order_submission, risk_decision
from inversion.journal.view import Entry, entries
from inversion.portfolio.ledger import Event, Kind, load, order_ref_of, replay
from inversion.risk.system import System
from inversion.runtime.daily import Context, class_weights, last_close_eur, real_twr

MAD = ZoneInfo("Europe/Madrid")
QUANTILES = (0.05, 0.5, 0.95)


@dataclass(frozen=True)
class Period:
    first: date  # primer día
    last: date  # último día (incluido)

    @property
    def months(self) -> int:
        return (self.last.year - self.first.year) * 12 + self.last.month - self.first.month + 1

    @property
    def label(self) -> str:
        if self.months == 1:
            return f"{self.first:%Y-%m}"
        return f"{self.first:%Y-%m} a {self.last:%Y-%m}"

    def bounds(self) -> tuple[datetime, datetime]:
        """[inicio, fin) en hora de Madrid, para filtrar registros por hora."""
        return (
            datetime.combine(self.first, time(0), MAD),
            datetime.combine(self.last + timedelta(days=1), time(0), MAD),
        )


def month_period(any_day: date) -> Period:
    first = any_day.replace(day=1)
    nxt = (first.replace(day=28) + timedelta(days=4)).replace(day=1)
    return Period(first, nxt - timedelta(days=1))


def quarter_period(last_month_day: date) -> Period:
    end = month_period(last_month_day)
    q0 = (end.first.month - 1) // 3 * 3 + 1
    return Period(end.first.replace(month=q0), end.last)


@dataclass(frozen=True)
class ExecMeasures:
    """Fase 4 (plan 4.4, preregistro_fase4.yaml): cómo se ejecutó lo enviado al bróker. HECHOS del
    libro (ejecuciones del extracto Flex) y del registro de envíos; nada estimado."""

    sent: int  # órdenes del sistema enviadas en el periodo
    filled: int  # con lo buscado ejecutado entero
    partial: int  # con alguna ejecución, pero menos de lo buscado
    unfilled: int  # enviadas y sin ninguna ejecución
    rejected: int  # con algún rechazo del bróker
    warn_2161: int  # con el aviso 2161 de IBKR (precio límite acotado)
    fills: int  # ejecuciones (una por orden y día)
    shortfall_prev_close_bp: float | None  # media; > 0 = peor que el cierre anterior al envío
    shortfall_close_bp: float | None  # media; > 0 = peor que el cierre del día de ejecución
    model_slippage_bp: float
    fees_real: float
    fees_model: float


def _mean(xs: Sequence[float]) -> float | None:
    return sum(xs) / len(xs) if xs else None


def execution_measures(
    events: Sequence[Event],
    submissions: Sequence[Mapping[str, object]],
    period: Period,
    close: Callable[[int, date], float | None],
    prev_close: Callable[[int, date], float | None],
    model_fee: Callable[[int, float], float],
    model_slippage_bp: float,
) -> ExecMeasures:
    """`submissions`: filas de order_submission (order_ref, day, status, detail, order) de la
    cuenta, en orden de alta. `close(iid, día)`: cierre en euros de ese día; `prev_close`: el de la
    sesión anterior (la base del precio límite). Solo datos hasta el final del periodo."""
    subs = [s for s in submissions if period.first <= s["day"] <= period.last]  # type: ignore[operator]
    sent = {str(s["order_ref"]) for s in subs if s["status"] == "enviada"}
    rejected = {str(s["order_ref"]) for s in subs if s["status"] == "rechazada"}
    warn = {str(s["order_ref"]) for s in subs if "2161" in str(s.get("detail") or "")}
    want: dict[str, float] = {}
    for s in submissions:  # la primera vez que se registró (tras el recorte al límite)
        o = s.get("order")
        if isinstance(o, Mapping) and "qty" in o:
            want.setdefault(str(s["order_ref"]), float(o["qty"]))
    trades = [e for e in events if e.kind in (Kind.COMPRA, Kind.VENTA) and e.qty
              and e.valid_from <= period.last]  # fmt: skip
    done: dict[str, float] = {}
    for e in trades:
        done[order_ref_of(e.ref)] = done.get(order_ref_of(e.ref), 0.0) + float(e.qty)
    filled = sum(1 for r in sent if done.get(r, 0.0) >= want.get(r, float("inf")) - 1e-9)
    partial = sum(1 for r in sent if 0 < done.get(r, 0.0) < want.get(r, 0.0) - 1e-9)
    unfilled = sum(1 for r in sent if done.get(r, 0.0) <= 0)
    gaps_prev: list[float] = []
    gaps_close: list[float] = []
    fees_real = fees_model = 0.0
    inside = [e for e in trades if period.first <= e.valid_from]
    for e in inside:
        gross = (-e.cash_eur - e.fee_eur) if e.kind == Kind.COMPRA else (e.cash_eur + e.fee_eur)
        price, side = gross / float(e.qty), (1 if e.kind == Kind.COMPRA else -1)
        fees_real += abs(e.fee_eur)
        assert e.instrument_id is not None
        fees_model += model_fee(e.instrument_id, abs(gross))
        for ref, out in ((prev_close(e.instrument_id, e.valid_from), gaps_prev),
                         (close(e.instrument_id, e.valid_from), gaps_close)):  # fmt: skip
            if ref:
                out.append(side * (price / ref - 1.0) * 1e4)
    return ExecMeasures(len(sent), filled, partial, unfilled, len(rejected), len(warn),
                        len(inside), _mean(gaps_prev), _mean(gaps_close), model_slippage_bp,
                        round(fees_real, 2), round(fees_model, 2))  # fmt: skip


@dataclass(frozen=True)
class AccountEval:
    account: str
    nav_start: float | None
    nav_end: float | None
    flows: float
    twr: float | None
    max_dd: float | None
    invested: float | None  # parte del patrimonio en títulos al final
    weights: dict[str, float]
    costs_planned: float
    costs_real: float
    orders_planned: int
    fills: int
    abstentions: int
    vetoes: int
    freezes: int
    alerts: dict[str, int]
    monthly: dict[str, tuple[int, dict[str, float]]]  # mes → (escalón, objetivos)
    execution: ExecMeasures | None = None  # solo las cuentas del bróker (Fase 4, plan 4.4)


@dataclass(frozen=True)
class Report:
    period: Period
    accounts: list[AccountEval]
    benchmark: float | None
    benchmark_classes: dict[str, float]  # rentabilidad de cada clase en el periodo
    expected: tuple[float, float, float] | None
    windows: int  # ventanas históricas del intervalo
    fidelity: list[str]
    human: list[Entry]
    attribution: dict[str, float] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)


# --- Cálculos puros -------------------------------------------------------------------------------


def mix_monthly(history: pd.DataFrame, weights: Mapping[str, float]) -> pd.Series:
    """Rentabilidad mensual de la mezcla reequilibrada cada mes (sin costes)."""
    cols = [c for c in weights if c in history.columns]
    w = np.array([weights[c] for c in cols])
    return pd.Series(history[cols].to_numpy() @ w, index=history.index)


def expected_interval(
    monthly: pd.Series, months: int, before: date, qs: Sequence[float] = QUANTILES
) -> tuple[tuple[float, ...], int] | None:
    """Percentiles de la rentabilidad compuesta en ventanas de `months` meses, solo con meses
    anteriores al periodo evaluado (`before`): el resultado del periodo no entra en su intervalo."""
    m = monthly[monthly.index < pd.Timestamp(before)]
    if len(m) < months + 12:
        return None
    growth = np.log1p(m.to_numpy())
    roll = np.exp(np.convolve(growth, np.ones(months), "valid")) - 1.0
    return tuple(float(np.quantile(roll, q)) for q in qs), len(roll)


def period_return(monthly: pd.Series, period: Period) -> float | None:
    idx = pd.DatetimeIndex(monthly.index)
    sel = monthly[(idx >= pd.Timestamp(period.first)) & (idx <= pd.Timestamp(period.last))]
    if len(sel) != period.months:
        return None  # falta algún mes: no se inventa
    return float(np.prod(1.0 + sel.to_numpy()) - 1.0)


# --- Cuentas ---------------------------------------------------------------------------------


def _count(conn: sa.Connection, q: sa.Select) -> int:  # type: ignore[type-arg]
    return int(conn.execute(sa.select(sa.func.count()).select_from(q.subquery())).scalar() or 0)


def account_eval(
    conn: sa.Connection, account: str, system: System, ctx: Context, period: Period, now: datetime
) -> AccountEval:
    start, end = period.bounds()
    events: list[Event] = [e for e in load(conn, account, now) if e.valid_from <= period.last]
    flows = sum(
        e.cash_eur for e in events if e.kind == Kind.APORTACION and period.first <= e.valid_from
    )
    twr = max_dd = nav_start = nav_end = invested = None
    weights: dict[str, float] = {}
    if events:
        idx = real_twr(events, ctx, period.last)
        if len(idx):
            before = idx[idx.index < pd.Timestamp(period.first)]
            inside = idx[idx.index >= pd.Timestamp(period.first)]
            base = float(before.iloc[-1]) if len(before) else float(inside.iloc[0])
            if len(inside):
                twr = float(inside.iloc[-1]) / base - 1.0
                path = pd.concat([pd.Series([base]), inside.reset_index(drop=True)])
                max_dd = float((1.0 - path / path.cummax()).max())
        state = replay(events, ctx.tax_cfg, until=period.last)
        prices = {i: last_close_eur(ctx.market, i, period.last) for i in state.positions()}
        weights, nav, _spain = class_weights(system, state.positions(), state.cash, prices, ctx.ids)
        nav_end = nav if weights else None
        invested = (nav - state.cash) / nav if weights and nav > 0 else None
        prev = [e for e in events if e.valid_from < period.first]
        if prev:
            st0 = replay(prev, ctx.tax_cfg, until=period.first - timedelta(days=1))
            px0 = {
                i: last_close_eur(ctx.market, i, period.first - timedelta(days=1))
                for i in st0.positions()
            }
            w0, nav0, _ = class_weights(system, st0.positions(), st0.cash, px0, ctx.ids)
            nav_start = nav0 if w0 else None
        else:
            nav_start = 0.0
    in_period = [e for e in events if period.first <= e.valid_from]
    real = sum(abs(e.fee_eur) for e in in_period if e.kind in (Kind.COMPRA, Kind.VENTA))
    real += sum(-e.cash_eur for e in in_period if e.kind == Kind.COMISION)
    fills = sum(
        1 for e in events if period.first <= e.valid_from and e.kind in (Kind.COMPRA, Kind.VENTA)
    )
    plans = (
        conn.execute(
            sa.select(order_plan.c.orders).where(
                order_plan.c.account == account,
                order_plan.c.day >= period.first,
                order_plan.c.day <= period.last,
            )
        )
        .scalars()
        .all()
    )
    planned_orders = [o for orders in plans for o in (orders or [])]
    decisions = (
        conn.execute(
            sa.select(risk_decision)
            .where(
                risk_decision.c.account == account,
                risk_decision.c.day >= period.first,
                risk_decision.c.day <= period.last,
            )
            .order_by(risk_decision.c.id)
        )
        .mappings()
        .all()
    )
    monthly = {
        str(d["month"]): (int(d["step"]), {k: float(v) for k, v in d["targets"].items()})
        for d in decisions
        if d["month"]
    }
    freezes = _count(
        conn,
        sa.select(guard_event.c.id).where(
            guard_event.c.account == account,
            guard_event.c.kind.in_(("congelar", "congelar_riesgo")),
            guard_event.c.at >= start,
            guard_event.c.at < end,
        ),
    )
    levels = conn.execute(
        sa.select(alert.c.level, sa.func.count())
        .where(alert.c.account == account, alert.c.at >= start, alert.c.at < end)
        .group_by(alert.c.level)
    ).all()
    execution = None
    if account.startswith("ibkr"):
        execution = _execution(conn, account, ctx, events, period)
    return AccountEval(
        execution=execution,
        account=account,
        nav_start=nav_start,
        nav_end=nav_end,
        flows=flows,
        twr=twr,
        max_dd=max_dd,
        invested=invested,
        weights=weights,
        costs_planned=sum(float(o.get("est_costs_eur", 0.0)) for o in planned_orders),
        costs_real=real,
        orders_planned=len(planned_orders),
        fills=fills,
        abstentions=sum(1 for d in decisions if d["abstain"]),
        vetoes=sum(1 for d in decisions if d["vetoes"]),
        freezes=freezes,
        alerts={str(k): int(n) for k, n in levels},
        monthly=monthly,
    )


def _execution(conn: sa.Connection, account: str, ctx: Context, events: Sequence[Event],
               period: Period) -> ExecMeasures:  # fmt: skip
    from inversion.backtest.config import Tariff
    from inversion.backtest.costs import commission
    from inversion.calendar.exchanges import previous_session

    rows = conn.execute(sa.select(order_submission.c.order_ref, order_submission.c.day,
                                  order_submission.c.status, order_submission.c.detail,
                                  order_submission.c.order)
                        .where(order_submission.c.account == account)
                        .order_by(order_submission.c.id)).mappings().all()  # fmt: skip

    def close(iid: int, d: date) -> float | None:
        bar = ctx.market.bars.get(iid, {}).get(d)
        return (
            None if bar is None else ctx.market.to_eur(bar.close, ctx.market.info[iid].currency, d)
        )

    def prev_close(iid: int, d: date) -> float | None:
        return last_close_eur(ctx.market, iid, previous_session(d))

    def fee(iid: int, value: float) -> float:
        return commission(ctx.costs, Tariff.FIJA, ctx.market.info[iid].exchange, value)

    return execution_measures(events, [dict(r) for r in rows], period, close, prev_close, fee,
                              float(ctx.costs.slippage_bp))  # fmt: skip


def fidelity(evals: Sequence[AccountEval]) -> list[str]:
    by = {a.account: a for a in evals}
    paper, shadow = by.get("ibkr_paper"), by.get("sombra")
    if paper is None or shadow is None:
        return []
    out = []
    for month in sorted(set(paper.monthly) | set(shadow.monthly)):
        p, s = paper.monthly.get(month), shadow.monthly.get(month)
        if p is None or s is None:
            who = "paper" if p is None else "sombra"
            out.append(f"{month}: sin decisión mensual en la cuenta {who}")
        elif p[0] != s[0] or any(
            abs(p[1].get(k, 0) - s[1].get(k, 0)) > 1e-9 for k in set(p[1]) | set(s[1])
        ):
            out.append(f"{month}: DIFIEREN (paper escalón {p[0]}, sombra escalón {s[0]})")
        else:
            out.append(f"{month}: misma decisión (escalón {p[0]})")
    return out


def build(
    engine: sa.Engine,
    system: System,
    ctx: Context,
    history: pd.DataFrame,
    period: Period,
    accounts: Sequence[str] = ("ibkr_paper", "sombra"),
    now: datetime | None = None,
    quarterly: bool = False,
) -> Report:
    now = now or datetime.now(UTC)
    mix = system.weights(0)
    monthly = mix_monthly(history, mix)
    bench = period_return(monthly, period)
    classes = {
        c: r
        for c in mix
        if c in history.columns
        if (r := period_return(history[c], period)) is not None
    }
    got = expected_interval(monthly, period.months, period.first)
    start, end = period.bounds()
    with engine.connect() as conn:
        evals = [account_eval(conn, a, system, ctx, period, now) for a in accounts]
        human = [e for e in entries(conn, None, start, end) if e.kind == "titular"]
    notes = []
    for a in evals:
        if a.invested is not None and a.invested < 0.01:
            notes.append(
                f"{a.account}: sin títulos al cierre del periodo (todo en caja); su TWR no dice "
                "nada del sistema todavía: con el umbral de 500 € es lo esperado"
            )
    if bench is None:
        notes.append("benchmark sin dato completo del periodo en las series mensuales: no se da")
    attribution: dict[str, float] = {}
    if quarterly and classes:
        attribution = {c: mix[c] * classes[c] for c in classes}
    expected = None if got is None else (got[0][0], got[0][1], got[0][2])
    windows = 0 if got is None else got[1]
    return Report(
        period, evals, bench, classes, expected, windows, fidelity(evals), human, attribution, notes
    )
