"""Ejecutar una mezcla: trayectorias, métricas, crisis y registro (plan 1.2 §2-§5, §8).

Todo lo que sale de aquí es una PREDICCIÓN condicionada a las rentabilidades esperadas declaradas
(una estimación), salvo los escenarios de crisis, que reproducen rentabilidades históricas (hechos)
con la política del titular.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from datetime import date
from typing import Any, Protocol

import numpy as np
import pandas as pd
from numpy.typing import NDArray

from inversion.backtest.config import load_costs, load_tax
from inversion.simulation.bootstrap import block_indices, demeaned, paths
from inversion.simulation.daily import Shapes
from inversion.simulation.inputs import CLASSES, MONEY, MONEY_DRAG, History
from inversion.simulation.policy import (
    Array,
    CashRule,
    PolicySpec,
    SimResult,
    max_drawdown,
    simulate,
)

PATHS = 10_000
MONTHS = 120
SEED = 20261202
BLOCKS: dict[str, tuple[int, int]] = {"12-24": (12, 24), "36": (36, 36)}
INFLATION = 0.02
STRESS_WEALTH = 30_000.0
EQUITY = ("rv", "es")
SPAIN_DIVIDEND = 0.043  # supuesto declarado (media real 2011-2026: 4,34 %, empalmes.yaml)


class SeriesTracker(Protocol):
    def record_series(
        self,
        *,
        configuracion: str,
        variante: str | None,
        params: Mapping[str, Any],
        metrics: Mapping[str, float],
        returns: pd.Series,
        notes: str = "",
        extra_tags: Mapping[str, str] | None = None,
    ) -> str | None: ...


@dataclass(frozen=True)
class Mix:
    name: str
    weights: Mapping[str, float]  # por clase de CLASSES; la liquidez es lo que falta hasta 1

    @property
    def equity(self) -> float:
        return sum(self.weights.get(k, 0.0) for k in EQUITY)

    def vector(self) -> Array:
        return np.array([self.weights.get(k, 0.0) for k in CLASSES])


@dataclass(frozen=True)
class Margin:
    """Margen por medir solo a fin de mes, recta en el peso de la renta variable (plan §4)."""

    slope: float
    intercept: float
    points: tuple[tuple[float, float], ...] = ()  # (peso de renta variable, margen medido)

    def __call__(self, equity: float) -> float:
        return max(0.0, self.intercept + self.slope * equity)

    @staticmethod
    def through(points: list[tuple[float, float]]) -> Margin:
        (x0, y0), (x1, y1) = points
        slope = (y1 - y0) / (x1 - x0)
        return Margin(slope, y0 - slope * x0, tuple(points))


ZERO_MARGIN = Margin(0.0, 0.0)


def outer_limits() -> tuple[Array, tuple[tuple[tuple[int, ...], float], ...]]:
    """Límites exteriores de `config/risk_limits.yaml` por clase y del grupo de renta variable."""
    import yaml

    from inversion.core.config import config_dir

    lim = yaml.safe_load((config_dir() / "risk_limits.yaml").read_text(encoding="utf-8"))
    outer = lim["outer_limits"]
    caps = np.ones(len(CLASSES))
    caps[CLASSES.index("bonos")] = outer["bonos_gobierno"]["max"]
    caps[CLASSES.index("oro")] = outer["oro"]["max"]
    eq = tuple(CLASSES.index(k) for k in EQUITY)
    return caps, ((eq, float(outer["renta_variable"]["max"])),)


def spain_share_cap() -> tuple[tuple[int, tuple[int, ...], float], ...]:
    """Banda de España dentro de la renta variable (preregistro 2.7), en índices del simulador."""
    import yaml

    from inversion.core.config import config_dir

    lim = yaml.safe_load((config_dir() / "risk_limits.yaml").read_text(encoding="utf-8"))
    eq = tuple(CLASSES.index(k) for k in EQUITY)
    return ((CLASSES.index("es"), eq, float(lim["spain_band_within_equity"]["max"])),)


def base_spec(
    mix: Mix,
    half_spread_bp: Mapping[str, float],
    tax_year: int,
    tariff: str = "ibkr_fija",
    **kw: Any,
) -> PolicySpec:
    """Política del titular con los costes, límites e IRPF (escala de `tax_year`) de config/.
    `tariff`: la de IBKR de `config/costes.yaml`. Todas las clases cotizan en Xetra salvo España
    (Madrid): si la tarifa no se aplica en Madrid (`sin_escalonada`), España paga la fija, como en
    el motor."""
    costs, tax = load_costs(), load_tax()
    fixed = costs.tarifas[tariff]
    flat = costs.tarifas["ibkr_fija"]
    ci = costs.interes_liquidez
    caps, groups = outer_limits()
    scale, _ = tax.scale(tax_year)
    dist = np.zeros(len(CLASSES))
    dist[CLASSES.index("es")] = SPAIN_DIVIDEND
    spec = PolicySpec(
        targets=mix.vector(),
        caps=caps,
        group_caps=groups,
        commission_rate=fixed.rate,
        commission_min=fixed.min_eur,
        commission_fee=fixed.fee_eur,
        class_commission=(
            ((CLASSES.index("es"), flat.rate, flat.min_eur, flat.fee_eur),)
            if "MC" in fixed.sin_escalonada
            else ()
        ),
        half_spread_bp=np.array([half_spread_bp.get(k, 0.0) for k in CLASSES]),
        distribution_yield=dist,
        scale=scale,
        cash_rule=CashRule(ci.umbral_eur, ci.patrimonio_completo_eur, ci.diferencial),
    )
    return replace(spec, **kw)


@dataclass
class MixOutcome:
    mix: Mix
    block: str
    p_breach: float  # P(caída TWR + margen > límite) en los 10 años
    drawdown_pct: dict[str, float]  # percentiles de la caída (con margen)
    wealth: dict[str, float]  # percentiles del patrimonio final, nominal
    wealth_real: dict[str, float]
    wealth_net: dict[str, float]  # tras vender todo y pagar el IRPF latente
    contributed: float
    taxes_median: float
    costs_median: float
    euro_drawdown_median: float  # información: caída del patrimonio en euros
    negative_cash_share: float  # trayectorias que tuvieron que vender para pagar el IRPF
    seconds: float = 0.0
    extra: dict[str, float] = field(default_factory=dict)


def euro_drawdown(nav: Array) -> Array:
    peak = np.maximum.accumulate(nav, axis=1)
    dd = np.divide(nav, peak, out=np.ones_like(nav), where=peak > 0) - 1.0
    out: Array = dd.min(axis=1)
    return out


def _pct(x: Array) -> dict[str, float]:
    return {f"p{q}": float(np.percentile(x, q)) for q in (5, 25, 50, 75, 95)}


def summarize(
    res: SimResult, mix: Mix, block: str, margin: Margin, limit: float, months: int
) -> MixOutcome:
    # Con recorridos diarios, la caída diaria medida; si no, la mensual más el margen (hito 1.2).
    dd = res.daily_dd if res.daily_dd is not None else max_drawdown(res.twr) - margin(mix.equity)
    deflator = (1 + INFLATION) ** (months / 12)
    return MixOutcome(
        mix=mix,
        block=block,
        p_breach=float((dd < -limit).mean()),
        drawdown_pct=_pct(dd),
        wealth=_pct(res.nav[:, -1]),
        wealth_real=_pct(res.nav[:, -1] / deflator),
        wealth_net=_pct(res.final_net),
        contributed=float(res.contributed[0, -1]),
        taxes_median=float(np.median(res.taxes_paid)),
        costs_median=float(np.median(res.costs)),
        euro_drawdown_median=float(np.median(euro_drawdown(res.nav[:, 1:]))),
        negative_cash_share=float((res.negative_cash_months > 0).mean()),
    )


def simulate_mix(
    history: History,
    annual: Array,  # (K,) rentabilidad compuesta anual declarada por clase
    cash_rate: float,
    mix: Mix,
    spec: PolicySpec,
    *,
    block: str = "12-24",
    n_paths: int = PATHS,
    months: int = MONTHS,
    seed: int = SEED,
    demean: bool = True,
    start_month: int = 1,
    shapes: Shapes | None = None,
) -> SimResult:
    """Trayectorias bootstrap de la mezcla. Con la misma semilla y bloque, los mismos meses
    históricos para todas las mezclas (números aleatorios comunes). Con `shapes` (alineadas con
    `history`), cada mes remuestreado lleva su recorrido diario y se mide la caída diaria."""
    del mix
    hist = demeaned(history.returns[list(CLASSES)].to_numpy(), annual, demean=demean)
    if demean:
        # El monetario sigue al tipo de hoy, como la liquidez (que rinde `cash_rate` constante): sin
        # las oscilaciones históricas de los tipos, que no tiene un ETF del €STR.
        j = CLASSES.index(MONEY)
        hist[:, j] = (1.0 + annual[j]) ** (1.0 / 12.0) - 1.0
    lo, hi = BLOCKS[block]
    idx = block_indices(len(hist), n_paths, months, lo, hi, seed)
    sh = None if shapes is None else (shapes.dev, shapes.frac, idx)
    return simulate(paths(hist, idx), spec, cash_rate, start_month=start_month, shapes=sh)


def subset(
    history: History, shapes: Shapes | None, start: str, end: str
) -> tuple[History, Shapes | None]:
    """Submuestra de la historia (y sus recorridos diarios), p. ej. 1999-2026 o las mitades."""
    sel = (history.returns.index >= pd.Timestamp(start)) & (
        history.returns.index <= pd.Timestamp(end)
    )
    h = replace(history, returns=history.returns[sel], cash_rate=history.cash_rate[sel])
    if shapes is None:
        return h, None
    return h, Shapes(shapes.dev[sel], shapes.frac[sel], shapes.source[sel])


# --- Escenarios de crisis (plan §5) ---------------------------------------------------------------


@dataclass(frozen=True)
class Scenario:
    name: str
    start: str  # "AAAA-MM"
    end: str
    gold_as_cash: bool = False


SCENARIOS = (
    Scenario("1973-74", "1973-01", "1974-12"),
    Scenario("1973-74 (oro = liquidez)", "1973-01", "1974-12", gold_as_cash=True),
    Scenario("2000-03", "2000-01", "2003-03"),
    Scenario("2007-09", "2007-10", "2009-03"),
    Scenario("2022", "2022-01", "2022-10"),
)
SYNTHETIC = ("sintético (RV −55 %, bonos −15 % en 18 meses)", 18, -0.55, -0.15)


def scenario_returns(history: History, sc: Scenario) -> tuple[Array, Array]:
    """(M, K) rentabilidades históricas mes a mes y (M,) tipo de la liquidez. Sin desmediar."""
    rets = history.returns.loc[sc.start : sc.end, list(CLASSES)].copy()
    rate = history.cash_rate.loc[sc.start : sc.end]
    if sc.gold_as_cash:
        rets["oro"] = rate / 12
    return rets.to_numpy(), rate.to_numpy()


def synthetic_returns(cash_rate: float) -> tuple[Array, Array]:
    _, months, eq, bonds = SYNTHETIC
    r = np.full((months, len(CLASSES)), cash_rate / 12)
    r[:, CLASSES.index(MONEY)] = (cash_rate - MONEY_DRAG) / 12
    for k in EQUITY:
        r[:, CLASSES.index(k)] = (1 + eq) ** (1 / months) - 1
    r[:, CLASSES.index("bonos")] = (1 + bonds) ** (1 / months) - 1
    return r, np.full(months, cash_rate)


def stress_start(mix: Mix, spec: PolicySpec, wealth: float = STRESS_WEALTH) -> tuple[Array, float]:
    """Estado inicial prudente: renta variable en el borde de la banda (objetivo + banda, sin pasar
    su techo); el resto, a prorrata de sus objetivos. Coste fiscal = valor (sin plusvalías)."""
    tg = mix.vector()
    eq_idx = [CLASSES.index(k) for k in EQUITY]
    eq_target = tg[eq_idx].sum()
    cap = min((c for m, c in spec.group_caps if set(m) == set(eq_idx)), default=1.0)
    eq_edge = min(eq_target + spec.band, cap) if eq_target > 0 else 0.0
    w = np.zeros(len(CLASSES))
    if eq_target > 0:
        w[eq_idx] = tg[eq_idx] / eq_target * eq_edge
    rest_idx = [i for i in range(len(CLASSES)) if i not in eq_idx]
    rest_target = tg[rest_idx].sum() + (1 - tg.sum())  # con la liquidez
    scale = (1 - eq_edge) / rest_target if rest_target > 0 else 0.0
    w[rest_idx] = tg[rest_idx] * scale
    cash_w = (1 - tg.sum()) * scale
    return w * wealth, cash_w * wealth


@dataclass(frozen=True)
class StressOutcome:
    scenario: str
    drawdown: float  # caída TWR con margen
    drawdown_raw: float
    euro_drawdown: float  # información


SYNTHETIC_SHAPES = ("2007-10", "2009-03")  # recorridos diarios prestados al sintético (18 meses)


def _scenario_shapes(
    history: History, shapes: Shapes, start: str, end: str, gold_as_cash: bool
) -> tuple[Array, Array, NDArray[np.intp]]:
    sel = np.where((history.returns.index >= pd.Timestamp(start))
                   & (history.returns.index <= pd.Timestamp(end)))[0]  # fmt: skip
    dev, frac = shapes.dev.copy(), shapes.frac.copy()
    if gold_as_cash:  # el oro rinde como la liquidez: sin recorrido propio
        dev[:, :, CLASSES.index("oro")] = 0.0
    return dev, frac, sel[None, :].astype(np.intp)


def run_stress(
    history: History,
    mix: Mix,
    spec: PolicySpec,
    margin: Margin,
    cash_rate_now: float,
    shapes: Shapes | None = None,
) -> list[StressOutcome]:
    """Crisis deterministas. Con `shapes`, caída diaria con los recorridos reales de cada crisis
    (el sintético usa los de 2007-10 a 2009-03); sin ellos, la mensual más el margen."""
    spec = replace(spec, initial=spec.monthly)  # en plena crisis se sigue aportando lo de cada mes
    v0, c0 = stress_start(mix, spec)
    cases = [
        (sc.name, *scenario_returns(history, sc), int(sc.start[5:]), sc.start, sc.end,
         sc.gold_as_cash)
        for sc in SCENARIOS
    ]  # fmt: skip
    cases.append((SYNTHETIC[0], *synthetic_returns(cash_rate_now), 1, *SYNTHETIC_SHAPES, True))
    out = []
    for name, rets, rate, month, start, end, gold_cash in cases:
        sh = None if shapes is None else _scenario_shapes(history, shapes, start, end, gold_cash)
        res = simulate(rets[None], spec, rate, start_month=month, initial_values=v0,
                       initial_cash=c0, shapes=sh)  # fmt: skip
        raw = float(max_drawdown(res.twr)[0])
        dd = float(res.daily_dd[0]) if res.daily_dd is not None else raw - margin(mix.equity)
        out.append(StressOutcome(name, dd, raw, float(euro_drawdown(res.nav)[0])))
    return out


# --- Registro -------------------------------------------------------------------------------------


def record(
    tracker: SeriesTracker,
    outcome: MixOutcome,
    res: SimResult,
    *,
    configuracion: str,
    variante: str,
    params: Mapping[str, Any],
    origin: date,
) -> str | None:
    """Registra la ejecución. Serie: TWR mensual de la trayectoria mediana por patrimonio final,
    fechada desde `origin` (meses SIMULADOS, no históricos)."""
    order = np.argsort(res.nav[:, -1])
    median_path = res.twr[order[len(order) // 2]]
    index = pd.date_range(pd.Timestamp(origin), periods=len(median_path), freq="MS")
    metrics = {
        "p_caida_supera_limite": outcome.p_breach,
        "patrimonio_p50": outcome.wealth["p50"],
        "patrimonio_p5": outcome.wealth["p5"],
        "patrimonio_real_p50": outcome.wealth_real["p50"],
        "patrimonio_neto_p50": outcome.wealth_net["p50"],
        "caida_p50": outcome.drawdown_pct["p50"],
        "caida_p5": outcome.drawdown_pct["p5"],
        "irpf_p50": outcome.taxes_median,
        "costes_p50": outcome.costs_median,
        **outcome.extra,
    }
    return tracker.record_series(
        configuracion=configuracion,
        variante=variante,
        params={**params, "pesos": dict(outcome.mix.weights), "bloque": outcome.block},
        metrics=metrics,
        returns=pd.Series(median_path, index=index),
        notes="serie = trayectoria mediana simulada (fechas ficticias desde el origen)",
        extra_tags={"serie": "simulada"},
    )
