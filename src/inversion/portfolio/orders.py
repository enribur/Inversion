"""Hito 2.3: de los objetivos del Risk Engine a órdenes de la cartera real.

No hay lógica de órdenes nueva: se llama a las MISMAS funciones del motor que validó el sistema
(`backtest.orders.make_orders` y `risk_check`, con `simulation.validate.owner_config`), con lo que
de verdad hay en la cartera (el libro de movimientos) en lugar del estado simulado. Un test
reproduce el motor mes a mes y exige las mismas órdenes (tests/unit/test_orders_runtime.py).

Política validada (hito 1.4 rev. 2 y 1.5b v4), acciones enteras (decisión D3):
- una compra por decisión mensual, del instrumento más por debajo de su objetivo, con toda la
  liquidez invertible y solo si llega al umbral (500 €); si no, se acumula liquidez;
- ventas solo por banda (7,5 pp sobre el objetivo), por límite exterior o porque la regla de
  supervivencia baja el peso de la clase (venta forzosa hasta el objetivo);
- el IRPF pendiente se reserva y no se invierte.

Lo que se añade, sin cambiar ninguna orden (información para el verificador y el titular):
- coste estimado de cada orden con la tarifa real, ITF incluido;
- pérdidas que la regla de los dos meses diferiría (una venta con pérdida tras compras recientes,
  o una compra tras una venta con pérdida);
- si el coste estimado de una compra no cabe en la liquidez, se avisa: el motor la recortaría al
  ejecutar, y aquí lo hará la ejecución (hitos 2.4-2.5) con el precio límite.
"""

from __future__ import annotations

import copy
import hashlib
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from functools import partial

from inversion.backtest.config import CostConfig, TaxConfig
from inversion.backtest.costs import trade_costs
from inversion.backtest.engine import affordable_qty, decision_as_of, pit_prices_eur
from inversion.backtest.market import Market
from inversion.backtest.orders import Order, make_orders, risk_check
from inversion.backtest.tax import add_months
from inversion.pit.api import PitReader
from inversion.portfolio.ledger import Event, Kind, State
from inversion.risk.risk_engine import Decision
from inversion.risk.system import System
from inversion.simulation.validate import owner_config

FORCED_BY_RULE = "regla de supervivencia: baja el peso de la clase"


@dataclass(frozen=True)
class PlannedOrder:
    order_ref: str  # identificador idempotente (cuenta, día, instrumento, lado, títulos)
    asset_class: str
    instrument_id: int
    side: int  # +1 compra, −1 venta
    qty: float  # títulos enteros
    ref_price_eur: float  # último cierre conocido al decidir
    est_value_eur: float  # títulos × precio con medio spread
    est_costs_eur: float  # comisión + cambio de divisa + ITF (lo que se paga aparte)
    est_itf_eur: float
    reason: str


@dataclass(frozen=True)
class OrderPlan:
    day: date
    orders: tuple[PlannedOrder, ...]
    abstain: str | None
    vetoes: tuple[str, ...]  # órdenes que el veto del motor descartó (liquidez, peso máximo)
    notes: tuple[str, ...]  # costes fiscales y avisos; no cambian ninguna orden
    cash: float
    nav: float
    reserve: float
    config_sha: str


@dataclass(frozen=True)
class Inputs:
    """Lo que el motor habría visto al decidir (también para auditar la fidelidad)."""

    targets: dict[int, float]
    values: dict[int, float]
    qty: dict[int, float]
    prices: dict[int, float]
    cash: float
    nav: float
    reserve: float
    buffer: float
    force_sell: frozenset[int]


def tax_reserve(state: State, events: list[Event], day: date, tax_cfg: TaxConfig) -> float:
    """IRPF que no se invierte, como `reserve_now` del motor: el del año anterior si aún no se ha
    pagado (no hay un IMPUESTO con fecha de este año) y la estimación del año en curso.

    Los años anteriores se liquidan en orden sobre una copia, para consumir las pérdidas
    compensables igual que el motor; el libro real no cambia."""
    book = copy.deepcopy(state.tax)
    years = sorted({e.valid_from.year for e in events if e.valid_from.year < day.year})
    paid_this_year = any(e.kind == Kind.IMPUESTO and e.valid_from.year == day.year
                         for e in events)  # fmt: skip
    reserve = 0.0
    for y in years:
        res = book.settle(y)
        if y == day.year - 1 and not paid_this_year:
            reserve += max(res.payable, 0.0)
    reserve += max(book.settle(day.year, commit=False).payable, 0.0)
    return reserve


def engine_inputs(
    system: System,
    decision: Decision,
    previous_targets: Mapping[str, float] | None,
    state: State,
    events: list[Event],
    market: Market,
    reader: PitReader,
    ids: Mapping[str, int],
    costs: CostConfig,
    tax_cfg: TaxConfig,
) -> Inputs:
    day = decision.day
    targets = {ids[c]: w for c, w in decision.targets.items()}
    held = state.positions()
    # Valor de lo que se tiene con el último cierre válido conocido (como `nav_now` del motor).
    values: dict[int, float] = {}
    for iid, q in held.items():
        lv = market.last_valid(iid, day)
        if lv is None:
            raise KeyError(f"sin precio válido de {iid} hasta el {day}")
        values[iid] = q * market.to_eur(lv[1], market.info[iid].currency, day)
    nav = state.cash + sum(values.values())
    prices = pit_prices_eur(reader, market, decision_as_of(day), day, set(targets) | set(held))
    tf = costs.tarifas[_tariff(system)]
    fx = any(market.info[i].currency != "EUR" for i in set(targets) | set(held))
    buffer = tf.min_eur + tf.fee_eur + (costs.cambio_divisa.min_eur if fx else 0.0)
    # Venta forzosa de las clases cuyo peso baja con un cambio de escalón (como SurvivalWeights).
    force: frozenset[int] = frozenset()
    if decision.changed and previous_targets:
        force = frozenset(ids[c] for c, w in decision.targets.items()
                          if w < previous_targets.get(c, 0.0) - 1e-12)  # fmt: skip
    return Inputs(targets, values, dict(held), prices, state.cash, nav,
                  tax_reserve(state, events, day, tax_cfg), buffer, force)  # fmt: skip


def plan_orders(
    system: System,
    decision: Decision,
    previous_targets: Mapping[str, float] | None,
    state: State,
    events: list[Event],
    market: Market,
    reader: PitReader,
    ids: Mapping[str, int],
    costs: CostConfig,
    tax_cfg: TaxConfig,
    account: str,
) -> OrderPlan:
    """Órdenes de una decisión del Risk Engine. Solo hay órdenes en una decisión mensual sin
    abstención (el motor validado solo reequilibra el día de su decisión mensual)."""
    day, sha = decision.day, system.config_sha

    def empty(why: str, cash: float = state.cash, nav: float = 0.0) -> OrderPlan:
        return OrderPlan(day, (), why, (), (), cash, nav, 0.0, sha)

    if decision.abstain:
        return empty(f"Risk Engine: {decision.abstain}")
    if decision.month is None:
        return empty("sin decisión mensual hoy")
    if set(decision.targets) != set(system.classes):
        return empty("objetivos incompletos")
    try:
        inp = engine_inputs(system, decision, previous_targets, state, events, market, reader,
                            ids, costs, tax_cfg)  # fmt: skip
    except KeyError as err:
        return empty(f"datos: {err}")
    missing = [c for c, i in ids.items() if i in inp.targets and i not in inp.prices]
    if missing:
        return empty(f"sin precio conocido al decidir: {', '.join(missing)}", nav=inp.nav)
    cfg = owner_config(ids, system.classes, window=(day, day), fractional=False, limits=True,
                       tariff=_tariff(system), min_order=system.min_order_eur,
                       min_liquidity=_min_cash(system))  # fmt: skip
    orders = make_orders(cfg, day, inp.targets, inp.values, inp.qty, inp.prices, inp.cash,
                         inp.nav, inp.reserve, inp.buffer, frozenset(), inp.force_sell)  # fmt: skip
    approved, vetoed = risk_check(cfg, orders, inp.values, inp.prices, inp.cash, inp.nav)
    cls_of = {i: c for c, i in ids.items()}
    notes: list[str] = []
    planned: list[PlannedOrder] = []
    scratch = copy.deepcopy(state.tax)
    cash_after = inp.cash
    for o in sorted(approved, key=lambda o: o.side):  # ventas primero, como al ejecutar
        if o.side > 0:
            why = "aportación al infraponderado"
        else:
            why = FORCED_BY_RULE if o.iid in inp.force_sell else "banda o límite"
        p = _price(o, cls_of[o.iid], inp, market, costs, cfg.tariff, account, why)
        planned.append(p)
        if o.side < 0:
            proceeds = p.est_value_eur - p.est_costs_eur
            rec = scratch.sell(o.iid, day, o.qty, proceeds)
            cash_after += proceeds
            if rec.deferred < 0:
                lost = -rec.deferred
                notes.append(f"{p.asset_class}: venta con pérdida; {lost:.2f} € se difieren "
                             "por la regla de los dos meses (recompras recientes)")  # fmt: skip
            continue
        since = add_months(day, -tax_cfg.regla_recompra_meses)
        losses = sum(-pl.loss_per_share * pl.qty_left for pl in scratch.pending
                     if pl.iid == o.iid and pl.sold >= since and pl.qty_left > 0)  # fmt: skip
        if losses > 0:
            notes.append(f"{p.asset_class}: la compra difiere hasta {losses:.2f} € de pérdidas de "
                         "ventas de los dos meses anteriores")  # fmt: skip
        keep = cfg.min_liquidity * inp.nav + inp.reserve
        afford = affordable_qty(o.qty, cash_after - keep,
                                partial(_buy_total, o.iid, inp=inp, market=market, costs=costs,
                                        tariff=cfg.tariff, day=day), False)  # fmt: skip
        if afford < o.qty:
            notes.append(f"{p.asset_class}: con el coste estimado caben {afford:g} de {o.qty:g} "
                         "títulos; la ejecución la recortará con su precio límite")  # fmt: skip
        cash_after -= p.est_value_eur + p.est_costs_eur
    itf = sum(p.est_itf_eur for p in planned)
    if itf > 0:
        notes.append(f"ITF estimado: {itf:.2f} €")
    return OrderPlan(day, tuple(planned), None,
                     tuple(f"{cls_of.get(v.order.iid, v.order.iid)}: {v.reason}" for v in vetoed),
                     tuple(notes), inp.cash, inp.nav, inp.reserve, sha)  # fmt: skip


def _tariff(system: System) -> str:
    return system.tariff


def _min_cash(system: System) -> float:
    return system.min_cash  # liquidez mínima en efectivo: el monetario ya es la liquidez (dec. 10)


def _price(o: Order, asset_class: str, inp: Inputs, market: Market, costs: CostConfig,
           tariff: object, account: str, reason: str) -> PlannedOrder:  # fmt: skip
    info = market.info[o.iid]
    ref_local = inp.prices[o.iid] * market.fx_rate(info.currency, o.decided)
    c = trade_costs(costs, market, tariff, o.iid, o.decided, o.side, o.qty, ref_local)  # type: ignore[arg-type]
    value = market.to_eur(o.qty * c.fill_price, info.currency, o.decided)
    key = f"{account}|{o.decided}|{o.iid}|{o.side}|{o.qty:g}"
    ref = hashlib.sha256(key.encode()).hexdigest()[:16]
    return PlannedOrder(ref, asset_class, o.iid, o.side, o.qty, inp.prices[o.iid], value,
                        c.explicit, c.itf, reason)  # fmt: skip


def _buy_total(iid: int, q: float, *, inp: Inputs, market: Market, costs: CostConfig,
               tariff: object, day: date) -> float:  # fmt: skip
    info = market.info[iid]
    ref_local = inp.prices[iid] * market.fx_rate(info.currency, day)
    c = trade_costs(costs, market, tariff, iid, day, +1, q, ref_local)  # type: ignore[arg-type]
    return market.to_eur(q * c.fill_price, info.currency, day) + c.explicit
