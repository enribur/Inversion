"""Hito 1.5a: backtest y elección del modelo de riesgo diario (config/preregistro_1_5.yaml).

Uso:  uv run python scripts/riesgo_fase1.py            (ejecución que cuenta: registra en MLflow)
      uv run python scripts/riesgo_fase1.py --smoke    (prueba: no registra, informe al scratchpad)
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import sqlalchemy as sa
import yaml

from inversion.backtest.data import load_market, symbol_ids
from inversion.backtest.market import Market
from inversion.backtest.results import require_clean_tree
from inversion.core.config import REPO_ROOT, config_dir
from inversion.risk.backtests import kupiec
from inversion.risk.data import Quality, portfolio_returns
from inversion.risk.evaluation import Choice, ModelEval, choose, evaluate
from inversion.risk.measures import (
    calibration,
    es_contributions,
    fhs_paths,
    liquidity_days,
    max_drawdown_paths,
    realized_drawdown,
)
from inversion.risk.models import MODELS, Forecasts, Params, forecast_all
from inversion.risk.stress import drawdown_in, hypothetical, reverse_stress
from inversion.validation.tracking import MlflowTracker, count_trials

PREREG_PATH = "config/preregistro_1_5.yaml"
FAMILY = "fase1_riesgo"
DD_LEVELS = (0.05, 0.10, 0.25)
DD_HORIZONS = (21, 63)
SHOCKS = {
    "Renta variable −20 %": {"rv": -0.20, "es": -0.20},
    "Renta variable −35 %": {"rv": -0.35, "es": -0.35},
    "Tipos +200 pb (bonos −10 %)": {"bonos": -0.10},
    "Oro −25 %": {"oro": -0.25},
    "Bonos y acciones a la vez (−20 % y −10 %)": {"rv": -0.20, "es": -0.20, "bonos": -0.10},
}


def check_prereg() -> str:
    subprocess.run(["git", "ls-files", "--error-unmatch", PREREG_PATH], cwd=REPO_ROOT,
                   check=True, capture_output=True)  # fmt: skip
    if subprocess.run(["git", "diff", "--quiet", "HEAD", "--", PREREG_PATH],
                      cwd=REPO_ROOT).returncode != 0:  # fmt: skip
        raise SystemExit(f"{PREREG_PATH} tiene cambios sin commit: el preregistro no se toca")
    return subprocess.run(["git", "log", "-1", "--format=%H", "--", PREREG_PATH], cwd=REPO_ROOT,
                          check=True, capture_output=True, text=True).stdout.strip()  # fmt: skip


def pct(x: float, d: int = 2) -> str:
    return f"{x * 100:.{d}f} %".replace(".", ",")


def num(x: float, d: int = 3) -> str:
    return f"{x:.{d}f}".replace(".", ",")


def params_of(pr: dict[str, Any], lam: float | None = None) -> Params:
    g, t, lw = pr["garch"], pr["t_student"], pr["ventana_lw"]
    return Params(lam=lam or float(pr["ewma_lambda"]), hs_window=int(pr["ventana_historica"]),
                  fhs_window=int(pr["ventana_fhs"]), lw_short=int(lw["corta"]),
                  lw_long=int(lw["larga"]), garch_max=int(g["ventana_max"]),
                  garch_min=int(g["ventana_min"]), t_min=int(t["ventana_min"]),
                  nu_min=float(t["nu_min"]))  # fmt: skip


def load_data(
    engine: sa.Engine, pr: dict[str, Any], quarantine: bool = False
) -> tuple[pd.DataFrame, Quality, dict[str, float], Market, dict[str, int], date]:
    cart = pr["cartera"]
    symbols = {k: v["instrumento"] for k, v in cart.items()}
    new_gold = cart["oro"]["desde_2020_04"]
    ids = symbol_ids(engine, [*symbols.values(), new_gold])
    cls = {k: ids[s] for k, s in symbols.items()}
    end = date.fromisoformat(str(pr["fin"]))
    market = load_market(engine, list(ids.values()), date(2007, 1, 1), end)
    cal_iid = cls["rv"]  # Xetra
    switch_day = min(d for d in market.bars[cal_iid] if d >= date(2020, 4, 1))
    df, q = portfolio_returns(market, cls, ("oro", ids[new_gold], switch_day), cal_iid,
                              date(2007, 1, 1), end, quarantine)  # fmt: skip
    weights = {k: float(v["peso"]) for k, v in cart.items()}
    current = {**cls, "oro": ids[new_gold]}
    return df, q, weights, market, current, switch_day


def fhs_family(fc: Forecasts, chosen: str | None) -> tuple[str, np.ndarray, np.ndarray]:
    """Residuos para las medidas por simulación: los del modelo elegido si es FHS-EWMA; si no,
    los del GJR-GARCH (declarado en el informe)."""
    if chosen == "D_fhs_ewma":
        return "FHS-EWMA", fc.z_ewma, fc.ewma_sd
    return "FHS-GJR-GARCH", fc.z_garch, fc.garch_sd


def ten_day(
    fc: Forecasts, z: np.ndarray, sd: np.ndarray, w: np.ndarray, ret_all: np.ndarray,
    win: int, n: int, rng: np.random.Generator,
) -> dict[str, float]:  # fmt: skip
    """VaR/ES a 10 sesiones por FHS en bloques sin solapar, frente a la pérdida real."""
    hits975, hits99, es_gap = [], [], []
    for t in range(fc.s0, len(ret_all) - 10, 10):
        paths = fhs_paths(z[t - win : t], sd[t], w, 10, n, rng)
        loss = -(np.prod(1 + paths, axis=1) - 1)
        v975, v99 = np.quantile(loss, 0.975), np.quantile(loss, 0.99)
        es = loss[loss >= v975].mean()
        real = -(np.prod(1 + ret_all[t : t + 10]) - 1)
        hits975.append(real > v975)
        hits99.append(real > v99)
        if real > v975:
            es_gap.append(real - es)
    h975, h99 = np.array(hits975), np.array(hits99)
    return {"bloques": float(len(h975)), "exc_975": float(h975.sum()),
            "esp_975": len(h975) * 0.025, "p_975": kupiec(h975, 0.025)[1],
            "exc_99": float(h99.sum()), "esp_99": len(h99) * 0.01, "p_99": kupiec(h99, 0.01)[1],
            "es_exceso_medio": float(np.mean(es_gap)) if es_gap else 0.0}  # fmt: skip


def drawdown_calibration(
    fc: Forecasts, z: np.ndarray, sd: np.ndarray, w: np.ndarray, ret_all: np.ndarray,
    win: int, n: int, rng: np.random.Generator,
) -> tuple[pd.DataFrame, dict[str, float]]:  # fmt: skip
    """Probabilidad prevista de caída desde el máximo (dada la caída actual) frente a la real,
    con un arranque cada 21 sesiones. Devuelve también la previsión del último día."""
    level = np.cumprod(1 + ret_all)
    peak = np.maximum.accumulate(level)
    rows = []

    def current_dd(t: int) -> float:  # caída al cierre de t−1 (solo pasado)
        return float(1 - level[t - 1] / peak[t - 1])

    hmax = max(DD_HORIZONS)
    for t in range(fc.s0, len(ret_all) - hmax, 21):
        cdd = current_dd(t)
        paths = fhs_paths(z[t - win : t], sd[t], w, hmax, n, rng)
        row: dict[str, float] = {"t": float(t), "caida_actual": cdd}
        for h in DD_HORIZONS:
            dd = max_drawdown_paths(paths[:, :h], cdd)
            real = realized_drawdown(ret_all[t : t + h], cdd)
            for x in DD_LEVELS:
                row[f"p_{x}_{h}"] = float((dd >= x).mean())
                row[f"y_{x}_{h}"] = float(real >= x)
        rows.append(row)
    df = pd.DataFrame(rows)
    t_last = len(ret_all) - 1
    paths = fhs_paths(z[t_last - win : t_last], sd[t_last], w, hmax, n, rng)
    cdd = current_dd(t_last)
    last = {"caida_actual": cdd}
    for h in DD_HORIZONS:
        dd = max_drawdown_paths(paths[:, :h], cdd)
        for x in DD_LEVELS:
            last[f"p_{x}_{h}"] = float((dd >= x).mean())
    return df, last


def halves(fc: Forecasts, pr: dict[str, Any]) -> dict[str, dict[str, ModelEval]]:
    n = len(fc.dates)
    out = {}
    for name, sl in (("primera", slice(0, n // 2)), ("segunda", slice(n // 2, n))):
        out[name] = {m: evaluate(m, fc.ret[sl], fc.by_model[m].iloc[sl], pr) for m in MODELS}
    return out


def crises(fc: Forecasts, pr: dict[str, Any]) -> dict[str, dict[str, Any]]:
    windows = next(i["crisis"] for i in pr["informacion"] if isinstance(i, dict) and "crisis" in i)
    ret = pd.Series(fc.ret, index=fc.dates)
    out: dict[str, dict[str, Any]] = {}
    for name, (a, b) in windows.items():
        mask = (fc.dates >= pd.Timestamp(a)) & (fc.dates <= pd.Timestamp(b))
        cum, dd = drawdown_in(ret, a, b)
        exc = {m: int((-fc.ret[mask] > fc.by_model[m]["var_0.99"].to_numpy()[mask]).sum())
               for m in MODELS}  # fmt: skip
        out[name] = {"dias": int(mask.sum()), "rentabilidad": cum, "caida": dd, "exc99": exc,
                     "esp99": mask.sum() * 0.01}  # fmt: skip
    return out


def liquidity(market: Market, current: dict[str, int], weights: dict[str, float],
              end: date) -> dict[str, dict[str, float]]:  # fmt: skip
    adv = {}
    for k, iid in current.items():
        days = sorted(d for d in market.bars[iid] if d <= end)[-250:]
        adv[k] = float(np.mean([market.bars[iid][d].close * market.bars[iid][d].volume
                                for d in days]))  # fmt: skip
    out = {"adv_eur": adv}
    for capital in (1_000.0, 100_000.0, 1_000_000.0):
        out[f"dias_{int(capital)}"] = liquidity_days({k: capital * w for k, w in weights.items()},
                                                     adv)  # fmt: skip
    return out


def main(smoke: bool) -> Path:
    if not smoke:
        require_clean_tree()
    sha = check_prereg()
    pr = yaml.safe_load((config_dir() / "preregistro_1_5.yaml").read_text(encoding="utf-8"))
    as_of = datetime.now(UTC)
    engine = sa.create_engine(os.environ["INVERSION_DATABASE_URL"])
    t0 = time.time()
    df, quality, weights, market, current, switch_day = load_data(engine, pr)
    classes = list(df.columns)
    w_vec = np.array([weights[c] for c in classes])
    r = df.to_numpy()
    w = np.tile(w_vec, (len(r), 1))
    dates = pd.DatetimeIndex(df.index)
    p = params_of(pr)
    fc = forecast_all(r, w, dates, p)
    evals = {m: evaluate(m, fc.ret, fc.by_model[m], pr) for m in MODELS}
    choice = choose(evals, fc.ret, fc.by_model, pr["orden_desempate"], pr)

    # Información (no decide).
    info: dict[str, Any] = {}
    # Sensibilidad añadida tras la prueba de humo (declarada): cierres en cuarentena (volumen 0).
    dq, qq, *_ = load_data(engine, pr, quarantine=True)
    rq = dq[classes].to_numpy()
    fcq = forecast_all(rq, np.tile(w_vec, (len(rq), 1)), pd.DatetimeIndex(dq.index), p)
    evq = {m: evaluate(m, fcq.ret, fcq.by_model[m], pr) for m in MODELS}
    info["cuarentena"] = (evq, choose(evq, fcq.ret, fcq.by_model, pr["orden_desempate"], pr), qq)
    info["mitades"] = halves(fc, pr)
    info["crisis"] = crises(fc, pr)
    fc97 = forecast_all(r, w, dates, params_of(pr, lam=0.97))
    info["ewma_097"] = evaluate("B_ewma_normal_097", fc97.ret, fc97.by_model["B_ewma_normal"], pr)
    per: dict[str, dict[str, ModelEval]] = {}
    gold_8psg: dict[str, ModelEval] = {}
    for j, c in enumerate(classes):
        one = np.ones((len(r), 1))
        fcj = forecast_all(r[:, [j]], one, dates, p)
        per[c] = {m: evaluate(m, fcj.ret, fcj.by_model[m], pr) for m in MODELS}
        if c == "oro":
            mask = fcj.dates >= pd.Timestamp(switch_day)
            gold_8psg = {m: evaluate(m, fcj.ret[mask], fcj.by_model[m].loc[mask], pr)
                         for m in MODELS}  # fmt: skip
    info["por_instrumento"], info["oro_8psg"] = per, gold_8psg
    sims = pr["simulaciones"]
    rng = np.random.default_rng(int(sims["semilla"]))
    fam, z, sd = fhs_family(fc, choice.chosen)
    info["familia_fhs"] = fam
    ret_all = (w * r).sum(axis=1)
    info["diez_dias"] = ten_day(fc, z, sd, w_vec, ret_all, p.fhs_window, int(sims["trayectorias"]),
                                rng)  # fmt: skip
    cal_df, last_dd = drawdown_calibration(fc, z, sd, w_vec, ret_all, p.fhs_window,
                                           int(sims["trayectorias"]), rng)  # fmt: skip
    info["calibracion"] = {
        (x, h): calibration(cal_df[f"p_{x}_{h}"], cal_df[f"y_{x}_{h}"].astype(bool),
                            [0, 0.01, 0.05, 0.1, 0.2, 0.5, 1.0])
        for x in DD_LEVELS for h in DD_HORIZONS
    }  # fmt: skip
    info["calibracion_n"] = len(cal_df)
    info["ultimo_dia"] = last_dd
    t_last = len(r) - 1
    scen = z[t_last - p.fhs_window : t_last] * sd[t_last]
    info["contribuciones"] = dict(zip(classes, es_contributions(scen, w_vec), strict=True))
    info["estres_hipotetico"] = hypothetical(weights, SHOCKS)
    info["estres_inverso"] = {
        "Renta variable sola": reverse_stress(weights, {"rv": -0.01, "es": -0.01}, -0.25),
        "Acciones y bonos (2:1)": reverse_stress(
            weights, {"rv": -0.01, "es": -0.01, "bonos": -0.005}, -0.25),
        "Todo a la vez (acciones, bonos y oro 2:1:1)": reverse_stress(
            weights, {"rv": -0.01, "es": -0.01, "bonos": -0.005, "oro": -0.005}, -0.25),
    }  # fmt: skip
    full = pd.Series(ret_all[1:], index=dates[1:])
    info["caida_maxima_total"] = drawdown_in(full, str(dates[1].date()), str(dates[-1].date()))
    info["liquidez"] = liquidity(market, current, weights, dates[-1].date())
    elapsed = time.time() - t0

    trials = None
    if not smoke:
        tracker = MlflowTracker(os.environ["MLFLOW_TRACKING_URI"], engine, FAMILY,
                                f"as_of={as_of.isoformat(timespec='seconds')}")  # fmt: skip
        series = pd.Series(fc.ret, index=fc.dates)
        extra = [
            ("B_ewma_normal_097", info["ewma_097"]),
            *((f"{m}_con_cuarentena", e) for m, e in info["cuarentena"][0].items()),
        ]
        for m, e in [*evals.items(), *extra]:
            tracker.record_series(
                configuracion=f"{m}@moderado", variante=None,
                params={"modelo": m, "preregistro_sha": sha, "muestra": f"{fc.dates[0].date()}"
                        f"..{fc.dates[-1].date()}", "informativo": m not in evals},
                metrics={**{f"p_{k}": v for k, v in e.pvalues.items()}, "fz0": e.fz0,
                         "z2": e.z2, "pasa": float(e.passes),
                         **{f"exc_{k}": float(v) for k, v in e.exceptions.items()}},
                returns=series,
                notes="serie = rentabilidad diaria de la cartera (común); el criterio es FZ0",
            )  # fmt: skip
        trials = count_trials(engine, FAMILY)
    out_dir = (Path(os.environ.get("SCRATCH", "/tmp")) if smoke
               else REPO_ROOT / "docs" / "calidad")  # fmt: skip
    out = out_dir / f"{as_of.date()}_riesgo{'_smoke' if smoke else ''}.md"
    out.write_text(render(as_of, pr, sha, fc, evals, choice, info, quality, classes, weights,
                          switch_day, trials, elapsed, smoke), encoding="utf-8")  # fmt: skip
    print(out)
    print("elegido:", choice.chosen, "| pasan:", choice.passing, "| MCS:", choice.mcs)
    return out


def _eval_row(m: str, e: ModelEval) -> str:
    pv = " | ".join(num(v) for v in e.pvalues.values())
    rej = ", ".join(k for k, v in e.rejected.items() if v) or "—"
    exc = f"{e.exceptions[0.975]} / {e.expected[0.975]:.0f}; {e.exceptions[0.99]} / " \
          f"{e.expected[0.99]:.0f}"  # fmt: skip
    return f"| {m} | {exc} | {pv} | {rej} | {'sí' if e.passes else 'no'} | {num(e.fz0, 4)} |"


def render(
    as_of: datetime, pr: dict[str, Any], sha: str, fc: Forecasts, evals: dict[str, ModelEval],
    choice: Choice, info: dict[str, Any], q: Quality, classes: list[str],
    weights: dict[str, float], switch_day: date, trials: int | None, elapsed: float, smoke: bool,
) -> str:  # fmt: skip
    L: list[str] = []
    a = L.append
    a(f"# Hito 1.5a: modelo de riesgo diario — {as_of.date()}")
    a("")
    if smoke:
        a("**PRUEBA (smoke): no registrada en MLflow, no cuenta.**")
        a("")
    a(f"Preregistro `{PREREG_PATH}` (commit `{sha[:10]}`), plan `docs/plan_hito_1_5.md` "
      f"(revisión 2). Tiempo: {elapsed / 60:.1f} min."
      + (f" Ensayos acumulados en la familia `{FAMILY}`: {trials}." if trials else ""))  # fmt: skip
    a("")
    a("## 1. Resultado")
    a("")
    if choice.chosen is None:
        a("**Ningún modelo pasa los cinco tests: la puerta 2 del hito no se supera.**")
    else:
        a(f"**Modelo elegido: `{choice.chosen}`.** Pasan los tests: "
          f"{', '.join(f'`{m}`' for m in choice.passing)}. Conjunto de confianza (90 %, FZ0): "
          f"{', '.join(f'`{m}`' for m in choice.mcs)}; dentro de él decide el orden "
          "preregistrado.")  # fmt: skip
    a("")
    a(f"Muestra común: {fc.dates[0].date()} a {fc.dates[-1].date()} ({len(fc.dates)} sesiones). "
      f"Cartera: " + ", ".join(f"{c} {pct(weights[c], 0)}" for c in classes)
      + f", reequilibrada cada día; oro 4GLD hasta {switch_day - pd.Timedelta(days=1)} y 8PSG "
      "desde " + str(switch_day) + ".")  # fmt: skip
    a("")
    a("**Declaraciones.** (1) La muestra común empieza más tarde de lo que el plan estimaba "
      "(2012-11): la regla preregistrada exige que todos los modelos tengan su ventana completa, "
      "y el FHS-GJR-GARCH necesita 500 días para la primera estimación y después 500 residuos; el "
      "paréntesis del preregistro («la más larga: 750») era una estimación equivocada, no la "
      "regla. (2) Antes de esta ejecución hubo una prueba de humo sin registro con el mismo "
      "código y preregistro; tras ella solo se añadieron la sensibilidad de la cuarentena, "
      "el desglose de calidad y el formato. Ningún parámetro ni regla de elección "
      "cambió.")  # fmt: skip
    a("")
    a("## 2. Tests de cada modelo (cartera principal)")
    a("")
    a("Excepciones reales / esperadas al 97,5 % y al 99 %. p-valores: Kupiec 97,5, CC 97,5, "
      "Kupiec 99, CC 99, McNeil-Frey (ES). Rechazos con Holm al 5 % sobre los cinco.")  # fmt: skip
    a("")
    a("| Modelo | Excepciones | p K97,5 | p CC97,5 | p K99 | p CC99 | p MF | Rechazados | Pasa "
      "| FZ0 media |")  # fmt: skip
    a("|---|---|---|---|---|---|---|---|---|---|")
    for m in MODELS:
        a(_eval_row(m, evals[m]))
    a("")
    if choice.mcs_pvalues:
        a("p-valores del conjunto de confianza: " + ", ".join(
            f"`{m}` {num(v)}" for m, v in choice.mcs_pvalues.items()) + ".")  # fmt: skip
        a("")
    a(
        "Información (no decide): Z2 de Acerbi-Székely (≈ −0,70 es el valor crítico al 5 %) y "
        "semáforo de Basilea por año (VaR 99 %, años con ≥ 200 sesiones)."
    )
    a("")
    a("| Modelo | Z2 | Años verdes / amarillos / rojos |")
    a("|---|---|---|")
    for m in MODELS:
        e = evals[m]
        zs = list(e.basel.values())
        a(f"| {m} | {num(e.z2, 2)} | {zs.count('verde')} / {zs.count('amarilla')} / "
          f"{zs.count('roja')} |")  # fmt: skip
    a("")
    nf = {k: v for k, v in fc.garch_failed.items() if v}
    a(f"Reestimaciones del GJR-GARCH sin convergencia (se mantuvieron los parámetros anteriores): "
      f"{nf or 'ninguna'}. Grados de libertad de la t (modelo C): de {num(fc.nu.min(), 1)} a "
      f"{num(fc.nu.max(), 1)}, último {num(fc.nu.iloc[-1], 1)}.")  # fmt: skip
    a("")
    a("## 3. Robustez (información)")
    a("")
    a("**Mitades de la muestra** (pasa / no pasa):")
    a("")
    a("| Modelo | " + " | ".join(info["mitades"]) + " |")
    a("|---|" + "---|" * len(info["mitades"]))
    for m in MODELS:
        a(f"| {m} | " + " | ".join("sí" if h[m].passes else "no" for h in info["mitades"].values())
          + " |")  # fmt: skip
    a("")
    a("**Crisis** (excepciones al 99 % reales / esperadas):")
    a("")
    a("| Crisis | Sesiones | Rentabilidad | Caída máx. | " + " | ".join(MODELS) + " |")
    a("|---|---|---|---|" + "---|" * len(MODELS))
    for name, c in info["crisis"].items():
        a(f"| {name} | {c['dias']} | {pct(c['rentabilidad'], 1)} | {pct(c['caida'], 1)} | "
          + " | ".join(f"{c['exc99'][m]} / {num(c['esp99'], 1)}" for m in MODELS)
          + " |")  # fmt: skip
    a("")
    e97 = info["ewma_097"]
    a(f"**EWMA con λ = 0,97** (normal): excepciones {e97.exceptions[0.975]} / "
      f"{e97.expected[0.975]:.0f} y {e97.exceptions[0.99]} / {e97.expected[0.99]:.0f}; "
      f"{'pasa' if e97.passes else 'no pasa'}; FZ0 {num(e97.fz0, 4)} (con 0,94: "
      f"{num(evals['B_ewma_normal'].fz0, 4)}).")  # fmt: skip
    a("")
    evq, chq, _ = info["cuarentena"]
    qdays = ", ".join(f"{c} {q.quarantine[c]} días" for c in classes if q.quarantine[c])
    a("**Sensibilidad: cierres de los días en cuarentena** (volumen 0, relleno del proveedor; el "
      "sistema no los usa porque no son negociación real; " + qdays
      + " en la muestra de datos). Añadida tras la prueba de humo; "
      "no decide:")  # fmt: skip
    a("")
    a("| Modelo | Excepciones 97,5 / 99 | Pasa | FZ0 media |")
    a("|---|---|---|---|")
    for m in MODELS:
        e = evq[m]
        a(f"| {m} | {e.exceptions[0.975]} / {e.exceptions[0.99]} | "
          f"{'sí' if e.passes else 'no'} | {num(e.fz0, 4)} |")  # fmt: skip
    a("")
    a(f"Con esos cierres el modelo elegido sería `{chq.chosen}` (pasan: "
      f"{', '.join(chq.passing) or 'ninguno'}).")  # fmt: skip
    a("")
    a("**Cada instrumento por separado** (pasa / no pasa los cinco tests):")
    a("")
    a("| Modelo | " + " | ".join(classes) + " | oro 8PSG desde " + str(switch_day) + " |")
    a("|---|" + "---|" * (len(classes) + 1))
    for m in MODELS:
        cells = ["sí" if info["por_instrumento"][c][m].passes else "no" for c in classes]
        g = info["oro_8psg"].get(m)
        cells.append("—" if g is None else ("sí" if g.passes else "no"))
        a(f"| {m} | " + " | ".join(cells) + " |")
    a("")
    a(
        "La cartera real del motor (deriva, aportaciones y umbral de 500 €) se evalúa en el 1.5b, "
        "donde el motor diario ya integra los límites; aquí se declara pendiente."
    )
    a("")
    a("## 4. Horizontes largos y probabilidad de caída (información)")
    a("")
    d = info["diez_dias"]
    a(f"Simulación con {info['familia_fhs']} (residuos conjuntos de los últimos "
      f"{pr['ventana_fhs']} días, volatilidad prevista constante en el horizonte: supuesto "
      f"declarado; {pr['simulaciones']['trayectorias']} trayectorias, semilla "
      f"{pr['simulaciones']['semilla']}).")  # fmt: skip
    a("")
    a(f"**VaR/ES a 10 sesiones** en {d['bloques']:.0f} bloques sin solapar: excepciones al 97,5 % "
      f"{d['exc_975']:.0f} / {d['esp_975']:.1f} (Kupiec p = {num(d['p_975'])}); al 99 % "
      f"{d['exc_99']:.0f} / {d['esp_99']:.1f} (p = {num(d['p_99'])}). Exceso medio de la pérdida "
      f"sobre el ES en las excepciones: {pct(d['es_exceso_medio'])}.")  # fmt: skip
    a("")
    a(f"**Calibración de la probabilidad de caída desde el máximo** ({info['calibracion_n']} "
      "arranques, uno cada 21 sesiones, solapados en 63; prevista media frente a frecuencia "
      "real y Brier):")  # fmt: skip
    a("")
    a("| Caída | Horizonte | Prevista media | Real | Brier |")
    a("|---|---|---|---|---|")
    for (x, h), cal in info["calibracion"].items():
        n = cal["n"].sum()
        prev = float((cal["prevista"] * cal["n"]).sum() / n)
        real = float((cal["observada"] * cal["n"]).sum() / n)
        a(f"| {pct(x, 0)} | {h} sesiones | {pct(prev)} | {pct(real)} | "
          f"{num(cal.attrs['brier'], 4)} |")  # fmt: skip
    a("")
    a(
        "Desde 2012 no hay ninguna caída del −25 %: esa probabilidad no se puede validar con esta "
        "muestra; se apoya en el simulador del 1.3 (1973-74, 2000-03, 2007-09). Declarado."
    )
    a("")
    last = info["ultimo_dia"]
    a(f"**Último día ({fc.dates[-1].date()})**: caída actual desde el máximo "
      f"{pct(last['caida_actual'])}. Probabilidad prevista de llegar a una caída de:")  # fmt: skip
    a("")
    a("| Caída | 21 sesiones | 63 sesiones |")
    a("|---|---|---|")
    for x in DD_LEVELS:
        a(f"| {pct(x, 0)} | {pct(last[f'p_{x}_21'])} | {pct(last[f'p_{x}_63'])} |")
    a("")
    ch = choice.chosen or "E_fhs_garch"
    lastf = fc.by_model[ch].iloc[-1]
    a(f"VaR y ES a un día del modelo `{ch}` para {fc.dates[-1].date()}: VaR 97,5 % "
      f"{pct(lastf['var_0.975'])}, VaR 99 % {pct(lastf['var_0.99'])}, ES 97,5 % "
      f"{pct(lastf['es_0.975'])}.")  # fmt: skip
    a("")
    a("## 5. Descomposición, estrés y liquidez (información)")
    a("")
    cs = info["contribuciones"]
    tot = sum(cs.values())
    a(f"**Contribuciones al ES 97,5 % (Euler, último día)**: total {pct(tot)}; "
      + ", ".join(f"{c} {pct(v)} ({pct(v / tot, 0)})" for c, v in cs.items()) + ".")  # fmt: skip
    a("")
    _cum, dd = info["caida_maxima_total"]
    a(f"**Estrés histórico**: caída máxima de la cartera en toda la muestra de rentabilidades "
      f"{pct(dd, 1)}; crisis en la tabla del §3.")  # fmt: skip
    a("")
    a("**Choques hipotéticos** (efecto inmediato en la cartera):")
    a("")
    for k, v in info["estres_hipotetico"].items():
        a(f"- {k}: {pct(v, 1)}")
    a("")
    a("**Estrés inverso**: choque necesario para llevar la cartera al −25 % de golpe:")
    a("")
    for k, v in info["estres_inverso"].items():
        a(f"- {k}: renta variable {pct(-v / 100, 0)}" if np.isfinite(v) else f"- {k}: imposible")
    a("")
    liq = info["liquidez"]
    a("**Liquidez** (días para deshacer cada posición negociando como mucho el 20 % del volumen "
      "medio diario en euros del último año):")  # fmt: skip
    a("")
    a("| Clase | Volumen medio diario | 1.000 € | 100.000 € | 1.000.000 € |")
    a("|---|---|---|---|---|")
    for c in classes:
        a(
            f"| {c} | {liq['adv_eur'][c]:,.0f} € | ".replace(",", ".")
            + " | ".join(num(liq[f"dias_{k}"][c], 3) for k in (1000, 100000, 1000000))
            + " |"
        )
    a("")
    a("## 6. Calidad de los datos")
    a("")
    for c in classes:
        a(f"- {c}: {q.missing[c]} sesiones sin cierre usable (rentabilidad 0 ese día; "
          f"{q.quarantine[c]} de ellas en cuarentena por volumen 0); "
          f"{q.stale[c]} días en rachas de ≥ 5 cierres idénticos; saltos > 15 %: "
          f"{', '.join(q.jumps[c]) or 'ninguno'}.")  # fmt: skip
    a("")
    a("LYXIB no tiene precios de agosto a noviembre de 2011 ni distribuciones antes de 2013 en "
      "EODHD (config/empalmes.yaml): entra en las ventanas de estimación iniciales; su peso es "
      "del 3 %.")  # fmt: skip
    a("")
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    main("--smoke" in sys.argv)
