"""Evaluación de cada (mezcla, perfil) del hito 1.3 (docs/plan_hito_1_3.md §5-§7).

Se ejecuta en procesos paralelos: `init` recibe el estado común (historia, recorridos, primas) y
`evaluate` devuelve un `UnitEval` con todo lo que la regla de elección necesita, más la serie
histórica de la mezcla (1972-2026, sin desmediar) para el Deflated Sharpe y la PBO.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

import numpy as np

from inversion.simulation import run as R
from inversion.simulation.daily import Shapes
from inversion.simulation.inputs import CLASSES, History
from inversion.simulation.policy import Array, PolicySpec, max_drawdown, simulate
from inversion.simulation.selection import Prereg, Profile, UnitEval, make_mix

# Margen fijo del hito 1.2 (docs/calidad/2026-12-02_simulador.md §3): solo como sensibilidad.
MARGIN_1_2 = R.Margin(slope=0.1410288715988758, intercept=0.012450601285369421)


@dataclass(frozen=True)
class State:
    pr: Prereg
    history: History
    shapes: Shapes
    subsamples: dict[str, tuple[History, Shapes]]  # submuestras y mitades
    annual: dict[float, Array]  # prima → rentabilidad anual declarada por clase
    estr: float
    half_spread_bp: dict[str, float]
    tax_year: int


_STATE: dict[str, State] = {}


def init(state: State) -> None:
    _STATE["s"] = state


@dataclass(frozen=True)
class Task:
    name: str
    weights: tuple[float, float, float, float]  # (rv, bonos, oro, liquidez)
    profile: Profile
    alternative: str | None = None
    caps: bool = True  # False en las informativas que pasan los límites (cartera permanente)
    es_share: float | None = None  # None = la del preregistro
    # Hito 1.4 (forma de invertir); por defecto, la del hito 1.3.
    tariff: str = "ibkr_fija"
    min_order: float = 0.0  # umbral de compra (EUR)
    money: float = 0.0  # parte de la liquidez en el ETF monetario
    # Liquidez mínima en efectivo; None = la de config/risk_limits.yaml. 0 cuando la cubre el
    # monetario (revisión 2 del preregistro 1.4: «siempre invertida en letras o monetarios»).
    min_liquidity: float | None = None
    # Hito 1.5b: regla de caída en el simulador (policy.SimOverlay); None = sin acciones.
    risk_overlay: Any = None
    # Preregistro 2.7: banda de España dentro de la renta variable en la política de compras.
    spain_cap: bool = False
    class_cap: bool = False  # preregistro 2.7b: las compras no pasan el máximo de su clase
    cap_band: bool = False  # preregistro 2.7c: venta por límite por encima de máximo + banda


def specs(task: Task, st: State, **kw: Any) -> tuple[R.Mix, PolicySpec, PolicySpec]:
    """(mezcla, política para el riesgo sin comisión mínima, política con la tarifa real)."""
    es = st.pr["espana_en_rv"] if task.es_share is None else task.es_share
    mix = make_mix(task.name, *task.weights, es_share=es)
    if task.money > 0:
        if task.money > task.weights[3] + 1e-12:
            raise ValueError(f"{task.name}: el monetario supera la liquidez")
        mix = R.Mix(mix.name, {**mix.weights, "mon": task.money})
    eq = (CLASSES.index("rv"), CLASSES.index("es"))
    limits: dict[str, Any] = {"group_caps": ((eq, task.profile.rv_max),)}
    if not task.caps:
        limits = {"caps": None, "group_caps": ()}
    kw = {"min_order": task.min_order, **kw}
    if task.min_liquidity is not None:
        kw = {"min_liquidity": task.min_liquidity, **kw}
    if task.risk_overlay is not None:
        kw = {"risk_overlay": task.risk_overlay, **kw}
    if task.spain_cap:
        kw = {"share_caps": R.spain_share_cap(), **kw}
    wealth = R.base_spec(mix, st.half_spread_bp, st.tax_year, task.tariff, **limits, **kw)
    if task.class_cap:  # desde el patrimonio en que la compra mínima cabe en la banda (6.667 €)
        wealth = replace(wealth, buy_caps_from=task.min_order / wealth.band)
    if task.cap_band:
        wealth = replace(wealth, cap_sell_band=True)
    risk = wealth
    if st.pr["riesgo_sin_comision_minima"]:  # también sin el mínimo de la tarifa fija de España
        no_min = tuple((j, rate, 0.0, fee) for j, rate, _, fee in wealth.class_commission)
        risk = replace(wealth, commission_min=0.0, class_commission=no_min)
    return mix, risk, wealth


def wealth_median(task: Task, prem: float, seed: int) -> float:
    """Patrimonio mediano neto de IRPF latente con la tarifa real (la segunda semilla del 1.4)."""
    st = _STATE["s"]
    mix, _, wealth_spec = specs(task, st)
    n, months = st.pr["trayectorias"], st.pr["meses"]
    res = R.simulate_mix(st.history, st.annual[prem], st.estr, mix, wealth_spec, block="12-24",
                         n_paths=n, months=months, seed=seed)  # fmt: skip
    return float(np.median(res.final_net))


def evaluate(task: Task) -> tuple[UnitEval, Array]:
    st = _STATE["s"]
    pr, prof = st.pr, task.profile
    mix, risk, wealth_spec = specs(task, st)
    limit = prof.limit
    s1 = pr["semillas"][0]
    central = pr["prima_central"]
    n, months = pr["trayectorias"], pr["meses"]
    p: dict[tuple[str, str, float, int], float] = {}
    extra: dict[str, float] = {}
    for sample in pr["submuestras"]:
        h, sh = st.subsamples[sample]
        for block in pr["bloques"]:
            for prem in pr["primas"]:
                for seed in pr["semillas"]:
                    res = R.simulate_mix(
                        h, st.annual[prem], st.estr, mix, risk,
                        block=block, n_paths=n, months=months, seed=seed, shapes=sh,
                    )  # fmt: skip
                    assert res.daily_dd is not None
                    p[(sample, block, prem, seed)] = float((res.daily_dd < -limit).mean())
                    if (sample, block, prem, seed) == ("completa", "12-24", central, s1):
                        dd = res.daily_dd
                        monthly = max_drawdown(res.twr) - MARGIN_1_2(mix.equity)
                        extra |= {
                            "caida_p50": float(np.median(dd)),
                            "caida_p5": float(np.percentile(dd, 5)),
                            "p_margen_fijo_1_2": float((monthly < -limit).mean()),
                            "p_caida_mensual_sin_margen": float(
                                (max_drawdown(res.twr) < -limit).mean()
                            ),
                        }
    halves = {}
    for half in pr["mitades"]:
        h, sh = st.subsamples[half]
        for block in pr["bloques"]:
            res = R.simulate_mix(h, st.annual[central], st.estr, mix, risk, block=block,
                                 n_paths=n, months=months, seed=s1, shapes=sh)  # fmt: skip
            assert res.daily_dd is not None
            halves[(half, block)] = float((res.daily_dd < -limit).mean())
    wealth = {}
    for prem in pr["primas"]:
        res = R.simulate_mix(st.history, st.annual[prem], st.estr, mix, wealth_spec,
                             block="12-24", n_paths=n, months=months, seed=s1)  # fmt: skip
        wealth[prem] = float(np.median(res.final_net))
        if prem == central:
            deflator = (1 + R.INFLATION) ** (months / 12)
            extra |= {
                "patrimonio_p5": float(np.percentile(res.nav[:, -1], 5)),
                "patrimonio_p50": float(np.median(res.nav[:, -1])),
                "patrimonio_p95": float(np.percentile(res.nav[:, -1], 95)),
                "patrimonio_real_p50": float(np.median(res.nav[:, -1]) / deflator),
                "irpf_p50": float(np.median(res.taxes_paid)),
                "costes_p50": float(np.median(res.costs)),
            }
    stress_spec = replace(risk, initial=risk.monthly)
    stress = {
        s.scenario: s.drawdown
        for s in R.run_stress(st.history, mix, stress_spec, R.ZERO_MARGIN, st.estr, st.shapes)
    }
    # Serie histórica real (sin desmediar) con la política del titular: Deflated Sharpe y PBO.
    rets = st.history.returns[list(CLASSES)].to_numpy()
    hist = simulate(rets[None], risk, st.history.cash_rate.to_numpy(),
                    start_month=int(st.history.returns.index[0].month))  # fmt: skip
    unit = UnitEval(task.name, prof.name, task.weights, stress, p, halves, wealth, extra,
                    task.alternative)  # fmt: skip
    return unit, hist.twr[0]
