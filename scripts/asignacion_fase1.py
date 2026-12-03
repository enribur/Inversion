"""Elección de la asignación estratégica de los tres perfiles (hito 1.3).

Familia `fase1_asignacion`. Aplica el preregistro `config/preregistro_fase1.yaml`
(docs/plan_hito_1_3.md, revisión 2) y se niega a ejecutar si el preregistro no está en git o hay
cambios sin commit. Escribe docs/calidad/<fecha>_asignacion.md.
"""

# ruff: noqa: E402  (los hilos se fijan antes de importar numpy)
from __future__ import annotations

import os

for _var in (
    "OMP_NUM_THREADS",
    "OPENBLAS_NUM_THREADS",
    "MKL_NUM_THREADS",
    "VECLIB_MAXIMUM_THREADS",
):
    os.environ.setdefault(_var, "1")  # un hilo por proceso: el paralelismo es entre mezclas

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
from inversion.core.config import REPO_ROOT
from inversion.db.schema import metadata
from inversion.pit.api import SqlPitReader
from inversion.simulation import run as R
from inversion.simulation import validate as V
from inversion.simulation.allocation import State, Task, evaluate, init, specs
from inversion.simulation.daily import build_shapes, daily_sources
from inversion.simulation.inputs import CLASSES, Expectations, latest_rates, load_history
from inversion.simulation.policy import tax_on
from inversion.simulation.selection import (
    PREREG,
    Selection,
    UnitEval,
    Versus,
    choose,
    grid,
    load_prereg,
    p_worst,
    risk_parity,
    select,
    versus_alternatives,
)
from inversion.validation import overfit
from inversion.validation.tracking import MlflowTracker, count_trials

FAMILY = "fase1_asignacion"
SYMBOLS = {"rv": "EUNL.XETRA", "es": "LYXIB.MC", "bonos": "SXRP.XETRA", "oro": "4GLD.XETRA"}
WORKERS = 10


def check_prereg() -> str:
    path = f"config/{PREREG}"
    subprocess.run(["git", "ls-files", "--error-unmatch", path], cwd=REPO_ROOT, check=True,
                   capture_output=True)  # fmt: skip
    diff = subprocess.run(["git", "diff", "--quiet", "HEAD", "--", path], cwd=REPO_ROOT)
    if diff.returncode != 0:
        raise SystemExit(f"{path} tiene cambios sin commit: el preregistro no se puede tocar")
    sha = subprocess.run(["git", "log", "-1", "--format=%H", "--", path], cwd=REPO_ROOT,
                         check=True, capture_output=True, text=True).stdout.strip()  # fmt: skip
    return sha


def pct(x: float, d: int = 1) -> str:
    return f"{x * 100:.{d}f} %".replace(".", ",")


def eur(x: float) -> str:
    return f"{x:,.0f} €".replace(",", ".")


def flat_metrics(u: UnitEval) -> dict[str, float]:
    out = {f"p_{s}_{b}_{prem:.3f}_{seed}": v for (s, b, prem, seed), v in u.p.items()}
    out |= {f"p_mitad_{h}_{b}": v for (h, b), v in u.halves.items()}
    out |= {f"patrimonio_neto_p50_{prem:.3f}": v for prem, v in u.wealth.items()}
    out |= {f"crisis_{i}": v for i, v in enumerate(u.stress.values())}
    return out | u.extra


def build_state(
    engine: sa.Engine, reader: SqlPitReader, as_of: datetime, pr: Any
) -> tuple[State, float, float, dict[str, float]]:
    """Estado común con los datos conocidos en `as_of`: (estado, €STR, bono a 5 años, spreads)."""
    history = load_history(engine, reader, as_of)
    estr, bond = latest_rates(reader, as_of)
    ids = symbol_ids(engine, list(SYMBOLS.values()))
    cls = {k: ids[s] for k, s in SYMBOLS.items()}
    market = load_market(engine, list(cls.values()), date(2007, 1, 1), V.END)
    months = pd.DatetimeIndex(history.returns.index)
    etf_shapes = {k: cls[k] for k in ("rv", "bonos", "oro")}
    shapes = build_shapes(months, daily_sources(reader, as_of, market, etf_shapes))
    recent = market.sessions(date(V.END.year - 1, V.END.month, 1), V.END)
    hs = V.half_spreads(load_costs(), market, cls, recent)
    subs = {k: R.subset(history, shapes, a, b) for k, (a, b) in
            {**pr["submuestras"], **pr["mitades"]}.items()}  # fmt: skip
    subsamples = {k: (h, s) for k, (h, s) in subs.items() if s is not None}
    annual = {p: Expectations(estr, bond, p).annual(history.drag) for p in pr["primas"]}
    return State(pr, history, shapes, subsamples, annual, estr, hs, as_of.year), estr, bond, hs


def main() -> Path:
    require_clean_tree()
    prereg_sha = check_prereg()
    pr = load_prereg()
    as_of = datetime.now(UTC)
    engine = sa.create_engine(os.environ["INVERSION_DATABASE_URL"])
    reader = SqlPitReader(engine, metadata)
    snapshot = f"as_of={as_of.isoformat(timespec='seconds')}"
    tracker = MlflowTracker(os.environ["MLFLOW_TRACKING_URI"], engine, FAMILY, snapshot)

    state, estr, bond, hs = build_state(engine, reader, as_of, pr)
    history, months = state.history, pd.DatetimeIndex(state.history.returns.index)

    # Tareas: rejilla por perfil, alternativas que compiten e informativas.
    vols = {k: float(history.returns[k].std() * np.sqrt(12)) for k in ("rv", "bonos", "oro")}
    caps, _ = R.outer_limits()
    rp = risk_parity(vols, {"bonos": float(caps[CLASSES.index("bonos")]),
                            "oro": float(caps[CLASSES.index("oro")])})  # fmt: skip
    W = tuple[float, float, float, float]
    alts: dict[str, W] = {}
    for n, w in pr["alternativas"].items():
        v = rp if w == "paridad" else w
        alts[n] = (float(v[0]), float(v[1]), float(v[2]), float(v[3]))
    tasks = []
    for prof in pr.profiles:
        tasks += [Task(n, w, prof) for n, w in grid(pr) if prof.in_band(w[0])]
        tasks += [Task(f"alt:{n}", w, prof, alternative=n) for n, w in alts.items()
                  if prof.in_band(w[0])]  # fmt: skip
        perm = pr["informativas"]["cartera permanente 25/25/25/25"]
        if prof.in_band(perm[0]):
            pw = (float(perm[0]), float(perm[1]), float(perm[2]), float(perm[3]))
            tasks.append(
                Task("info:cartera_permanente", pw, prof,
                     alternative="informativa: cartera permanente", caps=False)
            )  # fmt: skip
    print(f"{len(tasks)} evaluaciones con {WORKERS} procesos", flush=True)
    t0 = time.time()
    results: list[tuple[Task, UnitEval, np.ndarray]] = []
    with ProcessPoolExecutor(max_workers=WORKERS, initializer=init, initargs=(state,)) as ex:
        for i, (task, (u, hist)) in enumerate(zip(tasks, ex.map(evaluate, tasks), strict=True)):
            results.append((task, u, hist))
            if (i + 1) % 25 == 0:
                print(f"  {i + 1}/{len(tasks)} ({time.time() - t0:.0f} s)", flush=True)
    elapsed = time.time() - t0

    # Registro: un ensayo por (mezcla, perfil).
    for task, u, hist in results:
        tracker.record_series(
            configuracion=f"{u.name}@{u.profile}",
            variante=None if task.alternative is None else "alternativa",
            params={"pesos_rv_bonos_oro_liq": task.weights, "perfil": u.profile,
                    "preregistro_sha": prereg_sha, "alternativa": task.alternative or ""},
            metrics=flat_metrics(u),
            returns=pd.Series(hist, index=months),
            notes="serie = historia real 1972-2026 con la política del titular (sin desmediar)",
        )  # fmt: skip

    units = [u for _, u, _ in results]
    grid_units = [u for u in units if u.alternative is None]
    competing = [u for u in units if u.alternative in pr["alternativas"]]
    selections = {prof.name: select(units, prof, pr) for prof in pr.profiles}
    verdicts = {n: versus_alternatives(s, competing, pr) for n, s in selections.items()}

    # Sensibilidades de la adoptada de cada perfil.
    sens: dict[str, dict[str, Any]] = {}
    task_of = {(t.name, t.profile.name): t for t, _, _ in results}
    for name, v in verdicts.items():
        if v.adopted is None:
            continue
        u = v.adopted
        sens[name] = sensitivities(state, task_of[(u.name, name)], u, selections[name], grid_units)

    deflation = deflate(results, history)
    trials = count_trials(engine, FAMILY)
    out = REPO_ROOT / "docs" / "calidad" / f"{as_of.date().isoformat()}_asignacion.md"
    out.write_text(render(as_of, pr, prereg_sha, estr, bond, hs, selections, verdicts, sens,
                          units, deflation, trials, elapsed, len(tasks)))  # fmt: skip
    print(out)
    return out


def sensitivities(
    st: State, task: Task, u: UnitEval, sel: Selection, grid_units: list[UnitEval]
) -> dict[str, Any]:
    pr, prof = st.pr, task.profile
    s1, central = pr["semillas"][0], pr["prima_central"]
    n, months = pr["trayectorias"], pr["meses"]
    out: dict[str, Any] = {}

    def worst_p(t: Task, **kw: Any) -> float:
        mix, risk, _ = specs(t, st, **kw)
        ps = []
        for sample in pr["submuestras"]:
            h, sh = st.subsamples[sample]
            for block in pr["bloques"]:
                res = R.simulate_mix(h, st.annual[central], st.estr, mix, risk, block=block,
                                     n_paths=n, months=months, seed=s1, shapes=sh)  # fmt: skip
                assert res.daily_dd is not None
                ps.append(float((res.daily_dd < -prof.limit).mean()))
        return max(ps)

    for es in pr["sensibilidad_espana"]:
        t = replace(task, es_share=es)
        mix, risk, _ = specs(t, st)
        worst = min(s.drawdown for s in R.run_stress(st.history, mix, risk, R.ZERO_MARGIN,
                                                       st.estr, st.shapes))  # fmt: skip
        out[f"España {es * 100:.0f} %"] = (worst_p(t), worst)
    # Con la comisión mínima de 3 € también en el riesgo.
    mix, _, wealth_spec = specs(task, st)
    ps = []
    for sample in pr["submuestras"]:
        h, sh = st.subsamples[sample]
        for block in pr["bloques"]:
            res = R.simulate_mix(h, st.annual[central], st.estr, mix, wealth_spec, block=block,
                                 n_paths=n, months=months, seed=s1, shapes=sh)  # fmt: skip
            assert res.daily_dd is not None
            ps.append(float((res.daily_dd < -prof.limit).mean()))
    out["con comisión mínima"] = max(ps)
    # Elección sin el escenario sintético (información).
    _, _, no_syn = choose([g for g in grid_units if g.profile == prof.name], prof, pr, s1,
                          exclude_synthetic=True)  # fmt: skip
    out["sin sintético"] = no_syn.name if no_syn else "ninguna"
    out["P con margen fijo 1.2"] = u.extra.get("p_margen_fijo_1_2", float("nan"))
    out["P con caída mensual sin margen"] = u.extra.get("p_caida_mensual_sin_margen", float("nan"))
    # Fondo multiactivo (información): reequilibrio mensual, sin IRPF hasta vender, sin comisión.
    ter = pr["informativas"]["fondo_multiactivo"]["gastos_extra"]
    fmix, _, fspec = specs(task, st)
    fspec = replace(fspec, band=0.0, commission_rate=0.0, commission_min=0.0, taxes=False,
                    half_spread_bp=None, caps=None, group_caps=())  # fmt: skip
    res = R.simulate_mix(st.history, st.annual[central] - ter, st.estr, fmix, fspec,
                         block="12-24", n_paths=n, months=months, seed=s1)  # fmt: skip
    gains = np.maximum(res.nav[:, -1] - res.contributed[:, -1], 0.0)
    net = res.nav[:, -1] - tax_on(gains, R.base_spec(fmix, {}, st.tax_year).scale)
    out["fondo multiactivo: patrimonio neto p50"] = float(np.median(net))
    return out


def deflate(results: list[tuple[Task, UnitEval, np.ndarray]], history: Any) -> dict[str, Any]:
    """Deflated Sharpe y PBO de la rejilla sobre la serie histórica real, en exceso de liquidez."""
    cash = history.cash_rate.to_numpy() / 12
    names, cols = [], []
    for task, u, hist in results:
        if task.alternative is None:
            names.append(f"{u.name}@{u.profile}")
            cols.append(hist - cash)
    r = np.column_stack(cols)
    srs = np.array([overfit.sharpe(r[:, i]) for i in range(r.shape[1])])
    b = int(np.argmax(srs))
    eff = overfit.effective_trials(r)
    raw_var = float(np.var(srs, ddof=1))
    eff_var = overfit.cluster_sharpe_variance(r, eff.labels) if eff.n > 1 else raw_var
    return {
        "mejor": names[b], "sharpe": float(srs[b]), "n_bruto": r.shape[1], "n_efectivo": eff.n,
        "psr": overfit.probabilistic_sharpe(r[:, b]),
        "dsr_bruto": overfit.deflated_sharpe(r[:, b], r.shape[1], raw_var),
        "dsr_efectivo": overfit.deflated_sharpe(r[:, b], eff.n, eff_var),
        "pbo": overfit.pbo(r),
    }  # fmt: skip


def describe(u: UnitEval | None) -> str:
    if u is None:
        return "ninguna"
    rv, bonds, gold, cash = u.weights
    label = u.alternative or u.name
    return (f"{label} (renta variable {pct(rv, 0)}, bonos {pct(bonds, 0)}, oro {pct(gold, 0)}, "
            f"liquidez {pct(cash, 0)})")  # fmt: skip


def render(
    as_of: datetime, pr: Any, sha: str, estr: float, bond: float, hs: dict[str, float],
    selections: dict[str, Selection], verdicts: dict[str, Versus], sens: dict[str, dict[str, Any]],
    units: list[UnitEval], defl: dict[str, Any], trials: int, elapsed: float, n_tasks: int,
    preface: str = "",
) -> str:  # fmt: skip
    from inversion.simulation.selection import binding, synthetic_dd

    s1, central = pr["semillas"][0], pr["prima_central"]
    samples, blocks = list(pr["submuestras"]), pr["bloques"]
    L = [
        f"# Asignación estratégica de los tres perfiles (hito 1.3) — {as_of.date()}",
        "",
        f"Generado por `scripts/asignacion_fase1.py` con el preregistro `config/{PREREG}` "
        f"(commit {sha[:10]}), datos conocidos el {as_of.isoformat(timespec='seconds')}. Familia "
        f"`{FAMILY}`: {trials} configuraciones registradas. {n_tasks} evaluaciones en "
        f"{elapsed / 60:.0f} min.",
        "",
        "**Todo lo de este informe es una PREDICCIÓN** condicionada a las rentabilidades "
        f"declaradas (€STR {pct(estr, 2)}, bono a 5 años {pct(bond, 2)}, primas de la renta "
        "variable del 2 %, 3,5 % y 5 %), salvo las caídas en las crisis, que usan rentabilidades "
        "históricas con tu política.",
        "",
        *([preface, ""] if preface else []),
        "## 1. Resultado",
        "",
        "| Perfil | Límite | Elegida por la regla | Adoptada | Qué la limita |",
        "|---|---|---|---|---|",
    ]
    for name, sel in selections.items():
        v = verdicts[name]
        if sel.final is None:
            lim = "—"
        elif sel.reserve:
            syn = pct(synthetic_dd(sel.final))
            lim = (f"regla de reserva: la que menos pierde en el sintético "
                   f"({syn} frente a −{sel.profile.limit * 100:.0f} %)")  # fmt: skip
        else:
            lim = binding(sel.final, sel.profile.limit, pr, central, s1)
        L.append(f"| {name} | −{sel.profile.limit * 100:.0f} % | {describe(sel.final)} | "
                 f"{describe(v.adopted)} | {lim} |")  # fmt: skip
    for name, sel in selections.items():
        v = verdicts[name]
        L += ["", f"## 2. Perfil {name}", ""]
        L.append(
            "**Elección a cada prima:** "
            + "; ".join(
                f"{pct(p, 1)}: {u.name if u else 'ninguna'}" for p, u in sel.by_premium.items()
            )
            + "."
        )
        L.append(
            f"**Estable entre primas:** "
            f"{'—' if sel.final is None else ('sí' if sel.stable else 'no')}. "
            f"**Segunda semilla:** {sel.seed2.name if sel.seed2 else 'ninguna'}."
        )
        L.append("**Mitades:** " + "; ".join(
            f"{h}: {u.name if u else 'ninguna'} (comprobación cruzada "
            f"{'pasa' if sel.cross_ok.get(h) else 'falla'})" for h, u in sel.half_choice.items())
            + ".")  # fmt: skip
        for note in sel.notes:
            L.append(f"- {note}")
        L.append(f"- Frente a las alternativas: {v.reason}.")
        u = v.adopted
        if u is None:
            continue
        L += ["", "| Medida | Valor |", "|---|---|"]
        L.append(f"| Probabilidad de superar el límite (peor caso, prima central) | "
                 f"{pct(p_worst(u, central, s1, samples, blocks))} |")  # fmt: skip
        for (s, b, prem, seed), val in sorted(u.p.items()):
            if prem == central and seed == s1:
                L.append(f"| · {s}, bloques {b} | {pct(val)} |")
        for sc, dd in u.stress.items():
            L.append(f"| Crisis {sc} (caída diaria) | {pct(dd)} |")
        L.append(f"| Caída mediana en 10 años | {pct(u.extra['caida_p50'])} |")
        L.append(f"| Patrimonio a 10 años p5 / p50 / p95 (aportado 29.850 €) | "
                 f"{eur(u.extra['patrimonio_p5'])} / {eur(u.extra['patrimonio_p50'])} / "
                 f"{eur(u.extra['patrimonio_p95'])} |")  # fmt: skip
        L.append(f"| Patrimonio p50 real (inflación 2 %) | {eur(u.extra['patrimonio_real_p50'])} |")
        L.append(
            "| Patrimonio p50 tras IRPF latente, por prima | "
            + " / ".join(eur(u.wealth[p]) for p in pr["primas"])
            + " |"
        )
        for k, val in sens.get(name, {}).items():
            if isinstance(val, tuple):
                L.append(f"| Sensibilidad {k}: probabilidad / peor crisis | {pct(val[0])} / "
                         f"{pct(val[1])} |")  # fmt: skip
            elif isinstance(val, float):
                txt = eur(val) if "patrimonio" in k else pct(val)
                L.append(f"| Sensibilidad {k} | {txt} |")
            else:
                L.append(f"| Sensibilidad {k} | {val} |")
    L += ["", "## 3. Alternativas de control (prima central)", "",
          "| Perfil | Alternativa | Probabilidad (peor caso) | Peor crisis | Patrimonio neto p50 | "
          "¿Cumple? |", "|---|---|---|---|---|---|"]  # fmt: skip
    from inversion.simulation.selection import feasible

    profs = {p.name: p for p in pr.profiles}
    for u in units:
        if u.alternative is None:
            continue
        prof = profs[u.profile]
        ok = all(feasible(u, prof, pr, p, s1) for p in pr["primas"])
        pw_ = pct(p_worst(u, central, s1, samples, blocks))
        L.append(f"| {u.profile} | {u.alternative} | {pw_}"
                 f" | {pct(min(u.stress.values()))} | {eur(u.wealth[central])} | "
                 f"{'sí' if ok else 'no'} |")  # fmt: skip
    L += ["", "## 4. Registro y sobreajuste (informan, no deciden)", "",
          f"Serie histórica real de cada (mezcla, perfil) de la rejilla, en exceso de liquidez. "
          f"Mejor Sharpe: {defl['mejor']} ({defl['sharpe']:.3f} mensual). N bruto "
          f"{defl['n_bruto']}, N efectivo {defl['n_efectivo']}. PSR {defl['psr']:.3f}; "
          f"Deflated Sharpe con N bruto {defl['dsr_bruto']:.3f} y con N efectivo "
          f"{defl['dsr_efectivo']:.3f}; PBO "
          f"{'—' if defl['pbo'] is None else f'{defl['pbo']:.2f}'}.", "",
          "Con rentabilidades declaradas, la elección no busca el mejor Sharpe histórico sino el "
          "riesgo que cabe; estas cifras miden cuánto podría engañar la historia si se eligiera "
          "por ella.", "",
          "## 5. Notas", ""]  # fmt: skip
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    main()
