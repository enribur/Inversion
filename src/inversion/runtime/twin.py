"""Gemelo del runtime: el código REAL del runtime, día a día, contra un mercado (histórico o
sintético), con un bróker simulado que ejecuta como el motor validado.

Para qué:
1. **Fidelidad de extremo a extremo.** Sin fallos y con la regla en reposo, el gemelo tiene que
   hacer exactamente las mismas operaciones que el motor validado. Si las hace, todo el camino
   libro → caída real → Risk Engine → plan → ejecución → libro es el sistema validado.
2. **Simulacros.** Se inyectan fallos (datos atrasados, precios que no llegan, reinicios) y se
   comprueba que el sistema se abstiene sin perder decisiones ni ventas forzosas.

Cada día se reconstruye todo desde la base de datos (`runtime.daily`): el gemelo reinicia el
runtime cada día.

El bróker simulado reproduce la ejecución del motor (`backtest.engine.run_backtest`, paso 5):
órdenes del plan del día anterior al cierre de la sesión siguiente, ventas antes que compras,
costes con la tarifa real, y cada compra recortada a lo que cabe en la liquidez menos el IRPF
reservado. El titular aporta en la primera sesión de cada mes y paga el IRPF del año anterior a
partir del día 30 del mes de pago, como en el motor.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from datetime import UTC, date, datetime, time, timedelta
from functools import partial
from typing import Any

import sqlalchemy as sa

from inversion.backtest.config import Tariff
from inversion.backtest.costs import trade_costs
from inversion.backtest.engine import (
    affordable_qty,
    decision_as_of,
    first_session_of_month,
    liquidity_shortfall,
)
from inversion.backtest.market import normalize_currency
from inversion.portfolio.ledger import Event, Kind, append, load, order_ref_of, replay
from inversion.portfolio.orders import owner_floor, plan_state, tax_parts, tax_reserve
from inversion.risk.system import System
from inversion.runtime.daily import Context, DayOutcome, last_close_eur, run_day

# Hora de las ejecuciones simuladas (solo ordena el día en el libro): las ventas un segundo antes
# que las compras, como el motor; en la cuenta real manda la hora de ejecución del bróker.
SELL_TIME, BUY_TIME = time(17, 35, 0), time(17, 35, 1)


def _at(day: date, t: time) -> datetime:
    return datetime.combine(day, t, UTC)


def _reference(bar: Any, execution: str) -> float:
    """Precio al que se ejecuta una orden en la sesión: el cierre, o la apertura con
    `execution="apertura"` (sin apertura, el cierre, como el motor)."""
    if execution == "apertura" and bar.open is not None:
        return float(bar.open)
    if execution not in ("cierre", "apertura"):
        raise ValueError(f"ejecución desconocida: {execution}")
    return float(bar.close)


def execute(conn: sa.Connection, account: str, system: System, ctx: Context, day: date,
            prev: date | None,
            submitted: list[dict[str, Any]] | None = None) -> list[Event]:  # fmt: skip
    """Ejecuta al cierre de `day` (o a la apertura, según `ctx.execution`) el plan con éxito
    decidido en la sesión anterior `prev`; o, con
    `submitted`, las órdenes que salieron hoy por el circuito de envío (títulos enviados y precio
    límite: una compra no se ejecuta si el cierre supera su límite, ni una venta si queda debajo;
    la orden es del día y caduca)."""
    if system.min_cash > 0:
        raise ValueError("el gemelo supone liquidez mínima en efectivo 0 (decisión 10 del 1.4)")
    ps = plan_state(conn, account)
    if submitted is None and (ps.last is None or prev is None or ps.last["day"] != prev):
        return []
    m, tariff = ctx.market, Tariff(system.tariff)
    events = load(conn, account, decision_as_of(day))
    state = replay(events, ctx.tax_cfg, until=day)
    floor = owner_floor(system, ctx.ids)
    nav_ref = state.cash
    if floor.liquidity_floor > 0 and prev is not None:  # patrimonio al cierre anterior (motor)
        before = replay([e for e in events if e.valid_from <= prev], ctx.tax_cfg, until=prev)
        nav_ref = before.cash + sum(q * (last_close_eur(m, i, prev) or 0.0)
                                    for i, q in before.positions().items())  # fmt: skip
    fills: list[Event] = []
    base = submitted if submitted is not None else (ps.last or {}).get("orders", [])
    orders = sorted(base, key=lambda o: o["side"])  # ventas primero
    for o in orders:
        iid, side = int(o["instrument_id"]), int(o["side"])
        bar = m.valid_bar(iid, day)
        if bar is None:
            continue  # sin precio: la orden no se ejecuta (el motor la retiene hasta 5 sesiones)
        ccy = m.info[iid].currency
        ref = _reference(bar, ctx.execution)
        if "limit_eur" in o:
            px = m.to_eur(ref, ccy, day)
            if (side > 0 and px > float(o["limit_eur"])) or (
                side < 0 and px < float(o["limit_eur"])
            ):
                continue  # límite no alcanzado: no se ejecuta
        if side < 0:
            q = min(float(o["qty"]), state.tax.qty(iid))
            if q <= 0:
                continue
            c = trade_costs(ctx.costs, m, tariff, iid, day, -1, q, ref)
            value = m.to_eur(q * c.fill_price, ccy, day)
            ev = Event(account, o["order_ref"], Kind.VENTA, day, decision_as_of(day),
                       value - c.explicit, iid, q, fee_eur=c.explicit,
                       executed_at=_at(day, SELL_TIME))  # fmt: skip
        else:
            # Lo que no se invierte: el IRPF reservado, con el estado tras las ventas del día, y la
            # caja que falte para la liquidez mínima (O4), con la fórmula del motor.
            keep = tax_reserve(state, [*events, *fills], day, ctx.tax_cfg)
            if floor.liquidity_floor > 0 and iid not in floor.liquidity_ids:
                held = {i: state.tax.qty(i) for i in floor.liquidity_ids}
                keep += liquidity_shortfall(m, floor.liquidity_floor, held, nav_ref, day)

            def cost(q: float, iid: int = iid, ccy: str = ccy, ref: float = ref) -> float:
                c = trade_costs(ctx.costs, m, tariff, iid, day, +1, q, ref)
                return m.to_eur(q * c.fill_price, ccy, day) + c.explicit

            q = affordable_qty(float(o["qty"]), state.cash - keep, partial(cost), False)
            if q <= 0:
                continue  # compra cancelada por liquidez (como el motor)
            c = trade_costs(ctx.costs, m, tariff, iid, day, +1, q, ref)
            value = m.to_eur(q * c.fill_price, ccy, day)
            ev = Event(account, o["order_ref"], Kind.COMPRA, day, decision_as_of(day),
                       -(value + c.explicit), iid, q, fee_eur=c.explicit,
                       executed_at=_at(day, BUY_TIME))  # fmt: skip
        fills.append(ev)
        state = replay([*events, *fills], ctx.tax_cfg, until=day)
    append(conn, fills, ctx.tax_cfg)
    return fills


def corporate_events(conn: sa.Connection, account: str, ctx: Context, day: date,
                     prev: date | None) -> list[Event]:  # fmt: skip
    """Splits y distribuciones de lo que se tiene entre la sesión anterior y hoy, como el motor
    (paso 2): la distribución neta de la retención en origen entra en caja y tributa."""
    m = ctx.market
    events = load(conn, account, decision_as_of(day))
    held = replay(events, ctx.tax_cfg, until=day).positions()
    new: list[Event] = []
    for iid in sorted(held):
        ratio, amount, ccy, ex_day = m.events_between(iid, prev, day)
        if ratio != 1.0:
            new.append(Event(account, f"split-{iid}-{day}", Kind.SPLIT, day, decision_as_of(day),
                             0.0, iid, ratio, executed_at=_at(day, time(6, 0))))  # fmt: skip
        if amount:
            qty = held[iid] * ratio
            gross = m.to_eur(amount * qty, normalize_currency(ccy, 1.0)[0], day)
            if ccy == "GBX":
                gross /= 100
            info = m.info[iid]
            withheld = gross * ctx.tax_cfg.withholding(info.isin_on(day), info.kind)
            new.append(Event(account, f"dist-{iid}-{ex_day}", Kind.DIVIDENDO, day,
                             decision_as_of(day), gross - withheld, iid, withheld_eur=withheld,
                             domestic=(info.isin_on(day) or "")[:2] == "ES",
                             executed_at=_at(day, time(6, 30))))  # fmt: skip
    if new:
        append(conn, new, ctx.tax_cfg)
    return new


def owner_flows(conn: sa.Connection, account: str, ctx: Context, day: date, prev: date | None,
                first_year: int, initial: float, monthly: float) -> list[Event]:  # fmt: skip
    """Lo que hace el titular: aportar (primera sesión del mes) y pagar el IRPF del año anterior
    desde el día 30 del mes de pago (de la cuenta, como en el motor validado)."""
    new: list[Event] = []
    if first_session_of_month(day, prev):
        amount = initial if prev is None else monthly
        if amount > 0:
            new.append(Event(account, f"aportacion-{day}", Kind.APORTACION, day,
                             decision_as_of(day), amount,
                             executed_at=_at(day, time(7, 0))))  # fmt: skip
    if (day.month, day.day) >= (ctx.tax_cfg.mes_pago, 30) and day.year - 1 >= first_year:
        events = load(conn, account, decision_as_of(day))
        prior, paid, _ = tax_parts(replay(events, ctx.tax_cfg, until=day), events, day,
                                   ctx.tax_cfg)  # fmt: skip
        done = any(e.ref == f"irpf-{day.year - 1}" for e in events)
        if not done and not paid and prior > 0.005:
            new.append(Event(account, f"irpf-{day.year - 1}", Kind.IMPUESTO, day,
                             decision_as_of(day), -prior,
                             executed_at=_at(day, time(8, 0))))  # fmt: skip
    if new:
        append(conn, new, ctx.tax_cfg)
    return new


def _through_broker(conn: sa.Connection, account: str, system: System, ctx: Context, day: date,
                    prev: date, guard: Any) -> tuple[list[dict[str, Any]], Any]:  # fmt: skip
    """Envío de hoy por el circuito real (guardarraíles, verificador) a un bróker simulado que tiene
    lo mismo que el libro: el extracto de ayer y, encima, lo llegado hoy."""
    from inversion.guard import killswitch as K
    from inversion.runtime.submit import submit_plan

    broker = paper_broker_from_ledger(conn, account, system, ctx, day, prev)
    at = decision_as_of(prev) + timedelta(hours=10)
    K.heartbeat(conn, account, at)
    out = submit_plan(conn, account, system, broker, ctx.market, ctx.ids, day, prev, at, guard,
                      ctx.tax_cfg, separate_process=False,
                      durable=lambda: None)  # simulación: una transacción por día  # fmt: skip
    return live_orders(conn, account, system, ctx, day), out


def live_orders(conn: sa.Connection, account: str, system: System, ctx: Context,
                day: date) -> list[dict[str, Any]]:  # fmt: skip
    """Órdenes vivas en `day`: enviadas (último estado), sin ejecutar y dentro de su plazo. Las
    ejecuta el bróker simulado al cierre de `day`."""
    from inversion.db.schema import order_submission

    iid = {s: ctx.ids[c] for c, s in system.instruments.items()}
    # Solo lo enviado hasta `day` (un envío posterior no se ejecuta con un cierre anterior: al
    # repetir la mañana, la orden de hoy se ejecutaba con el cierre de ayer; 2.6).
    rows = conn.execute(sa.select(order_submission.c.order_ref, order_submission.c.status,
                                  order_submission.c.order).where(
        order_submission.c.account == account, order_submission.c.day <= day).order_by(
        order_submission.c.id)).all()  # fmt: skip
    last: dict[str, tuple[str, Any]] = {}
    for ref, st, o in rows:
        last[ref] = (st, o if o is not None else last.get(ref, (None, None))[1])
    filled = {order_ref_of(e.ref) for e in load(conn, account, decision_as_of(day))}
    return [{"order_ref": o["ref"], "instrument_id": iid[o["symbol"]], "side": o["side"],
             "qty": o["qty"], "limit_eur": o["limit_eur"]}
            for ref, (st, o) in last.items()
            if st == "enviada" and o is not None and ref not in filled
            and str(day) <= str(o.get("good_till", day))]  # fmt: skip


def paper_broker_from_ledger(conn: sa.Connection, account: str, system: System, ctx: Context,
                             day: date, prev: date) -> Any:  # fmt: skip
    """Bróker simulado con lo mismo que el libro: el extracto de `prev` y lo llegado hoy."""
    from inversion.runtime.submit import PaperBroker

    sym = {ctx.ids[c]: s for c, s in system.instruments.items()}
    then = replay(load(conn, account, decision_as_of(prev)), ctx.tax_cfg)
    now_ = replay([e for e in load(conn, account, decision_as_of(day)) if e.valid_from <= day],
                  ctx.tax_cfg, until=day)  # fmt: skip
    broker = PaperBroker({sym[i]: q for i, q in then.positions().items()}, then.cash)
    broker.deposit(now_.cash - then.cash)
    return broker


def run_twin(engine: sa.Engine, account: str, system: System, ctx: Context, days: Sequence[date],
             initial: float, monthly: float,
             on_day: Callable[[DayOutcome], None] | None = None,
             via_broker: Any = None,
             on_submit: Callable[[date, Any], None] | None = None) -> list[DayOutcome]:  # fmt: skip
    """Recorre `days` con el runtime real. Cada día, en su propia transacción: aportación e IRPF del
    titular, ejecución del plan de ayer, y el día del runtime (que lo reconstruye todo). Con
    `via_broker` (una GuardConfig), las órdenes salen por el circuito de envío real y se ejecutan
    los títulos enviados con su precio límite."""
    out: list[DayOutcome] = []
    prev: date | None = None
    for day in days:
        with engine.begin() as conn:
            corporate_events(conn, account, ctx, day, prev)
            owner_flows(conn, account, ctx, day, prev, days[0].year, initial, monthly)
            if via_broker is not None and prev is not None:
                sent, sub = _through_broker(conn, account, system, ctx, day, prev, via_broker)
                if on_submit is not None and sub.blocked != "sin plan que ejecutar hoy":
                    on_submit(day, sub)
                execute(conn, account, system, ctx, day, prev, submitted=sent)
            else:
                execute(conn, account, system, ctx, day, prev)
            res = run_day(conn, account, system, ctx, day)
        out.append(res)
        if on_day is not None:
            on_day(res)
        prev = day
    return out
