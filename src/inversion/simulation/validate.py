"""Validación del simulador y margen diario/mensual (docs/plan_hito_1_2.md §4 y §7).

a) Frente al motor diario: mismas mezclas ya vistas (60/40 y cartera permanente), la misma política
   (aportaciones con banda) y las rentabilidades reales de 2010-10 a 2026-11, sin bootstrap.
b) Calibración del generador: proporción histórica de ventanas de 10 años del 60/40 con caída
   mayor que el límite frente a la probabilidad del bootstrap sin desmediar.

El margen se mide con el motor diario y las mismas mezclas, pero con 100.000 € y sin aportaciones:
con 100 € la comisión mínima de 3 € hunde el TWR de los primeros meses y esa caída (de costes, no de
mercado) entra en la medida mensual y achica el margen. Margen = caída a fin de mes − caída diaria,
recta en el peso de la renta variable por los dos puntos.
"""

from __future__ import annotations

import math
import statistics
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from datetime import date
from typing import Any

import numpy as np
import pandas as pd

from inversion.backtest.config import (
    BacktestConfig,
    CostConfig,
    Execution,
    OrderPolicy,
    Tariff,
    load_costs,
    load_delisting,
    load_tax,
)
from inversion.backtest.costs import spread_bp
from inversion.backtest.engine import BacktestResult, FixedWeights, Strategy, run_backtest
from inversion.backtest.market import Market
from inversion.pit.api import PitReader
from inversion.simulation.daily import Parts, Shapes
from inversion.simulation.inputs import CLASSES, History
from inversion.simulation.policy import max_drawdown, simulate
from inversion.simulation.run import (
    Margin,
    Mix,
    base_spec,
    outer_limits,
    simulate_mix,
    spain_share_cap,
)
from inversion.validation.tracking import Tracker

START, END = date(2010, 10, 1), date(2026, 11, 30)
VALIDATION_MIXES = (
    Mix("60_40", {"rv": 0.6, "bonos": 0.4}),
    Mix("cartera_permanente", {"rv": 0.25, "bonos": 0.25, "oro": 0.25}),
)
TOL_CAGR_PP = 0.25
TOL_DD_PP = 2.0
TOL_TAX_SHARE = 0.002
BAND = 0.075
MIN_LIQUIDITY = 0.05


def half_spreads(
    costs: CostConfig, market: Market, cls_ids: Mapping[str, int], days: list[date]
) -> dict[str, float]:
    """Medio spread + slippage en pb por clase: mediana de lo que estima el motor en `days`.
    Con órdenes de cientos de euros el impacto es despreciable y no se añade."""
    out = {}
    for k, iid in cls_ids.items():
        vals = [spread_bp(costs, market, iid, d) / 2 for d in days if market.valid_bar(iid, d)]
        out[k] = (statistics.median(vals) if vals else costs.spread_bp_por_tramo[-1].bp / 2) + (
            costs.slippage_bp
        )
    return out


def owner_config(
    cls_ids: Mapping[str, int],
    classes: Iterable[str],
    *,
    window: tuple[date, date],
    fractional: bool,
    limits: bool,
    tariff: str,
    min_order: float,
    min_liquidity: float,
    capital: float | None = None,
    spain_cap: bool = False,
    class_cap: bool = False,
    cap_band: bool = False,
    liquidity_floor: float = 0.0,
    liquidity_ids: tuple[int, ...] = (),
) -> BacktestConfig:
    """Configuración del motor con la política del titular. La usan la validación (`engine_run`) y
    el runtime (`portfolio.orders`, hito 2.3): una sola definición, así el sistema que opera es el
    validado por construcción."""
    money = {} if capital is None else {"initial_capital": capital, "monthly_contribution": 0.0}
    lim: dict[str, object] = {}
    if limits:
        caps, groups = outer_limits()
        lim = {
            "caps": {cls_ids[k]: float(caps[CLASSES.index(k)]) for k in classes
                     if caps[CLASSES.index(k)] < 1.0},
            "group_caps": tuple(
                (tuple(cls_ids[CLASSES[i]] for i in members if CLASSES[i] in cls_ids), cap)
                for members, cap in groups
            ),
        }  # fmt: skip
        if spain_cap and "es" in cls_ids:  # preregistro 2.7
            lim["share_caps"] = tuple(
                (cls_ids[CLASSES[j]], tuple(cls_ids[CLASSES[i]] for i in members
                                            if CLASSES[i] in cls_ids), cap)
                for j, members, cap in spain_share_cap())  # fmt: skip
        if class_cap:  # preregistro 2.7b, desde 6.667 € (la compra mínima cabe en la banda)
            lim["buy_caps_from"] = min_order / BAND
        if cap_band:  # preregistro 2.7c
            lim["cap_sell_band"] = True
    return BacktestConfig(
        start=window[0],
        end=window[1],
        **money,
        order_policy=OrderPolicy.APORTACIONES_CON_BANDA,
        rebalance_band=BAND,
        max_orders_per_rebalance=1,
        fractional=fractional,
        min_liquidity=min_liquidity,
        liquidity_floor=liquidity_floor,
        liquidity_ids=liquidity_ids,
        tariff=Tariff(tariff),
        min_order_eur=min_order,
        **lim,
    )


def engine_run(
    market: Market,
    reader: PitReader,
    cls_ids: Mapping[str, int],
    mix: Mix,
    tracker: Tracker,
    *,
    fractional: bool,
    capital: float | None = None,
    limits: bool = False,
    configuracion: str | None = None,
    tariff: str = "ibkr_fija",
    min_order: float = 0.0,
    window: tuple[date, date] = (START, END),
    strategy: Strategy | None = None,
    min_liquidity: float = MIN_LIQUIDITY,
    spain_cap: bool = False,
    class_cap: bool = False,
    cap_band: bool = False,
    costs: CostConfig | None = None,
    execution: Execution | None = None,
    liquidity_floor: float = 0.0,
    liquidity_ids: tuple[int, ...] = (),
) -> BacktestResult:
    """Motor con la política del titular. `costs` y `execution`: otros costes o precio de ejecución
    (variantes de la puerta del 2.7e); por defecto, los de la configuración y el cierre.
    `liquidity_floor`/`liquidity_ids`: la liquidez mínima siempre (O4), como `owner_floor` del
    sistema; sin ellos el motor no la reserva y no es el sistema que corre el gemelo.
    `strategy`: otra estrategia sobre las mismas
    instrucciones (la del Risk Engine del 1.5b); por defecto, los pesos fijos de la mezcla.
    `capital`: inicial sin aportaciones (para el margen).
    `limits`: con los límites exteriores de `config/risk_limits.yaml` (hito 1.4), igual que el
    simulador con `base_spec` por defecto."""
    variant = "fracciones" if fractional else "titulos_enteros"
    if capital is not None:
        variant = f"margen_capital_{capital:.0f}"
    if limits:
        variant += "_con_limites"
    cfg = owner_config(cls_ids, mix.weights, window=window, fractional=fractional, limits=limits,
                       tariff=tariff, min_order=min_order, min_liquidity=min_liquidity,
                       capital=capital, spain_cap=spain_cap, class_cap=class_cap,
                       cap_band=cap_band, liquidity_floor=liquidity_floor,
                       liquidity_ids=liquidity_ids)  # fmt: skip
    if liquidity_floor > 0:
        variant += "_liquidez_minima_siempre"
    if spain_cap:
        variant += "_espana_en_rv"
    if class_cap:
        variant += "_compras_hasta_maximo"
    if cap_band:
        variant += "_venta_limite_con_banda"
    if execution is not None:
        cfg = cfg.model_copy(update={"execution": execution})
    strat = strategy or FixedWeights({cls_ids[k]: w for k, w in mix.weights.items()}, name=mix.name)
    return run_backtest(
        cfg, strat, market, reader, costs or load_costs(), load_tax(), load_delisting(),
        tracker=tracker, configuracion=configuracion or f"simulador_vs_motor:{mix.name}",
        variante=variant,
    )  # fmt: skip


def twr_series(res: BacktestResult) -> pd.Series:
    return pd.Series(
        [r.unit_value for r in res.records], index=pd.to_datetime([r.day for r in res.records])
    )


def drawdown_of(index: pd.Series) -> float:
    return float((index / index.cummax() - 1).min())


def month_end(index: pd.Series) -> pd.Series:
    first = pd.Series([1.0], index=[index.index[0] - pd.Timedelta(days=1)])
    out: pd.Series = pd.concat([first, index.resample("ME").last()])
    return out


def annualized(index: pd.Series) -> float:
    years = (index.index[-1] - index.index[0]).days / 365.25
    return float((index.iloc[-1] / index.iloc[0]) ** (1 / years) - 1)


@dataclass(frozen=True)
class EngineComparison:
    mix: str
    variant: str
    cagr_engine: float
    cagr_sim: float
    dd_engine_monthly: float
    dd_engine_daily: float
    dd_sim: float
    tax_engine: float
    tax_sim: float
    final_engine: float
    final_sim: float

    @property
    def cagr_diff_pp(self) -> float:
        return (self.cagr_sim - self.cagr_engine) * 100

    @property
    def dd_diff_pp(self) -> float:
        return (self.dd_sim - self.dd_engine_monthly) * 100

    @property
    def tax_diff_share(self) -> float:
        return abs(self.tax_sim - self.tax_engine) / self.final_engine

    @property
    def passes(self) -> bool:
        return (
            abs(self.cagr_diff_pp) < TOL_CAGR_PP
            and abs(self.dd_diff_pp) < TOL_DD_PP
            and self.tax_diff_share < TOL_TAX_SHARE
        )


def sim_history_run(
    history: History,
    mix: Mix,
    half_spread_bp: Mapping[str, float],
    limits: bool = False,
    tariff: str = "ibkr_fija",
    min_order: float = 0.0,
    window: tuple[date, date] = (START, END),
    min_liquidity: float = MIN_LIQUIDITY,
    risk_overlay: Any = None,
) -> tuple[pd.Series, float, float]:
    """(índice TWR mensual, IRPF pagado, patrimonio final) del simulador con la historia real.
    `risk_overlay`: regla de supervivencia (SimLadder) para el control de implementación del 1.6."""
    rets = history.returns.loc[pd.Timestamp(window[0]) : pd.Timestamp(window[1]), list(CLASSES)]
    rate = history.cash_rate.loc[rets.index]
    # Una sola escala del IRPF (la de 2016: 19/21/23 %); el motor aplica la de cada año. Con bases
    # del ahorro por debajo de 50.000 € los tramos que se usan coinciden desde 2016 (declarado).
    # Sin límites exteriores ni dividendo de España: el motor no los tiene en esta prueba.
    no_limits: dict[str, Any] = {} if limits else {"caps": None, "group_caps": ()}
    spec = base_spec(
        mix, half_spread_bp, 2016, tariff, distribution_yield=None,
        min_liquidity=min_liquidity, band=BAND, min_order=min_order, **no_limits,
    )  # fmt: skip
    if risk_overlay is not None:
        spec = replace(spec, risk_overlay=risk_overlay)
    res = simulate(rets.to_numpy()[None], spec, rate.to_numpy(), start_month=window[0].month)
    index = pd.Series(
        np.concatenate([[1.0], np.cumprod(1 + res.twr[0])]),
        index=[
            rets.index[0] - pd.Timedelta(days=1),
            *pd.DatetimeIndex(rets.index).to_period("M").to_timestamp("M"),
        ],
    )
    return index, float(res.taxes_paid[0]), float(res.nav[0, -1])


def compare(
    history: History,
    mix: Mix,
    engine_res: BacktestResult,
    half_spread_bp: Mapping[str, float],
    variant: str,
    limits: bool = False,
    tariff: str = "ibkr_fija",
    min_order: float = 0.0,
    window: tuple[date, date] = (START, END),
) -> EngineComparison:
    eng = twr_series(engine_res)
    sim, tax_sim, final_sim = sim_history_run(history, mix, half_spread_bp, limits, tariff,
                                              min_order, window)  # fmt: skip
    last = engine_res.records[-1]
    return EngineComparison(
        mix.name,
        variant,
        annualized(month_end(eng)),
        annualized(sim),
        drawdown_of(month_end(eng)),
        drawdown_of(eng),
        drawdown_of(sim),
        last.taxes_paid,
        tax_sim,
        last.nav,
        final_sim,
    )


def measured_margin(res: BacktestResult) -> float:
    """Caída a fin de mes menos caída diaria del TWR (≥ 0: el mínimo diario nunca es mayor)."""
    s = twr_series(res)
    return drawdown_of(month_end(s)) - drawdown_of(s)


def fit_margin(runs: Mapping[str, BacktestResult]) -> Margin:
    weights = {m.name: m.equity for m in VALIDATION_MIXES}
    return Margin.through(sorted((weights[n], measured_margin(r)) for n, r in runs.items()))


# --- b) Calibración ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Calibration:
    windows: int
    historical_share: float
    effective_n: float
    ci_low: float
    ci_high: float
    bootstrap_share: dict[str, float]

    @property
    def passes(self) -> bool:
        return all(self.ci_low <= p <= self.ci_high for p in self.bootstrap_share.values())


def wilson(p: float, n: float, z: float = 1.96) -> tuple[float, float]:
    if n <= 0:
        return 0.0, 1.0
    den = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / den
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return max(0.0, centre - half), min(1.0, centre + half)


def calibrate(
    history: History,
    half_spread_bp: Mapping[str, float],
    limit: float,
    n_paths: int,
    tax_year: int,
) -> Calibration:
    """Ventanas históricas de 120 meses del 60/40 (con la política del titular) frente al bootstrap
    sin desmediar. Las ventanas se solapan: n efectivo = meses / 120 (ventanas sin solape)."""
    mix = VALIDATION_MIXES[0]
    spec = base_spec(mix, half_spread_bp, tax_year)
    rets = history.returns[list(CLASSES)].to_numpy()
    rate = history.cash_rate.to_numpy()
    starts = range(len(rets) - 120 + 1)
    windows = np.stack([rets[s : s + 120] for s in starts])
    rates = np.stack([rate[s : s + 120] for s in starts])
    months = pd.DatetimeIndex(history.returns.index).month.to_numpy()
    # Mes natural de inicio distinto en cada ventana: se agrupa por mes para el pago de junio.
    dd = np.empty(len(windows))
    for mth in range(1, 13):
        sel = np.where(months[: len(windows)] == mth)[0]
        if len(sel):
            dd[sel] = max_drawdown(simulate(windows[sel], spec, rates[sel], start_month=mth).twr)
    share = float((dd < -limit).mean())
    n_eff = len(rets) / 120
    lo, hi = wilson(share, n_eff)
    boot = {}
    annual = np.zeros(len(CLASSES))  # sin uso: demean=False
    for block in ("12-24", "36"):
        res = simulate_mix(
            history, annual, float(rate.mean()), mix, spec, block=block, n_paths=n_paths,
            demean=False,
        )  # fmt: skip
        boot[block] = float((max_drawdown(res.twr) < -limit).mean())
    return Calibration(len(windows), share, n_eff, lo, hi, boot)


def params_of(mix: Mix) -> dict[str, Any]:
    return {"pesos": dict(mix.weights), "banda": BAND, "liquidez_minima": MIN_LIQUIDITY}


# --- Caída diaria con recorridos (plan 1.3 §3) ----------------------------------------------------

DAILY_TOL_PP = 2.0
ETF_SOURCES = ("EUNL", "SXRP", "4GLD")


@dataclass(frozen=True)
class DailyCheck:
    mix: str
    shapes: str  # "ETFs" o "sustitutos"
    engine_daily: float
    sim_daily: float
    sim_monthly: float

    @property
    def diff_pp(self) -> float:
        return (self.sim_daily - self.engine_daily) * 100

    @property
    def passes(self) -> bool:
        return abs(self.diff_pp) < DAILY_TOL_PP


def daily_check(
    history: History,
    shapes: Shapes,
    mix: Mix,
    half_spread_bp: Mapping[str, float],
    engine_res: BacktestResult,
    label: str,
) -> DailyCheck:
    """Caída diaria reconstruida por el simulador con la historia real (100.000 €, sin
    aportaciones, como la medida del margen) frente a la del motor diario."""
    months = pd.DatetimeIndex(history.returns.index)
    sel = np.where((months >= pd.Timestamp(START)) & (months <= pd.Timestamp(END)))[0]
    rets = history.returns.iloc[sel][list(CLASSES)].to_numpy()
    rate = history.cash_rate.iloc[sel].to_numpy()
    spec = base_spec(
        mix, half_spread_bp, 2016, caps=None, group_caps=(), distribution_yield=None,
        min_liquidity=MIN_LIQUIDITY, band=BAND, initial=100_000.0, monthly=0.0,
    )  # fmt: skip
    res = simulate(rets[None], spec, rate, start_month=START.month,
                   shapes=(shapes.dev, shapes.frac, sel[None, :].astype(np.intp)))  # fmt: skip
    assert res.daily_dd is not None
    return DailyCheck(
        mix.name,
        label,
        drawdown_of(twr_series(engine_res)),
        float(res.daily_dd[0]),
        float(max_drawdown(res.twr)[0]),
    )


def without_etfs(
    sources: Mapping[str, list[tuple[str, pd.Timestamp, Parts]]],
) -> dict[str, list[tuple[str, pd.Timestamp, Parts]]]:
    """Las mismas fuentes sin los ETFs: mide en 2010-2026 cuánto se equivocan los sustitutos."""
    return {k: [x for x in v if x[0] not in ETF_SOURCES] for k, v in sources.items()}


def rolling_windows(
    first: date = START, last_end: date = END, months: int = 120
) -> list[tuple[date, date]]:
    """Ventanas de `months` meses que empiezan el día 1 de cada mes desde `first` y terminan, como
    tarde, el último día del mes de `last_end` (plan 1.4, §6.2 bis)."""
    out = []
    start = pd.Timestamp(first).to_period("M")
    stop = pd.Timestamp(last_end).to_period("M")
    while start + months - 1 <= stop:
        end = (start + months - 1).to_timestamp(how="end").date()
        out.append((start.to_timestamp().date(), end))
        start += 1
    return out
