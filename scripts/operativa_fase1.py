"""Ensayos del hito 1.4: la forma de invertir de la mezcla moderada (config/preregistro_1_4.yaml).

Familia `fase1_operativa` (selección). 20 variantes (tarifa × umbral de compra × liquidez) con las
mismas trayectorias, las condiciones de riesgo del preregistro y la regla de elección de
`inversion.simulation.operativa`. Escribe docs/calidad/<fecha>_operativa.md.
"""

# ruff: noqa: E402
from __future__ import annotations

import os

for _v in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(_v, "1")

import subprocess
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import sqlalchemy as sa

from inversion.backtest.config import load_costs
from inversion.backtest.data import load_market, symbol_ids
from inversion.backtest.results import require_clean_tree
from inversion.core.config import REPO_ROOT, config_dir
from inversion.db.schema import metadata
from inversion.pit.api import SqlPitReader
from inversion.simulation import run as R
from inversion.simulation import validate as V
from inversion.simulation.allocation import (
    _STATE,
    State,
    Task,
    evaluate,
    init,
    specs,
    wealth_median,
)
from inversion.simulation.daily import build_shapes, daily_sources
from inversion.simulation.inputs import CLASSES, Expectations, latest_rates, load_history
from inversion.simulation.operativa import TariffChoice, Variant, choose, variants
from inversion.simulation.policy import CashRule
from inversion.simulation.selection import Prereg, UnitEval, load_prereg
from inversion.validation import overfit
from inversion.validation.tracking import MlflowTracker, count_trials

FAMILY = "fase1_operativa"
PREREG_PATH = "config/preregistro_1_4.yaml"
WORKERS = 10
Sens = dict[str, tuple[float, float, float]]  # supuesto → (elegida, actual, mejora)


def check_prereg() -> str:
    subprocess.run(["git", "ls-files", "--error-unmatch", PREREG_PATH], cwd=REPO_ROOT,
                   check=True, capture_output=True)  # fmt: skip
    if subprocess.run(["git", "diff", "--quiet", "HEAD", "--", PREREG_PATH],
                      cwd=REPO_ROOT).returncode != 0:  # fmt: skip
        raise SystemExit(
            f"{PREREG_PATH} tiene cambios sin commit: el preregistro no se puede tocar"
        )
    return subprocess.run(["git", "log", "-1", "--format=%H", "--", PREREG_PATH], cwd=REPO_ROOT,
                          check=True, capture_output=True, text=True).stdout.strip()  # fmt: skip


def pct(x: float, d: int = 2) -> str:
    return f"{x * 100:+.{d}f} %".replace(".", ",")


def num(x: float, d: int = 2) -> str:
    return f"{x:.{d}f}".replace(".", ",")


def eur(x: float) -> str:
    return f"{x:,.0f} €".replace(",", ".")


def build_state(engine: sa.Engine, reader: SqlPitReader, as_of: datetime, pr: Prereg) -> State:
    history = load_history(engine, reader, as_of)
    estr, bond = latest_rates(reader, as_of)
    symbols: dict[str, str] = pr["instrumentos"]
    ids = symbol_ids(engine, list(symbols.values()))
    cls = {k: ids[s] for k, s in symbols.items()}
    market = load_market(engine, list(cls.values()), date(2007, 1, 1), V.END)
    months = pd.DatetimeIndex(history.returns.index)
    shapes = build_shapes(
        months, daily_sources(reader, as_of, market, {k: cls[k] for k in ("rv", "bonos", "oro")})
    )
    recent = market.sessions(date(V.END.year - 1, V.END.month, 1), V.END)
    hs = V.half_spreads(load_costs(), market, cls, recent)
    subs = {k: R.subset(history, shapes, a, b)
            for k, (a, b) in {**pr["submuestras"], **pr["mitades"]}.items()}  # fmt: skip
    subsamples = {k: (h, s) for k, (h, s) in subs.items() if s is not None}
    annual = {p: Expectations(estr, bond, p).annual(history.drag) for p in pr["primas"]}
    return State(pr, history, shapes, subsamples, annual, estr, hs, as_of.year)


def task_of(v: Variant, pr: Prereg) -> Task:
    w = pr["mezcla"]
    weights = (float(w[0]), float(w[1]), float(w[2]), float(w[3]))
    money = float(pr["monetario_en_liquidez"]) if v.liquidity == "monetario" else 0.0
    return Task(v.name, weights, pr.profiles[0], es_share=float(pr["espana_en_rv"]),
                tariff=v.tariff, min_order=v.min_order, money=money)  # fmt: skip


def _eval(task: Task) -> tuple[UnitEval, np.ndarray, float]:
    """Evaluación del 1.3 más el patrimonio con la segunda semilla (prima central)."""
    u, hist = evaluate(task)
    pr = _STATE["s"].pr
    return u, hist, wealth_median(task, pr["prima_central"], pr["semillas"][1])


def sensitivities(
    st: State, pr: Prereg, choice: TariffChoice, by_name: dict[str, Task]
) -> dict[str, tuple[float, float, float]]:
    """Mejora de la elegida frente a la actual de su tarifa con cada supuesto no verificado."""
    central, s1 = pr["prima_central"], pr["semillas"][0]
    chosen, current = by_name[choice.chosen], by_name[choice.current]
    sens = pr["sensibilidades"]
    cases: dict[str, dict[str, Any]] = {}
    if choice.tariff == "ibkr_escalonada":
        for fee in sens["tasa_escalonada_eur"]:
            cases[f"tasa escalonada {num(fee)} €"] = {"commission_fee": fee}
    if sens.get("intereses_sin_prorrata"):
        ci = load_costs().interes_liquidez
        cases["intereses sin prorrata"] = {
            "cash_rule": CashRule(ci.umbral_eur, 1e-9, ci.diferencial)
        }
    if sens.get("spread_oro_x2"):
        hs = np.array([st.half_spread_bp.get(k, 0.0) * (2 if k == "oro" else 1) for k in CLASSES])
        cases["spread del oro × 2"] = {"half_spread_bp": hs}
    out = {}
    for name, kw in cases.items():
        a = _wealth_kw(st, chosen, central, s1, kw)
        b = _wealth_kw(st, current, central, s1, kw)
        out[name] = (a, b, a / b - 1)
    return out


def _wealth_kw(st: State, task: Task, prem: float, seed: int, kw: dict[str, Any]) -> float:
    mix, _, spec = specs(task, st)
    spec = replace(spec, **kw)
    res = R.simulate_mix(st.history, st.annual[prem], st.estr, mix, spec, block="12-24",
                         n_paths=st.pr["trayectorias"], months=st.pr["meses"],
                         seed=seed)  # fmt: skip
    return float(np.median(res.final_net))


def deflate(names: list[str], hists: list[np.ndarray], cash: np.ndarray) -> dict[str, Any]:
    r = np.column_stack([h - cash for h in hists])
    srs = np.array([overfit.sharpe(r[:, i]) for i in range(r.shape[1])])
    b = int(np.argmax(srs))
    eff = overfit.effective_trials(r)
    raw_var = float(np.var(srs, ddof=1))
    eff_var = overfit.cluster_sharpe_variance(r, eff.labels) if eff.n > 1 else raw_var
    return {"mejor": names[b], "sharpe": float(srs[b]), "n_bruto": r.shape[1],
            "n_efectivo": eff.n, "psr": overfit.probabilistic_sharpe(r[:, b]),
            "dsr_bruto": overfit.deflated_sharpe(r[:, b], r.shape[1], raw_var),
            "dsr_efectivo": overfit.deflated_sharpe(r[:, b], eff.n, eff_var)}  # fmt: skip


def main() -> Path:
    require_clean_tree()
    sha = check_prereg()
    pr = load_prereg(config_dir() / "preregistro_1_4.yaml")
    as_of = datetime.now(UTC)
    engine = sa.create_engine(os.environ["INVERSION_DATABASE_URL"])
    reader = SqlPitReader(engine, metadata)
    tracker = MlflowTracker(os.environ["MLFLOW_TRACKING_URI"], engine, FAMILY,
                            f"as_of={as_of.isoformat(timespec='seconds')}")  # fmt: skip
    st = build_state(engine, reader, as_of, pr)
    vs = variants(pr)
    tasks = [task_of(v, pr) for v in vs]
    t0 = time.time()
    with ProcessPoolExecutor(max_workers=WORKERS, initializer=init, initargs=(st,)) as ex:
        results = list(ex.map(_eval, tasks))
    elapsed = time.time() - t0
    months = pd.DatetimeIndex(st.history.returns.index)
    for v, (u, hist, w2) in zip(vs, results, strict=True):
        tracker.record_series(
            configuracion=f"{v.name}@moderado",
            variante=None,
            params={"tarifa": v.tariff, "umbral_compra_eur": v.min_order,
                    "liquidez": v.liquidity, "preregistro_sha": sha},
            metrics={**{f"p_{s}_{b}_{p:.3f}_{seed}": x for (s, b, p, seed), x in u.p.items()},
                     **{f"patrimonio_neto_p50_{p:.3f}": x for p, x in u.wealth.items()},
                     **{f"crisis_{i}": x for i, x in enumerate(u.stress.values())},
                     "patrimonio_neto_p50_semilla2": w2, **u.extra},
            returns=pd.Series(hist, index=months),
            notes="serie = historia real 1972-2026 con la política del titular (sin desmediar)",
        )  # fmt: skip
    evals = {v: r[0] for v, r in zip(vs, results, strict=True)}
    seed2 = {v: r[2] for v, r in zip(vs, results, strict=True)}
    limit = pr.profiles[0].limit
    choices = choose(evals, seed2, limit, pr)
    init(st)
    by_name = {t.name: t for t in tasks}
    sens = {t: sensitivities(st, pr, c, by_name) for t, c in choices.items()}
    defl = deflate([v.name for v in vs], [r[1] for r in results],
                   st.history.cash_rate.to_numpy() / 12)  # fmt: skip
    trials = count_trials(engine, FAMILY)
    out = REPO_ROOT / "docs" / "calidad" / f"{as_of.date()}_operativa.md"
    out.write_text(render(as_of, pr, sha, st, vs, evals, seed2, choices, sens, defl, trials,
                          elapsed))  # fmt: skip
    print(out)
    for t, c in choices.items():
        print(t, "→", c.chosen)
    return out


def render(as_of: datetime, pr: Prereg, sha: str, st: State, vs: list[Variant],
           evals: dict[Variant, UnitEval], seed2: dict[Variant, float],
           choices: dict[str, TariffChoice], sens: dict[str, Sens], defl: dict[str, Any],
           trials: int, elapsed: float) -> str:  # fmt: skip
    central = pr["prima_central"]
    lines = [
        f"# Forma de invertir de la mezcla moderada (hito 1.4) — {as_of.date()}",
        "",
        f"Generado por `scripts/operativa_fase1.py` (familia `{FAMILY}`, {trials} ensayos "
        f"registrados) con `config/preregistro_1_4.yaml` (commit {sha[:7]}). Mezcla 30 / 35 / 15 "
        f"/ 20 (España, el 10 % de la renta variable), {pr['trayectorias']} trayectorias de "
        f"{pr['meses']} meses, €STR {num(st.estr * 100)} %. Umbral de adopción: "
        f"{num(pr['umbral_adopcion'] * 100)} % del patrimonio (validado). {elapsed / 60:.0f} min.",
        "",
        "## Elección",
        "",
    ]
    for t, c in choices.items():
        lines.append(f"- **{t}:** {'se queda la opción actual' if c.chosen == c.current else ''}"
                     f" `{c.chosen}`.")  # fmt: skip
    fija, esc = choices["ibkr_fija"], choices["ibkr_escalonada"]
    by = {v.name: evals[v] for v in vs}
    gain = {p: by[esc.chosen].wealth[p] / by[fija.chosen].wealth[p] - 1 for p in pr["primas"]}
    lines += [
        "",
        "**Tarifa (decisión del titular):** la elegida con la escalonada frente a la elegida con "
        "la fija: "
        + ", ".join(f"prima {num(p * 100, 1)} %: {pct(g)}" for p, g in gain.items())
        + (
            ". Supera el umbral en las tres primas."
            if min(gain.values()) >= pr["umbral_adopcion"]
            else ". No supera el umbral en las tres primas."
        )
        + " Las tasas de bolsa de la escalonada (0,20 € por orden) no están verificadas.",
        "",
        "## Las 20 variantes",
        "",
        "Patrimonio mediano neto de IRPF latente (prima central, semilla 1) y mejora frente a la "
        "opción actual de su tarifa en cada prima y con la semilla 2. P = peor probabilidad de "
        "superar el −25 % (submuestra × bloque × prima × semilla).",
        "",
        "| Variante | Patrimonio | Prima 2 % | Prima 3,5 % | Prima 5 % | Semilla 2 | P | Peor "
        "crisis real | Sintético | Costes p50 | IRPF p50 | Resultado |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for v in vs:
        u, c = evals[v], choices[v.tariff]
        real = min(dd for n, dd in u.stress.items() if not n.startswith("sintético"))
        syn = min(dd for n, dd in u.stress.items() if n.startswith("sintético"))
        b = c.beats[v.name]
        verdict = ("**elegida**" if v.name == c.chosen else
                   "actual" if v.name == c.current else c.rejected.get(v.name, ""))  # fmt: skip
        lines.append(
            f"| {v.name} | {eur(u.wealth[central])} | {pct(b[0.02])} | {pct(b[0.035])} | "
            f"{pct(b[0.05])} | {pct(c.seed2[v.name])} | {num(max(u.p.values()) * 100, 1)} % | "
            f"{num(real * 100, 1)} % | {num(syn * 100, 1)} % | {eur(u.extra['costes_p50'])} | "
            f"{eur(u.extra['irpf_p50'])} | {verdict} |"
        )
    lines += ["", "## Sensibilidades de lo no verificado (prima central)", ""]
    lines += ["| Tarifa | Supuesto | Elegida | Actual | Mejora |", "|---|---|---|---|---|"]
    for t, cases in sens.items():
        for name, (wa, wb, g) in cases.items():
            lines.append(f"| {t} | {name} | {eur(wa)} | {eur(wb)} | {pct(g)} |")
    lines += [
        "",
        "## Sobreajuste",
        "",
        f"Serie histórica real 1972-2026 de las 20 variantes (exceso sobre la liquidez): mejor "
        f"Sharpe {defl['sharpe']:.3f} ({defl['mejor']}); ensayos {defl['n_bruto']} "
        f"(efectivos {defl['n_efectivo']}); PSR {defl['psr']:.3f}; DSR {defl['dsr_bruto']:.3f} "
        f"(con ensayos efectivos {defl['dsr_efectivo']:.3f}). La elección no usa el Sharpe: se "
        f"publica para el registro de la familia.",
        "",
        "## Notas",
        "",
        f"- El simulador sobrestima el efecto del umbral de compra en unos "
        f"{num(pr['sesgo_umbral_compra'] * 100)} pp (validación con ventanas); el umbral de "
        f"adopción lo cubre.",
        "",
    ]
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    main()
