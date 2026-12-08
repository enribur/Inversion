"""Motor event-driven diario (docs/plan_hito_0_6.md §1).

Orden de cada sesión `d`:
1. Intereses de la liquidez desde la sesión anterior.
2. Eventos con ex en (sesión anterior, d]: splits y distribuciones de lo que se tiene.
3. Aportación (primera sesión de cada mes, salvo la del inicio).
4. Impuesto del año anterior (primera sesión desde el 30 de junio).
5. Ejecución de las órdenes pendientes (decididas antes de `d`): primero ventas, después compras.
6. Bajas por falta de precios (deslistado).
7. Valoración al cierre.
8. Decisión: la estrategia recibe una `PitView` con as_of = d a las 23:00 UTC; las órdenes, tras el
   veto del
   Risk Engine, se ejecutan en la sesión siguiente con precio de esa sesión.

La estrategia nunca ve el `Market` (precios para ejecutar y valorar) ni el futuro: solo su vista
PIT.
"""

from __future__ import annotations

import copy
import math
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from functools import partial
from typing import TYPE_CHECKING, Any, Protocol

from inversion.backtest.config import (
    BacktestConfig,
    CostConfig,
    DelistingConfig,
    Execution,
    IncomePolicy,
    TaxConfig,
)
from inversion.backtest.costs import TradeCosts, trade_costs
from inversion.backtest.market import Market, normalize_currency
from inversion.backtest.orders import Order, Veto, make_orders, risk_check
from inversion.backtest.tax import TaxBook, YearTax
from inversion.pit.api import PitReader, PitView, make_view

if TYPE_CHECKING:
    from inversion.validation.tracking import Tracker

DECISION_TIME = time(23, 0)
FORCED = "venta forzosa (liquidez negativa)"


def liquidity_shortfall(market: Market, floor: float, held: dict[int, float], nav_ref: float,
                        day: date) -> float:  # fmt: skip
    """Caja que una compra de lo que no es liquidez no puede usar para que caja (sin el IRPF
    reservado) + monetario queden ≥ `floor` del patrimonio de referencia (auditoría
    2026-12-08, O4). El monetario se valora a su último cierre ≤ `day`. Lo usan el motor y el
    gemelo del runtime: la misma fórmula."""
    liq = 0.0
    for iid, q in held.items():
        lv = market.last_valid(iid, day) if q > 0 else None
        if lv is not None:
            liq += q * market.to_eur(lv[1], market.info[iid].currency, day)
    return max(0.0, floor * nav_ref - liq)


def decision_as_of(day: date) -> datetime:
    return datetime.combine(day, DECISION_TIME, UTC)


class Strategy(Protocol):
    name: str
    tables: frozenset[str]

    def is_rebalance_day(self, day: date, prev: date | None) -> bool: ...

    def target_weights(self, view: PitView, day: date) -> dict[int, float]: ...


def first_session_of_month(day: date, prev: date | None) -> bool:
    return prev is None or (day.year, day.month) != (prev.year, prev.month)


@dataclass
class FixedWeights:
    """Pesos fijos (60/40 y similares); rebalanceo en la primera sesión de cada mes."""

    weights: dict[int, float]
    name: str = "pesos_fijos"
    tables: frozenset[str] = frozenset({"price_daily"})

    def is_rebalance_day(self, day: date, prev: date | None) -> bool:
        return first_session_of_month(day, prev)

    def target_weights(self, view: PitView, day: date) -> dict[int, float]:
        del view, day
        return dict(self.weights)


@dataclass
class Trade:
    day: date
    iid: int
    side: int
    qty: float
    price_local: float  # precio de ejecución (con medio spread y slippage)
    value_eur: float
    costs: TradeCosts
    reason: str
    realized_gain: float | None = None


@dataclass
class DayRecord:
    day: date
    nav: float
    cash: float
    units: float
    unit_value: float
    contributed: float
    taxes_paid: float
    costs_paid: float
    withdrawn: float = 0.0  # dividendos e intereses retirados (acumulado)
    set_aside: float = 0.0  # liquidez apartada que no se invierte


@dataclass
class BacktestResult:
    config: BacktestConfig
    strategy: str
    records: list[DayRecord]
    trades: list[Trade]
    vetoes: list[Veto]
    warnings: list[str]
    tax_years: list[YearTax]
    flows: list[tuple[date, float]]  # aportaciones (negativas) y retiradas (positivas)
    latent_tax: (
        float  # impuesto si se vendiera todo al final (incluye el del año anterior sin pagar)
    )
    tax_rules_assumed: bool
    costs_breakdown: dict[str, float] = field(default_factory=dict)

    @property
    def final_nav(self) -> float:
        return self.records[-1].nav if self.records else 0.0

    @property
    def after_tax_value(self) -> float:
        return self.final_nav - self.latent_tax


@dataclass
class _State:
    cash: float = 0.0
    units: float = 0.0
    contributed: float = 0.0
    taxes_paid: float = 0.0
    withdrawn: float = 0.0
    withdrawn_today: float = 0.0
    contributed_today: float = 0.0
    set_aside: float = 0.0
    costs: dict[str, float] = field(
        default_factory=lambda: {
            "comision": 0.0,
            "spread_slippage": 0.0,
            "impacto": 0.0,
            "divisa": 0.0,
            "itf": 0.0,
        }
    )
    unpaid_tax: dict[int, float] = field(default_factory=dict)


def pit_prices_eur(
    reader: PitReader, market: Market, as_of: datetime, day: date, ids: Iterable[int]
) -> dict[int, float]:
    """Último cierre CONOCIDO en `as_of` (vista PIT), en EUR: lo que el inversor sabe al decidir."""
    ids = list(ids)
    if not ids:
        return {}
    df = reader.read(
        "price_daily",
        as_of,
        filters={"instrument_id": ids},
        valid_from_min=day - timedelta(days=15),
        valid_from_max=day,
    )
    out: dict[int, float] = {}
    if df.is_empty():
        return out
    for row in df.sort("valid_from").iter_rows(named=True):
        iid = int(row["instrument_id"])
        if row["valid_from"] in market.blocked.get(iid, set()) or row["close"] is None:
            continue
        ccy, close = normalize_currency(str(row["currency"]), float(row["close"]))
        out[iid] = market.to_eur(close, ccy, day)
    return out


FRACTION_STEP = 1e-6


def affordable_qty(
    qty: float, cash: float, cost_of: Callable[[float], float], fractional: bool
) -> float:
    """Mayor cantidad ≤ `qty` cuyo coste total cabe en `cash`; 0 si ninguna.

    Cada intento baja la cantidad estrictamente (en fracciones, al menos un paso de 1e-6), para
    que el bucle termine siempre aunque el redondeo devuelva la misma cantidad.
    """
    q = qty
    while q > 0:
        need = cost_of(q)
        if need <= cash + 1e-9:
            return q
        if not fractional:
            q -= 1
            continue
        scaled = math.floor(q * max(cash, 0.0) / need * 0.999 / FRACTION_STEP) * FRACTION_STEP
        q = min(scaled, q - FRACTION_STEP)
        if q < FRACTION_STEP:
            return 0.0
    return 0.0


def run_backtest(
    cfg: BacktestConfig,
    strategy: Strategy,
    market: Market,
    reader: PitReader,
    costs: CostConfig,
    tax: TaxConfig,
    delisting: DelistingConfig,
    *,
    tracker: Tracker,
    configuracion: str | None = None,
    variante: str | None = None,
    params: Mapping[str, Any] | None = None,
) -> BacktestResult:
    """Backtest diario. `tracker` es obligatorio (hito 0.9): cada ejecución se registra como
    ensayo (`MlflowTracker`) o declara por qué no (`SinRegistro`, solo tests). `configuracion`
    identifica el ensayo (por defecto, la estrategia); `variante` es una sensibilidad que no suma
    intentos.
    """
    st = _State()
    book = TaxBook(tax, other_income=cfg.other_savings_income)
    pending: list[Order] = []
    trades: list[Trade] = []
    vetoes: list[Veto] = []
    warnings: list[str] = []
    records: list[DayRecord] = []
    flows: list[tuple[date, float]] = []
    last_close: dict[int, float] = {}  # EUR, para valorar
    sessions = market.sessions(cfg.start, cfg.end)
    if not sessions:
        raise ValueError("sin sesiones en el periodo")
    prev: date | None = None
    unit_value = 1.0
    settled_years: set[int] = set()
    assumed_rules = False

    def held() -> list[int]:
        return [i for i, lots in book.lots.items() if lots and book.qty(i) > 1e-12]

    no_volume_warned: set[int] = set()

    def record_costs(c: TradeCosts) -> None:
        st.costs["comision"] += c.commission
        st.costs["spread_slippage"] += c.spread_slippage
        st.costs["impacto"] += c.impact
        st.costs["divisa"] += c.fx
        st.costs["itf"] += c.itf

    def costs_for(iid: int, day: date, side: int, qty: float, ref: float) -> TradeCosts:
        if not cfg.costs:
            return TradeCosts(0.0, 0.0, 0.0, 0.0, ref)
        c = trade_costs(costs, market, cfg.tariff, iid, day, side, qty, ref, cfg.cost_multiplier)
        if c.sin_negociado and iid not in no_volume_warned:
            no_volume_warned.add(iid)
            warnings.append(
                f"{day}: {iid} sin negociado conocido: spread del tramo más caro y sin impacto"
            )
        return c

    def receive(policy: IncomePolicy, amount: float) -> None:
        """Dividendo o interés neto de retención, según la política elegida."""
        if policy is IncomePolicy.RETIRAR:
            st.withdrawn_today += amount
            return
        st.cash += amount
        if policy is IncomePolicy.LIQUIDEZ:
            st.set_aside += amount

    def reserve_now(day: date) -> float:
        """Liquidez que no se invierte: la apartada por el titular y el IRPF pendiente."""
        reserve = st.set_aside
        if cfg.taxes:
            prior = day.year - 1
            scratch = book
            if prior >= cfg.start.year and prior not in settled_years:
                scratch = copy.deepcopy(book)  # Y−1 consume el arrastre antes de estimar Y
                reserve += max(scratch.settle(prior).payable, 0.0)
            reserve += max(scratch.settle(day.year, commit=False).payable, 0.0)
        return reserve

    def buy_cost(iid: int, day: date, ref: float, ccy: str, q: float) -> float:
        c = costs_for(iid, day, +1, q, ref)
        return market.to_eur(q * c.fill_price, ccy, day) + c.explicit

    def nav_now(day: date) -> float:
        total = st.cash
        for iid in held():
            lv = market.last_valid(iid, day)
            if lv is not None:
                last_close[iid] = market.to_eur(lv[1], market.info[iid].currency, day)
            total += book.qty(iid) * last_close.get(iid, 0.0)
        return total

    def sell(
        iid: int, day: date, qty: float, price_local: float, reason: str, c: TradeCosts
    ) -> None:
        ccy = market.info[iid].currency
        value_eur = market.to_eur(qty * c.fill_price, ccy, day)
        proceeds = value_eur - c.explicit
        rec = book.sell(iid, day, qty, proceeds)
        st.cash += proceeds
        record_costs(c)
        trades.append(Trade(day, iid, -1, qty, c.fill_price, value_eur, c, reason, rec.gain))
        del price_local

    for day in sessions:
        # 1. Intereses (antes de cobrar los dividendos del día)
        if prev is not None and records:
            ci = costs.interes_liquidez
            rate = max(market.cash_rate(prev) - ci.diferencial, 0.0)
            nav_prev = records[-1].nav
            paid_share = min(1.0, nav_prev / ci.patrimonio_completo_eur) if nav_prev > 0 else 0.0
            interest = (
                rate * max(0.0, st.cash - ci.umbral_eur) * paid_share * (day - prev).days / 365
            )
            if interest > 0:
                receive(cfg.interest, interest)
                if cfg.taxes:
                    book.add_income(day, interest, 0.0, True)
        # 2. Eventos de lo que se tiene
        for iid in sorted(set(held()) | {o.iid for o in pending}):
            ratio, amount, ccy, ex_day = market.events_between(iid, prev, day)
            if ratio != 1.0:
                book.apply_split(iid, ratio)
                for o in pending:  # órdenes decididas en títulos antiguos (auditoría 2026-12-02)
                    if o.iid == iid:
                        o.qty = o.qty * ratio
                        if not cfg.fractional:
                            o.qty = float(math.floor(o.qty + 1e-9))
            if amount and book.qty(iid) > 0:
                gross = market.to_eur(amount * book.qty(iid), normalize_currency(ccy, 1.0)[0], day)
                if ccy == "GBX":
                    gross /= 100
                info = market.info[iid]
                rate = tax.withholding(info.isin_on(day), info.kind) if cfg.taxes else 0.0
                withheld = gross * rate
                receive(cfg.distributions, gross - withheld)
                if cfg.taxes:
                    domestic = (info.isin_on(day) or "")[:2] == "ES"
                    book.add_income(
                        ex_day, gross, withheld, domestic, tax.treaty_limit
                    )  # año de la ex
        # 3. Aportaciones (las participaciones se emiten al valorar, con el valor previo a aportar)
        contribution = 0.0
        if prev is None:
            contribution = cfg.initial_capital
        elif first_session_of_month(day, prev):
            contribution = cfg.monthly_contribution
        if contribution > 0:
            st.cash += contribution
            st.contributed += contribution
            st.contributed_today += contribution
            flows.append((day, -contribution))
        # 4. Impuesto del año anterior
        if (
            cfg.taxes
            and (day.month, day.day) >= (tax.mes_pago, 30)
            and day.year - 1 >= cfg.start.year
        ):
            y = day.year - 1
            if y not in settled_years:
                settled_years.add(y)
                res = book.settle(y)
                assumed_rules |= res.assumed_rules
                if res.payable:
                    st.cash -= res.payable
                    st.taxes_paid += res.payable
                    st.set_aside = min(st.set_aside, max(st.cash, 0.0))  # el impuesto sale de ahí
        # Liquidez negativa (impuesto, costes): ventas forzosas hasta cubrirla, cada sesión.
        if st.cash < -1e-9 and not any(o.reason == FORCED for o in pending):
            deficit = -st.cash * 1.02 + 10
            for iid in sorted(held(), key=lambda i: -book.qty(i) * last_close.get(i, 0.0)):
                price = last_close.get(iid, 0.0)
                if deficit <= 0 or price <= 0:
                    continue
                q = min(book.qty(iid), deficit / price)
                q = q if cfg.fractional else float(math.ceil(q - 1e-9))
                q = min(q, book.qty(iid))
                pending.append(Order(iid, -1, q, day, FORCED))
                deficit -= q * price
                warnings.append(
                    f"{day}: venta forzosa de {q:g} títulos de {iid} (liquidez negativa)"
                )
            if deficit > 0:
                warnings.append(f"{day}: las ventas forzosas no cubren la liquidez negativa")
        # 5. Ejecución
        still: list[Order] = []
        keep_today: float | None = None  # liquidez que las compras no pueden usar (tras las ventas)
        for o in sorted(pending, key=lambda o: o.side):  # ventas (−1) primero
            if o.decided >= day:
                still.append(o)
                continue
            bar = market.valid_bar(o.iid, day)
            if bar is None:
                o.sessions_waited += 1
                if o.sessions_waited >= cfg.order_expiry_sessions:
                    warnings.append(f"{day}: orden caducada sin precio válido: {o}")
                else:
                    still.append(o)
                continue
            ref = bar.close
            if cfg.execution is Execution.APERTURA_SIGUIENTE:
                if bar.open is None:
                    warnings.append(f"{day}: sin apertura para {o.iid}, se usa el cierre")
                else:
                    ref = bar.open
            ccy = market.info[o.iid].currency
            if o.side < 0:
                q = min(o.qty, book.qty(o.iid))
                if q > 0:
                    sell(o.iid, day, q, ref, o.reason, costs_for(o.iid, day, -1, q, ref))
                continue
            if keep_today is None:
                nav_ref = records[-1].nav if records else st.cash
                keep_today = cfg.min_liquidity * nav_ref + reserve_now(day)
            keep = keep_today
            if cfg.liquidity_floor > 0 and o.iid not in cfg.liquidity_ids:
                held_liq = {i: book.qty(i) for i in cfg.liquidity_ids}
                keep += liquidity_shortfall(market, cfg.liquidity_floor, held_liq, nav_ref, day)
            q = affordable_qty(
                o.qty, st.cash - keep, partial(buy_cost, o.iid, day, ref, ccy), cfg.fractional
            )
            if q <= 0:
                warnings.append(f"{day}: compra cancelada por liquidez insuficiente: {o}")
                continue
            c = costs_for(o.iid, day, +1, q, ref)
            value_eur = market.to_eur(q * c.fill_price, ccy, day)
            book.buy(o.iid, day, q, value_eur + c.explicit)
            st.cash -= value_eur + c.explicit
            record_costs(c)
            trades.append(Trade(day, o.iid, +1, q, c.fill_price, value_eur, c, o.reason))
        pending = still
        # 6. Bajas por falta de precios
        for iid in held():
            last_row = market.last_row(iid, day)
            if last_row is not None and (day - last_row).days > delisting.dias_sin_precio:
                lv = market.last_valid(iid, day)
                info = market.info[iid]
                frac = delisting.final_fraction(iid, info.kind)
                price = (lv[1] if lv else 0.0) * frac
                qty = book.qty(iid)
                zero = TradeCosts(0.0, 0.0, 0.0, 0.0, price)
                sell(iid, day, qty, price, "baja sin precios (deslistado)", zero)
                warnings.append(
                    f"{day}: baja de {iid} sin precios desde {last_row}: {qty:g} títulos al "
                    f"{frac:.0%} del último cierre válido"
                )
        # 7. Valoración. Aportaciones y retiradas del día emiten o reembolsan participaciones al
        # valor de la cartera SIN esos flujos: el dinero nuevo no participa del movimiento del día.
        nav = nav_now(day)
        c_in, w_out = st.contributed_today, st.withdrawn_today
        if c_in or w_out:
            if st.units > 0:
                value_pre = (nav - c_in + w_out) / st.units
                if value_pre <= 1e-12:
                    warnings.append(f"{day}: cartera sin valor; las participaciones se reinician")
                    st.units, value_pre = 0.0, 1.0
            else:
                value_pre = unit_value
            st.units += (c_in - w_out) / value_pre
            if w_out:
                flows.append((day, w_out))
                st.withdrawn += w_out
            st.contributed_today = st.withdrawn_today = 0.0
        if st.units > 0:
            unit_value = nav / st.units
        records.append(
            DayRecord(
                day,
                nav,
                st.cash,
                st.units,
                unit_value,
                st.contributed,
                st.taxes_paid,
                sum(st.costs.values()),
                st.withdrawn,
                st.set_aside,
            )
        )
        # 8. Decisión
        if strategy.is_rebalance_day(day, prev):
            as_of = decision_as_of(day)
            view = make_view(reader, as_of, strategy.tables)
            targets = strategy.target_weights(view, day)
            unknown = [i for i in targets if i not in market.info]
            if unknown:
                raise KeyError(f"la estrategia pide instrumentos sin datos de mercado: {unknown}")
            ids = set(targets) | set(held())
            prices = pit_prices_eur(reader, market, as_of, day, ids)
            values = {i: book.qty(i) * last_close.get(i, 0.0) for i in held()}
            reserve = reserve_now(day)
            buffer = 0.0
            if cfg.costs:
                tf = costs.tarifas[cfg.tariff.value]
                fixed = tf.min_eur + tf.fee_eur
                # El cambio de divisa solo se reserva si algún instrumento no cotiza en EUR.
                fx = any(market.info[i].currency != "EUR" for i in ids if i in market.info)
                buffer = (
                    fixed + (costs.cambio_divisa.min_eur if fx else 0.0)
                ) * cfg.cost_multiplier
            # Restricciones del Risk Engine (hito 1.5b), si la estrategia las tiene.
            constraints = getattr(strategy, "order_constraints", None)
            no_buy, force_sell = constraints(day) if constraints else (frozenset(), frozenset())
            orders = make_orders(
                cfg, day, targets, values, {i: book.qty(i) for i in held()}, prices,
                st.cash, nav, reserve, buffer, no_buy, force_sell,
            )  # fmt: skip
            approved, vetoed = risk_check(cfg, orders, values, prices, st.cash, nav)
            vetoes.extend(vetoed)
            pending = [o for o in pending if o.reason == FORCED]  # la nueva decisión sustituye
            pending.extend(approved)
        prev = day

    end = records[-1].day
    values_end = {i: book.qty(i) * last_close.get(i, 0.0) for i in held()}
    latent = 0.0
    if cfg.taxes:
        if end.year - 1 >= cfg.start.year and end.year - 1 not in settled_years:
            res = book.settle(end.year - 1)
            latent += res.payable
            assumed_rules |= res.assumed_rules
        latent += book.liquidation_tax(end, values_end)
    result = BacktestResult(
        config=cfg,
        strategy=strategy.name,
        records=records,
        trades=trades,
        vetoes=vetoes,
        warnings=warnings,
        tax_years=list(book.settled),
        flows=flows,
        latent_tax=latent,
        tax_rules_assumed=assumed_rules,
        costs_breakdown=dict(st.costs),
    )
    tracker.record(
        result,
        market,
        configuracion=configuracion or strategy.name,
        variante=variante,
        params=params or {},
    )
    return result
