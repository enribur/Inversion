"""Hito 1.5b, revisión 4: regla de supervivencia (config/preregistro_1_5b.yaml, bloque revision_4).

Uso:  uv run python scripts/limites_fase1.py           (ejecución que cuenta: registra en MLflow)
      uv run python scripts/limites_fase1.py --smoke   (prueba: sin registro, informe al scratchpad)
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import numpy as np
import operativa_fase1 as OP
import pandas as pd
import riesgo_fase1 as RF
import sqlalchemy as sa
import yaml
from scipy import stats

from inversion.backtest.data import symbol_ids
from inversion.backtest.engine import BacktestResult
from inversion.backtest.results import require_clean_tree
from inversion.core.config import REPO_ROOT, config_dir
from inversion.db.schema import metadata
from inversion.pit.api import SqlPitReader
from inversion.risk.decision import (
    Context,
    RuleParams,
    calibration_start,
    decision_row,
    pad_next_day,
)
from inversion.risk.dependence import corr_from_cov, sign_regime
from inversion.risk.models import forecast_all
from inversion.risk.overlay import SurvivalWeights
from inversion.risk.stress import drawdown_in
from inversion.risk.survival import cushion, ladder, required_step, survival_table, worst_drawdown
from inversion.risk.volatility import ewma_cov
from inversion.simulation import run as R
from inversion.simulation import validate as V
from inversion.simulation.allocation import init, specs
from inversion.simulation.inputs import CLASSES
from inversion.simulation.operativa import Variant
from inversion.simulation.policy import SimLadder
from inversion.simulation.run import Mix
from inversion.simulation.selection import load_prereg
from inversion.validation.tracking import MlflowTracker, SinRegistro, Tracker, count_trials

PREREG_PATH = "config/preregistro_1_5b.yaml"
FAMILY = "fase1_limites"
WORKERS = 8
pct, num = RF.pct, RF.num
_CTX: dict[str, Any] = {}


def _init(ctx: Context) -> None:
    _CTX["ctx"] = ctx


def _calib(u: int) -> tuple[np.ndarray, bool, int]:
    return calibration_start(_CTX["ctx"], u)


def check_prereg() -> str:
    for path in (PREREG_PATH, RF.PREREG_PATH):
        subprocess.run(["git", "ls-files", "--error-unmatch", path], cwd=REPO_ROOT, check=True,
                       capture_output=True)  # fmt: skip
        if subprocess.run(["git", "diff", "--quiet", "HEAD", "--", path],
                          cwd=REPO_ROOT).returncode != 0:  # fmt: skip
            raise SystemExit(f"{path} tiene cambios sin commit: el preregistro no se toca")
    return subprocess.run(["git", "log", "-1", "--format=%H", "--", PREREG_PATH], cwd=REPO_ROOT,
                          check=True, capture_output=True, text=True).stdout.strip()  # fmt: skip


def s_outside(rets: pd.DataFrame, a: str, b: str, steps: list[np.ndarray], h: int) -> np.ndarray:
    """S con la historia FUERA de [a, b]: el peor de los tramos anterior y posterior (sin ventanas
    que crucen el hueco)."""
    idx = pd.DatetimeIndex(rets.index)
    before = rets[idx < pd.Timestamp(a)].to_numpy()
    after = rets[idx > pd.Timestamp(b) + pd.offsets.MonthEnd(0)].to_numpy()
    parts = [survival_table(x, steps, h) for x in (before, after) if len(x) > 0]
    return np.asarray(np.max(parts, axis=0))


def mcnemar(base_breach: np.ndarray, rule_breach: np.ndarray) -> tuple[int, int, float]:
    """(salvadas por la regla, perdidas por la regla, p unilateral exacto)."""
    b = int((base_breach & ~rule_breach).sum())
    c = int((rule_breach & ~base_breach).sum())
    p = float(stats.binom.sf(b - 1, b + c, 0.5)) if b + c else 1.0
    return b, c, p


def flipped(rets: pd.DataFrame) -> pd.DataFrame:
    """Diversificación fallida: bonos y oro con el signo cambiado en los meses en que cae la renta
    variable (se mueven con ella)."""
    out = rets.copy()
    down = out["rv"] < 0
    for c in ("bonos", "oro"):
        out.loc[down, c] = -out.loc[down, c].abs()
    return out


def engine_metrics(res: BacktestResult) -> dict[str, float]:
    twr = V.twr_series(res)
    years = (twr.index[-1] - twr.index[0]).days / 365.25
    return {"patrimonio_final": float(res.final_nav), "neto_tras_irpf": float(res.after_tax_value),
            "twr_anual": float(twr.iloc[-1] ** (1 / years) - 1), "caida_maxima": V.drawdown_of(twr),
            "costes": float(sum(res.costs_breakdown.values()))}  # fmt: skip


def main(smoke: bool) -> Path:
    if not smoke:
        require_clean_tree()
    sha = check_prereg()
    full = yaml.safe_load((config_dir() / "preregistro_1_5b.yaml").read_text(encoding="utf-8"))
    pr = full["revision_4"]
    pr15 = yaml.safe_load((config_dir() / "preregistro_1_5.yaml").read_text(encoding="utf-8"))
    pr14 = load_prereg(config_dir() / "preregistro_1_4.yaml")
    as_of = datetime.now(UTC)
    t0 = time.time()
    engine = sa.create_engine(os.environ["INVERSION_DATABASE_URL"])
    reader = SqlPitReader(engine, metadata)
    rule = pr["regla_supervivencia"]
    max_dd, h = float(rule["caida_maxima"]), int(rule["horizonte_meses"])
    max_change = float(rule["cambio_maximo_mes"])
    base = {"rv": 0.27, "es": 0.03, "bonos": 0.35, "oro": 0.15, "mon": 0.20}  # decisión 10
    steps = ladder(base, CLASSES, rule["escalera"]["renta_variable"],
                   rule["escalera"]["conservar_no_monetario"],
                   caps=rule["escalera"].get("topes_por_clase"))  # fmt: skip

    def tag(variant: str) -> str:
        """La regla cambia entre versiones del preregistro: cada versión es un ensayo distinto (el
        contador cuenta nombres de configuración distintos). Sin regla es siempre lo mismo."""
        return f"_v{full['version']}" if variant == "con_regla" else ""

    # --- Simulador (decide) ---------------------------------------------------------------------
    st = OP.build_state(engine, reader, as_of, pr14)
    rets = st.history.returns[list(CLASSES)]
    s_full = survival_table(rets.to_numpy(), steps, h)
    rv2 = pr14["revision_2"]["variante"]
    task0 = replace(OP.task_of(Variant("ibkr_fija", 500.0, "monetario"), pr14), name="decision10",
                    money=float(rv2["monetario"]),
                    min_liquidity=float(rv2["liquidez_minima_efectivo"]))  # fmt: skip
    mix, risk_spec, _ = specs(task0, st)
    if not np.allclose(mix.vector(), steps[0]):
        raise SystemExit(f"la escalera no parte de la decisión 10: {mix.vector()} ≠ {steps[0]}")

    def overlay(s: np.ndarray) -> SimLadder:
        return SimLadder(tuple(tuple(float(v) for v in w) for w in steps),
                         tuple(float(v) for v in s), max_dd, max_change)  # fmt: skip

    task1 = replace(task0, name="decision10_supervivencia", risk_overlay=overlay(s_full))
    with ProcessPoolExecutor(2, initializer=init, initargs=(st,)) as ex:
        (u0, hist0, w2_0), (u1, hist1, w2_1) = list(ex.map(OP._eval, [task0, task1]))
    central, s1 = float(pr14["prima_central"]), int(pr14["semillas"][0])
    n, months = int(pr14["trayectorias"]), int(pr14["meses"])
    limit = float(pr14.profiles[0].limit)

    def breaches(sample: str, block: str, ov: SimLadder | None) -> np.ndarray:
        hh, sh = st.subsamples[sample]
        spec = replace(risk_spec, risk_overlay=ov)
        res = R.simulate_mix(hh, st.annual[central], st.estr, mix, spec, block=block, n_paths=n,
                             months=months, seed=s1, shapes=sh)  # fmt: skip
        assert res.daily_dd is not None
        return np.asarray(res.daily_dd < -limit)

    b0 = breaches("completa", "12-24", None)
    b1 = breaches("completa", "12-24", overlay(s_full))
    saved, lost, p_mc = mcnemar(b0, b1)
    cv: dict[tuple[str, str], tuple[float, float]] = {}
    for half, (a, b) in pr14["mitades"].items():
        s_out = s_outside(rets, a, b, steps, h)
        for block in pr14["bloques"]:
            p0 = float(breaches(half, block, None).mean())
            p1 = float(breaches(half, block, overlay(s_out)).mean())
            cv[(half, block)] = (p0, p1)
    worst0, worst1 = max(u0.p.values()), max(u1.p.values())
    cost = 1 - u1.wealth[central] / u0.wealth[central]
    crisis_ok = {k: u1.stress[k] >= u0.stress[k] - 0.001 for k in u0.stress}
    conds = {
        "McNemar (p < 0,05)": p_mc < 0.05,
        "peor probabilidad no sube": worst1 <= worst0 + 1e-12,
        "validación cruzada (4 de 4)": all(p1 <= p0 + 1e-12 for p0, p1 in cv.values()),
        "coste ≤ 0,53 %": cost <= 0.0053 + 1e-12,
        "ninguna crisis peor": all(crisis_ok.values()),
    }
    adopted = all(conds.values())
    t_sim = time.time() - t0
    print(f"simulador listo en {t_sim:.0f} s; adoptada: {adopted}", flush=True)

    # --- Motor diario (información) -------------------------------------------------------------
    df, q, _weights, market, current, _switch = RF.load_data(engine, pr15)
    df = df[list(CLASSES)]
    d0, d1 = pr["motor_diario"]["periodo"]
    win = (date.fromisoformat(d0), date.fromisoformat(d1))
    gold_sym = pr["motor_diario"]["oro"]
    eng_ids = {**{k: current[k] for k in CLASSES},
               "oro": symbol_ids(engine, [gold_sym])[gold_sym]}  # fmt: skip
    daily = {ts.date(): row for ts, row in zip(pd.DatetimeIndex(df.index), df.to_numpy(),
                                                strict=True)}  # fmt: skip
    hist_idx = pd.DatetimeIndex(rets.index)
    s_by_month = {(p.year, p.month): survival_table(rets[hist_idx < p.start_time].to_numpy(),
                                                    steps, h)
                  for p in pd.period_range(win[0], win[1], freq="M")}  # fmt: skip
    tracker: Tracker | MlflowTracker
    if smoke:
        tracker = SinRegistro("prueba de humo del 1.5b")
    else:
        tracker = MlflowTracker(os.environ["MLFLOW_TRACKING_URI"], engine, FAMILY,
                                f"as_of={as_of.isoformat()}")  # fmt: skip
    eng: dict[str, tuple[BacktestResult, SurvivalWeights]] = {}
    for v in pr["motor_diario"]["variantes"]:
        strat = SurvivalWeights(CLASSES, eng_ids, steps, daily, s_by_month, max_dd, max_change,
                                act=v == "con_regla", name=f"moderado_{v}")  # fmt: skip
        res = V.engine_run(
            market, reader, eng_ids, Mix("moderado_decision10", base), tracker,
            fractional=True, limits=True, configuracion=f"supervivencia:{v}{tag(v)}@moderado",
            tariff="ibkr_fija", min_order=500.0, window=win, strategy=strat, min_liquidity=0.0,
        )  # fmt: skip
        eng[v] = (res, strat)

    # --- Vigilancia: modelo E del 1.5a ----------------------------------------------------------
    r = df.to_numpy()
    dates = pd.DatetimeIndex(df.index)
    w_vec = np.array(steps[0])
    own = q.own[list(CLASSES)].to_numpy() if q.own is not None else np.ones_like(r, dtype=bool)
    p15 = RF.params_of(pr15)
    rp, dp = pad_next_day(r, dates)
    fc = forecast_all(rp, np.tile(w_vec, (len(rp), 1)), dp, p15)
    basel = pr["vigilancia"][1]["degradado_basilea"]
    rp_ = replace(RuleParams.from_prereg(full, p15.fhs_window), kupiec_window=0,
                  basel_window=int(basel["ventana"]),
                  basel_red=int(basel["excepciones_99_minimas"]))  # fmt: skip
    ctx = Context(fc, r @ w_vec, own, {0.15: w_vec}, w_vec, rp_)
    starts = list(range(ctx.first_decision(), len(r), rp_.calib_every))
    with ProcessPoolExecutor(WORKERS, initializer=_init, initargs=(ctx,)) as ex:
        calib = list(ex.map(_calib, starts))
    today = decision_row(ctx, len(r) - 1, calib)
    rho = corr_from_cov(ewma_cov(r, float(pr15["ewma_lambda"])))[:, 0, CLASSES.index("bonos")]
    regime = sign_regime(rho)
    lvl = np.cumprod(1 + r @ w_vec)
    dd_today = float(1 - lvl[-1] / np.maximum.accumulate(lvl)[-1])
    s_now = s_by_month[max(s_by_month)]
    step_today = required_step(s_now, dd_today, max_dd)
    s_flip = float(worst_drawdown(flipped(rets).to_numpy(), steps[0], h))
    crises = full["informacion"][2]["crisis_historicas"]
    ret_full = pd.Series(r @ w_vec, index=dates)
    rule_log = eng["con_regla"][1].log
    crisis_rows = [
        (name, *drawdown_in(ret_full, a, b), sum(1 for e in rule_log if a <= e[0] <= b))
        for name, (a, b) in crises.items()
    ]

    # --- Registro -------------------------------------------------------------------------------
    trials = None
    if not smoke:
        assert isinstance(tracker, MlflowTracker)
        for name, u, hist, w2 in (("sin_regla", u0, hist0, w2_0), ("con_regla", u1, hist1, w2_1)):
            extra = ({"mcnemar_p": p_mc, "salvadas": float(saved), "perdidas": float(lost),
                      "coste": cost, "adoptada": float(adopted)}
                     if name == "con_regla" else {})  # fmt: skip
            tracker.record_series(
                configuracion=f"supervivencia_simulador:{name}{tag(name)}@moderado", variante=None,
                params={"variante": name, "preregistro_sha": sha,
                        "s_completa": str(np.round(s_full, 4))},
                metrics={"p_peor": max(u.p.values()), "patrimonio_neto_p50_semilla2": w2,
                         **{f"patrimonio_neto_p50_{pp:.3f}": x for pp, x in u.wealth.items()},
                         **{f"crisis_{i}": d for i, d in enumerate(u.stress.values())}, **extra},
                returns=pd.Series(hist, index=pd.DatetimeIndex(st.history.returns.index)),
                notes="simulador del 1.3/1.4 con la regla de supervivencia (revisión 4 del 1.5b)",
            )  # fmt: skip
        trials = count_trials(engine, FAMILY)
    elapsed = time.time() - t0
    out_dir = (Path(os.environ.get("SCRATCH", "/tmp")) if smoke
               else REPO_ROOT / "docs" / "calidad")  # fmt: skip
    out = out_dir / f"{as_of.date()}_limites_v{full['version']}{'_smoke' if smoke else ''}.md"
    out.write_text(render(locals()), encoding="utf-8")
    print(out)
    print("adoptada:", adopted, conds)
    print(f"tiempos: simulador {t_sim:.0f} s, total {elapsed:.0f} s")
    return out


def eur(x: float) -> str:
    return f"{x:,.0f} €".replace(",", ".")


def render(v: dict[str, Any]) -> str:
    L: list[str] = []
    a = L.append
    steps, s_full = v["steps"], v["s_full"]
    a(f"# Hito 1.5b: regla de supervivencia (revisión 4) — {v['as_of'].date()}")
    a("")
    if v["smoke"]:
        a("**PRUEBA (smoke): no registrada en MLflow, no cuenta.**")
        a("")
    a(f"Preregistro `{PREREG_PATH}` versión {v['full']['version']}, bloque `revision_4` "
      f"(commit `{v['sha'][:10]}`). "
      f"Tiempo: {v['elapsed'] / 60:.1f} min."
      + (f" Ensayos en `{FAMILY}`: {v['trials']}." if v["trials"] else ""))  # fmt: skip
    a("")
    a("## 1. Decisión")
    a("")
    verdict = ("Se adopta la regla de supervivencia" if v["adopted"]
               else "No se adopta: el sistema vigila y alerta")  # fmt: skip
    a(f"**{verdict}.** Condiciones preregistradas (hacen falta las cinco):")
    a("")
    for k, ok in v["conds"].items():
        a(f"- {'✔' if ok else '✘'} {k}")
    a("")
    a("| | Sin regla | Con regla |")
    a("|---|---|---|")
    c = v["central"]
    a(f"| Peor probabilidad de superar el −25 % (máximo del 1.3) | {pct(v['worst0'])} | "
      f"{pct(v['worst1'])} |")  # fmt: skip
    a(f"| Probabilidad, combinación central | {pct(v['b0'].mean())} | {pct(v['b1'].mean())} |")
    a(f"| Patrimonio mediano neto a 10 años (prima central) | {eur(v['u0'].wealth[c])} | "
      f"{eur(v['u1'].wealth[c])} (coste {pct(v['cost'])}) |")  # fmt: skip
    a(f"| Patrimonio mediano, semilla 2 | {eur(v['w2_0'])} | {eur(v['w2_1'])} |")
    a("")
    a(f"McNemar (combinación central, trayectorias emparejadas): la regla salva {v['saved']} "
      f"trayectorias que superaban el −25 % y hace caer {v['lost']} que no lo superaban; "
      f"p unilateral = {num(v['p_mc'], 4)}.")  # fmt: skip
    a("")
    a("**Validación cruzada** (tabla S calculada con la historia fuera de cada mitad):")
    a("")
    a("| Mitad | Bloque | Sin regla | Con regla |")
    a("|---|---|---|---|")
    for (half, block), (p0, p1) in v["cv"].items():
        a(f"| {half} | {block} | {pct(p0)} | {pct(p1)} |")
    a("")
    a("**Crisis del 1.3** (caída diaria máxima del TWR):")
    a("")
    a("| Escenario | Sin regla | Con regla |")
    a("|---|---|---|")
    for k in v["u0"].stress:
        a(f"| {k} | {pct(v['u0'].stress[k], 1)} | {pct(v['u1'].stress[k], 1)} |")
    a("")
    a("## 2. La escalera y su tabla S (historia completa 1972-2026)")
    a("")
    a("| Escalón | RV | Bonos | Oro | Monetario | S (peor caída en 36 meses) | "
      "Cabe hasta una caída del |")  # fmt: skip
    a("|---|---|---|---|---|---|---|")
    for i, (w, s) in enumerate(zip(steps, s_full, strict=True)):
        lim = 1 - 0.75 / (1 - s) if s < 0.25 else 0.0
        a(f"| {i} | {pct(w[0] + w[1], 0)} | {pct(w[2], 0)} | {pct(w[3], 0)} | {pct(w[4], 0)} | "
          f"{pct(s, 1)} | {pct(max(lim, 0.0), 1)} |")  # fmt: skip
    a("")
    a("La caída hasta la que cabe cada escalón sale de S ≤ 1 − 0,75 / (1 − caída).")
    a("")
    a("## 3. Motor diario 2010-10 a 2026-11 (información: una sola trayectoria)")
    a("")
    a("| Variante | Patrimonio final | Neto tras IRPF | TWR anual | Caída máxima | Costes | "
      "Sesiones por debajo del escalón 0 | Cambios de escalón |")  # fmt: skip
    a("|---|---|---|---|---|---|---|---|")
    for name, (res, strat) in v["eng"].items():
        m = engine_metrics(res)
        a(f"| {name} | {eur(m['patrimonio_final'])} | {eur(m['neto_tras_irpf'])} | "
          f"{pct(m['twr_anual'])} | {pct(m['caida_maxima'], 1)} | {eur(m['costes'])} | "
          f"{strat.days_reduced} | {len(strat.log)} |")  # fmt: skip
    a("")
    a("Oro 4GLD todo el periodo (8PSG no existe antes de 2020-03); caída medida sobre la "
      "cartera de referencia (declarado).")  # fmt: skip
    a("")
    a("| Crisis | Rentabilidad | Caída máx. | Cambios de escalón |")
    a("|---|---|---|---|")
    for name, cum, dd, acts in v["crisis_rows"]:
        a(f"| {name} | {pct(cum, 1)} | {pct(dd, 1)} | {acts} |")
    a("")
    a("## 4. Vigilancia hoy (modelo E del 1.5a: alerta, no decide)")
    a("")
    t = v["today"]
    a(f"- Caída desde el máximo: {pct(v['dd_today'])}; colchón "
      f"{pct(float(cushion(v['dd_today'], 0.25)))}; escalón requerido {v['step_today']} "
      f"(S {pct(v['s_now'][v['step_today']], 1)}).")  # fmt: skip
    a(f"- ES 97,5 % de mañana {pct(t['es'])}; probabilidad prevista de llegar al −25 % en "
      f"63 sesiones {pct(t['prob_0.15'])} (corrección c = {num(t['c'], 2)}).")  # fmt: skip
    a(f"- Modelo degradado (semáforo de Basilea, ≥ 10 excepciones al 99 % en 250 sesiones): "
      f"{'sí' if t['degradado'] else 'no'}; sesiones degradadas desde 2014: "
      f"{int(v['ctx'].degraded.sum())}.")  # fmt: skip
    a(f"- Correlación bonos-acciones (EWMA): {num(float(v['rho'][-1]), 2)}; régimen positivo hoy: "
      f"{'sí' if v['regime'][-1] else 'no'}.")  # fmt: skip
    a(f"- Diversificación fallida (bonos y oro caen con la renta variable): S del moderado "
      f"{pct(v['s_flip'], 1)} frente a {pct(s_full[0], 1)} con la historia real.")  # fmt: skip
    a("")
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    main("--smoke" in sys.argv)
