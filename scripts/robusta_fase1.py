"""Hito 1.5c: tabla S robusta por remuestreo frente a la v4 (config/preregistro_1_5c.yaml).

Uso:  uv run python scripts/robusta_fase1.py          (ejecución que cuenta, familia fase1_limites)
      uv run python scripts/robusta_fase1.py --smoke  (prueba sin registro: informe al scratchpad)
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path
from typing import Any

import integracion_fase1 as IF
import limites_fase1 as LF
import numpy as np
import operativa_fase1 as OP
import pandas as pd
import riesgo_fase1 as RF
import sqlalchemy as sa
import yaml

from inversion.backtest.results import require_clean_tree
from inversion.core.config import REPO_ROOT, config_dir
from inversion.db.schema import metadata
from inversion.pit.api import SqlPitReader
from inversion.risk.survival import robust_table, survival_table
from inversion.simulation import run as R
from inversion.simulation.allocation import init, specs
from inversion.simulation.inputs import CLASSES
from inversion.simulation.operativa import Variant
from inversion.simulation.policy import SimLadder
from inversion.simulation.selection import load_prereg
from inversion.validation.tracking import MlflowTracker, count_trials

PREREG = "config/preregistro_1_5c.yaml"
FAMILY = "fase1_limites"
CONFIG = "supervivencia_simulador:robusta_v1@moderado"
pct, num = RF.pct, RF.num
Table = Callable[[np.ndarray], np.ndarray]


def check_prereg() -> str:
    subprocess.run(["git", "ls-files", "--error-unmatch", PREREG], cwd=REPO_ROOT, check=True,
                   capture_output=True)  # fmt: skip
    if subprocess.run(["git", "diff", "--quiet", "HEAD", "--", PREREG], cwd=REPO_ROOT).returncode:
        raise SystemExit(f"{PREREG} tiene cambios sin commit: el preregistro no se toca")
    return subprocess.run(["git", "log", "-1", "--format=%H", "--", PREREG], cwd=REPO_ROOT,
                          check=True, capture_output=True, text=True).stdout.strip()  # fmt: skip


def outside(rets: pd.DataFrame, a: str, b: str, table: Table) -> np.ndarray:
    """Tabla con la historia FUERA de [a, b]: la peor de los tramos anterior y posterior."""
    idx = pd.DatetimeIndex(rets.index)
    before = rets[idx < pd.Timestamp(a)].to_numpy()
    after = rets[idx > pd.Timestamp(b) + pd.offsets.MonthEnd(0)].to_numpy()
    return np.asarray(np.max([table(x) for x in (before, after) if len(x) > 0], axis=0))


def main(smoke: bool) -> Path:
    if not smoke:
        require_clean_tree()
    sha = check_prereg()
    pr = yaml.safe_load((config_dir() / "preregistro_1_5c.yaml").read_text(encoding="utf-8"))
    system = yaml.safe_load((config_dir() / "sistema_fase1.yaml").read_text(encoding="utf-8"))
    pr14 = load_prereg(config_dir() / "preregistro_1_4.yaml")
    t0 = time.time()
    engine = sa.create_engine(os.environ["INVERSION_DATABASE_URL"])
    reader = SqlPitReader(engine, metadata)
    as_of = IF.source_as_of(engine)
    rule = system["riesgo"]["regla_supervivencia"]
    max_dd, h = float(system["riesgo"]["caida_maxima"]), int(rule["horizonte_meses"])
    cap = float(rule["cambio_maximo_mes"])
    base = {k: float(v) for k, v in system["mezcla"].items()}
    tr = pr["tabla_robusta"]
    blk = (int(tr["bloques_meses"][0]), int(tr["bloques_meses"][1]))

    st = OP.build_state(engine, reader, as_of, pr14)
    rets = st.history.returns[list(CLASSES)]
    steps = IF.system_ladder(system, base)
    tables: dict[str, Table] = {
        "v4": lambda x: survival_table(x, steps, h),
        "robusta": lambda x: robust_table(
            x, steps, h, int(tr["replicas"]), blk, int(tr["semilla"]), float(tr["cuantil"])
        ),
    }
    s_full = {k: f(rets.to_numpy()) for k, f in tables.items()}

    def ov(s: np.ndarray) -> SimLadder:
        return IF.overlay_of(steps, s, max_dd, cap)

    rv2 = pr14["revision_2"]["variante"]
    task0 = replace(OP.task_of(Variant("ibkr_fija", 500.0, "monetario"), pr14), name="sistema",
                    money=float(rv2["monetario"]),
                    min_liquidity=float(rv2["liquidez_minima_efectivo"]))  # fmt: skip
    tasks = {k: replace(task0, name=f"sistema_{k}", risk_overlay=ov(s)) for k, s in s_full.items()}
    with ProcessPoolExecutor(2, initializer=init, initargs=(st,)) as ex:
        evals = dict(zip(tasks, ex.map(OP._eval, tasks.values()), strict=True))
    u = {k: e[0] for k, e in evals.items()}
    central, s1 = float(pr14["prima_central"]), int(pr14["semillas"][0])
    n, months = int(pr14["trayectorias"]), int(pr14["meses"])
    rep = pr["reproduccion_v4"]
    worst = {k: max(x.p.values()) for k, x in u.items()}
    reproduced = (abs(worst["v4"] - float(rep["peor_probabilidad"])) <= 0.00005
                  and abs(u["v4"].wealth[central] - float(rep["patrimonio_mediano_prima_central"]))
                  <= 0.5)  # fmt: skip
    mix, risk_spec, wealth_spec = specs(task0, st)

    def breaches(hh: Any, sh: Any, block: str, o: SimLadder | None) -> np.ndarray:
        spec = replace(risk_spec, risk_overlay=o)
        res = R.simulate_mix(hh, st.annual[central], st.estr, mix, spec, block=block, n_paths=n,
                             months=months, seed=s1, shapes=sh)  # fmt: skip
        assert res.daily_dd is not None
        return np.asarray(res.daily_dd < -max_dd)

    # 1. Estrés de diversificación fallida (decide). Tablas con la historia REAL.
    hh, sh = st.subsamples["completa"]
    hf = replace(hh, returns=LF.flipped(hh.returns))
    stress: dict[str, dict[str, float]] = {}
    mc: tuple[int, int, float] = (0, 0, 1.0)
    for block in pr14["bloques"]:
        b = {k: breaches(hf, sh, block, ov(s)) for k, s in s_full.items()}
        stress[block] = {"sin_regla": float(breaches(hf, sh, block, None).mean()),
                         **{k: float(v.mean()) for k, v in b.items()}}  # fmt: skip
        if block == "12-24":
            mc = LF.mcnemar(b["v4"], b["robusta"])

    # 2. Caso normal: peor probabilidad y validación cruzada con la tabla fuera de cada mitad.
    cv: dict[tuple[str, str], dict[str, float]] = {}
    for half, (a, b_) in pr14["mitades"].items():
        s_out = {k: outside(rets, a, b_, f) for k, f in tables.items()}
        hh2, sh2 = st.subsamples[half]
        for block in pr14["bloques"]:
            cv[(half, block)] = {k: float(breaches(hh2, sh2, block, ov(s)).mean())
                                 for k, s in s_out.items()}  # fmt: skip

    # 3-4. Coste y encierro (patrimonio neto; trayectorias en que actúa, frente a sin regla).
    cond: dict[tuple[str, str], dict[str, float]] = {}
    for block in pr14["bloques"]:
        kw: dict[str, Any] = {"block": block, "n_paths": n, "months": months, "seed": s1}
        a0 = R.simulate_mix(st.history, st.annual[central], st.estr, mix, wealth_spec, **kw)
        for k, s in s_full.items():
            bb = R.simulate_mix(st.history, st.annual[central], st.estr, mix,
                                replace(wealth_spec, risk_overlay=ov(s)), **kw)  # fmt: skip
            assert bb.reduced_months is not None
            act = bb.reduced_months > 0
            gap = bb.final_net / a0.final_net - 1
            m = bb.reduced_months[act]
            cond[(block, k)] = {
                "frecuencia": float(act.mean()),
                "p50": float(np.median(gap[act])) if act.any() else 0.0,
                "p10": float(np.percentile(gap[act], 10)) if act.any() else 0.0,
                "meses_p50": float(np.median(m)) if act.any() else 0.0,
                "meses_p90": float(np.percentile(m, 90)) if act.any() else 0.0,
                "meses_max": float(m.max()) if act.any() else 0.0,
            }
    cost = 1 - u["robusta"].wealth[central] / u["v4"].wealth[central]
    ad = {k: x for d in pr["adopcion"] for k, x in d.items()}
    c_min = float(ad["coste"]["condicionado_p10_minimo"])
    extra = float(ad["encierro"]["meses_p90_maximo_extra"])
    blocks = list(pr14["bloques"])
    conds = {
        "estrés: McNemar (p < 0,05)": mc[2] < 0.05,
        "estrés: bloque 36 robusta ≤ v4": stress["36"]["robusta"] <= stress["36"]["v4"] + 1e-12,
        "peor probabilidad robusta ≤ v4": worst["robusta"] <= worst["v4"] + 1e-12,
        "validación cruzada (4 de 4)": all(d["robusta"] <= d["v4"] + 1e-12 for d in cv.values()),
        "coste mediano ≤ 0,53 %": cost <= float(ad["coste"]["patrimonio_mediano_maximo"]) + 1e-12,
        "coste condicionado p10 ≥ −3 %": all(cond[(b, "robusta")]["p10"] >= c_min for b in blocks),
        "encierro p90 ≤ v4 + 6 meses": all(
            cond[(b, "robusta")]["meses_p90"] <= cond[(b, "v4")]["meses_p90"] + extra
            for b in blocks
        ),
        "ninguna crisis peor (0,1 pp)": all(
            u["robusta"].stress[k] >= u["v4"].stress[k] - 0.001 for k in u["v4"].stress
        ),
    }
    adopted = all(conds.values())

    trials = None
    if not smoke:
        tracker = MlflowTracker(os.environ["MLFLOW_TRACKING_URI"], engine, FAMILY,
                                f"as_of={as_of.isoformat()}")  # fmt: skip
        ur, hist_r, w2_r = evals["robusta"]
        tracker.record_series(
            configuracion=CONFIG, variante=None,
            params={"variante": "robusta", "preregistro_sha": sha,
                    "s_completa": str(np.round(s_full["robusta"], 4))},
            metrics={"p_peor": worst["robusta"], "patrimonio_neto_p50_semilla2": w2_r,
                     **{f"patrimonio_neto_p50_{pp:.3f}": x for pp, x in ur.wealth.items()},
                     **{f"crisis_{i}": d for i, d in enumerate(ur.stress.values())},
                     "mcnemar_p_estres": mc[2], "salvadas_estres": float(mc[0]),
                     "perdidas_estres": float(mc[1]), "coste_vs_v4": cost,
                     "adoptada": float(adopted)},
            returns=pd.Series(hist_r, index=pd.DatetimeIndex(st.history.returns.index)),
            notes="simulador del 1.3/1.4 con la regla de supervivencia y tabla S robusta (1.5c)",
        )  # fmt: skip
        trials = count_trials(engine, FAMILY)
    elapsed = time.time() - t0
    out_dir = Path(os.environ.get("SCRATCH", "/tmp")) if smoke else REPO_ROOT / "docs" / "calidad"
    out = out_dir / f"{as_of.date()}_robusta{'_smoke' if smoke else ''}.md"
    out.write_text(render(locals()), encoding="utf-8")
    print(out)
    print("reproducida v4:", reproduced, "adoptada:", adopted, conds)
    return out


def render(v: dict[str, Any]) -> str:
    lines: list[str] = []
    a = lines.append
    u, central = v["u"], v["central"]
    a(f"# Hito 1.5c: tabla S robusta por remuestreo — {v['as_of'].date()}")
    a("")
    if v["smoke"]:
        a("**PRUEBA (smoke): no registrada, no cuenta.**")
        a("")
    a(f"Preregistro `{PREREG}` (commit `{v['sha'][:10]}`); datos `as_of={v['as_of'].isoformat()}` "
      f"(los del 1.5b v4). Tiempo: {v['elapsed'] / 60:.1f} min."
      + (f" Ensayos en `{FAMILY}`: {v['trials']}." if v["trials"] is not None else ""))  # fmt: skip
    a("")
    ok = "✔" if v["reproduced"] else "✘"
    a(
        f"{ok} Reproducción de la v4: peor probabilidad {pct(v['worst']['v4'])} y patrimonio "
        "mediano "
        f"{u['v4'].wealth[central]:,.0f} € (informe: 0,02 % y 35.432 €).".replace(",", ".")
    )
    a("")
    a("## Tablas S (peor caída en 36 meses por escalón)")
    a("")
    a("| Escalón | " + " | ".join(str(i) for i in range(len(v["steps"]))) + " |")
    a("|---|" + "---|" * len(v["steps"]))
    for k, s in v["s_full"].items():
        a(f"| {k} | " + " | ".join(num(x * 100, 1) for x in s) + " |")
    a("")
    verdict = ("**SE ADOPTA** la tabla robusta" if v["adopted"]
               else "**NO se adopta**: se mantiene la v4")  # fmt: skip
    a(f"## Veredicto: {verdict}")
    a("")
    for k, c in v["conds"].items():
        a(f"- {'✔' if c else '✘'} {k}")
    a("")
    a("## 1. Estrés de diversificación fallida (bonos y oro caen con la bolsa)")
    a("")
    a("| Bloque | Sin regla | v4 | Robusta |")
    a("|---|---|---|---|")
    for b, d in v["stress"].items():
        a(f"| {b} | {pct(d['sin_regla'])} | {pct(d['v4'])} | {pct(d['robusta'])} |")
    s_, l_, p_ = v["mc"]
    a("")
    a(
        f"McNemar (12-24): la robusta salva {s_} trayectorias que la v4 pierde y pierde {l_} "
        f"que la v4 salva; p = {p_:.2g}."
    )
    a("")
    a("## 2. Caso normal")
    a("")
    a(
        f"Peor probabilidad del 1.3: v4 {pct(v['worst']['v4'])}, robusta "
        f"{pct(v['worst']['robusta'])}."
    )
    a("")
    a("| Validación cruzada | v4 | Robusta |")
    a("|---|---|---|")
    for (half, b), d in v["cv"].items():
        a(f"| {half} · {b} | {pct(d['v4'])} | {pct(d['robusta'])} |")
    a("")
    a("## 3-4. Coste y encierro")
    a("")
    a(
        f"Patrimonio mediano neto (prima central): v4 {u['v4'].wealth[central]:,.0f} €, robusta "
        f"{u['robusta'].wealth[central]:,.0f} € (coste {pct(v['cost'])}).".replace(",", ".")
    )
    a("")
    a(
        "| Bloque · regla | Actúa en | Patrimonio vs sin regla p50 / p10 | Meses bajo el escalón 0 "
        "p50 / p90 / máx |"
    )
    a("|---|---|---|---|")
    for (b, k), d in v["cond"].items():
        a(
            f"| {b} · {k} | {pct(d['frecuencia'], 1)} | {pct(d['p50'], 1)} / {pct(d['p10'], 1)} | "
            f"{d['meses_p50']:.0f} / {d['meses_p90']:.0f} / {d['meses_max']:.0f} |"
        )
    a("")
    a("## 5. Crisis y sintético")
    a("")
    a("| Escenario | v4 | Robusta |")
    a("|---|---|---|")
    for k in u["v4"].stress:
        a(f"| {k} | {pct(u['v4'].stress[k], 1)} | {pct(u['robusta'].stress[k], 1)} |")
    a("")
    return "\n".join(lines)


if __name__ == "__main__":
    main("--smoke" in sys.argv)
