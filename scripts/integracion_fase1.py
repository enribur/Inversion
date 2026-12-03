"""Hito 1.6: prueba de integración del sistema congelado (config/preregistro_1_6.yaml).

Uso:  uv run python scripts/integracion_fase1.py          (ejecución que cuenta, fase1_puerta)
      uv run python scripts/integracion_fase1.py --smoke  (prueba sin registro: informe al
                                                          scratchpad, 3 arranques del motor)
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

from inversion.backtest.config import load_costs
from inversion.backtest.data import symbol_ids
from inversion.backtest.results import require_clean_tree
from inversion.core.config import REPO_ROOT, config_dir
from inversion.db.schema import metadata, trial_ledger
from inversion.pit.api import SqlPitReader
from inversion.risk.overlay import SurvivalWeights
from inversion.risk.survival import ladder, monthly_tables, survival_table
from inversion.simulation import run as R
from inversion.simulation import validate as V
from inversion.simulation.allocation import Task, init, specs
from inversion.simulation.inputs import CLASSES
from inversion.simulation.operativa import Variant
from inversion.simulation.policy import SimLadder
from inversion.simulation.run import Mix
from inversion.simulation.selection import load_prereg
from inversion.validation.gate import data_fingerprint
from inversion.validation.tracking import MlflowTracker, SinRegistro, Tracker, count_trials

PREREG = "config/preregistro_1_6.yaml"
FAMILY = "fase1_puerta"
SOURCE_CONFIG = "supervivencia_simulador:con_regla_v4@moderado"
pct, num = RF.pct, RF.num


def check_prereg() -> str:
    for path in (PREREG, "config/sistema_fase1.yaml"):
        subprocess.run(["git", "ls-files", "--error-unmatch", path], cwd=REPO_ROOT, check=True,
                       capture_output=True)  # fmt: skip
        if subprocess.run(["git", "diff", "--quiet", "HEAD", "--", path],
                          cwd=REPO_ROOT).returncode != 0:  # fmt: skip
            raise SystemExit(f"{path} tiene cambios sin commit")
    return subprocess.run(["git", "log", "-1", "--format=%H", "--", PREREG], cwd=REPO_ROOT,
                          check=True, capture_output=True, text=True).stdout.strip()  # fmt: skip


def source_as_of(engine: sa.Engine) -> datetime:
    with engine.connect() as conn:
        snap = conn.execute(sa.select(trial_ledger.c.datos).where(
            trial_ledger.c.configuracion == SOURCE_CONFIG)).scalars().all()  # fmt: skip
    if len(set(snap)) != 1:
        raise SystemExit(f"se esperaba un único ensayo {SOURCE_CONFIG}: {snap}")
    return datetime.fromisoformat(snap[0].removeprefix("as_of="))


def system_ladder(system: dict[str, Any], base: dict[str, float]) -> list[np.ndarray]:
    lad = system["riesgo"]["regla_supervivencia"]["escalera"]
    return ladder(base, CLASSES, lad["renta_variable"], lad["conservar_no_monetario"],
                  caps=lad["topes_por_clase"])  # fmt: skip


def overlay_of(steps: list[np.ndarray], s: np.ndarray, max_dd: float, cap: float) -> SimLadder:
    return SimLadder(tuple(tuple(float(v) for v in w) for w in steps),
                     tuple(float(v) for v in s), max_dd, cap)  # fmt: skip


def main(smoke: bool) -> Path:
    if not smoke:
        require_clean_tree()
    sha = check_prereg()
    pr = yaml.safe_load((config_dir() / "preregistro_1_6.yaml").read_text(encoding="utf-8"))
    system = yaml.safe_load((config_dir() / "sistema_fase1.yaml").read_text(encoding="utf-8"))
    pr14 = load_prereg(config_dir() / "preregistro_1_4.yaml")
    pr15 = yaml.safe_load((config_dir() / "preregistro_1_5.yaml").read_text(encoding="utf-8"))
    t0 = time.time()
    engine = sa.create_engine(os.environ["INVERSION_DATABASE_URL"])
    reader = SqlPitReader(engine, metadata)
    as_of = source_as_of(engine)
    rule = system["riesgo"]["regla_supervivencia"]
    max_dd, h, cap = float(system["riesgo"]["caida_maxima"]), int(rule["horizonte_meses"]), float(
        rule["cambio_maximo_mes"])  # fmt: skip
    base = {k: float(v) for k, v in system["mezcla"].items()}

    # --- Simulador: el sistema completo ---------------------------------------------------------
    st = OP.build_state(engine, reader, as_of, pr14)
    rets = st.history.returns[list(CLASSES)]
    fp = data_fingerprint(rets.to_numpy(), [str(d) for d in rets.index],
                          np.asarray(st.shapes.dev), np.asarray(st.shapes.frac))  # fmt: skip
    steps = system_ladder(system, base)
    s_full = survival_table(rets.to_numpy(), steps, h)
    rv2 = pr14["revision_2"]["variante"]
    task0 = replace(OP.task_of(Variant("ibkr_fija", 500.0, "monetario"), pr14), name="sistema",
                    money=float(rv2["monetario"]),
                    min_liquidity=float(rv2["liquidez_minima_efectivo"]))  # fmt: skip
    task = replace(task0, risk_overlay=overlay_of(steps, s_full, max_dd, cap))
    with ProcessPoolExecutor(1, initializer=init, initargs=(st,)) as ex:
        u, hist, w2 = next(iter(ex.map(OP._eval, [task])))
    central, s1 = float(pr14["prima_central"]), int(pr14["semillas"][0])
    rep = pr["simulador"]["reproduccion"]
    worst = max(u.p.values())
    reproduced = (abs(worst - float(rep["peor_probabilidad"])) <= 0.00005
                  and abs(u.wealth[central] - float(rep["patrimonio_mediano_prima_central"]))
                  <= 0.5)  # fmt: skip
    synth = next(k for k in u.stress if "sint" in k)
    real = {k: v for k, v in u.stress.items() if k != synth}
    conds = {
        "peor probabilidad ≤ 5 %": worst <= 0.05,
        "crisis reales dentro del −25 %": all(v >= -max_dd for v in real.values()),
        "sintético dentro del −25 %": u.stress[synth] >= -max_dd,
    }

    def worst_p(t: Task, spec_kind: str = "risk") -> float:
        mix, risk_spec, wealth_spec = specs(t, st)
        spec = risk_spec if spec_kind == "risk" else wealth_spec
        ps = []
        for sample in pr14["submuestras"]:
            hh, sh = st.subsamples[sample]
            for block in pr14["bloques"]:
                res = R.simulate_mix(hh, st.annual[central], st.estr, mix, spec, block=block,
                                     n_paths=int(pr14["trayectorias"]), months=int(pr14["meses"]),
                                     seed=s1, shapes=sh)  # fmt: skip
                assert res.daily_dd is not None
                ps.append(float((res.daily_dd < -max_dd).mean()))
        return max(ps)

    sens: dict[str, tuple[float, float | None]] = {}
    for es in pr["simulador"]["sensibilidades"][0]["espana_en_rv"]:
        eq = base["rv"] + base["es"]
        b2 = base | {"rv": eq * (1 - es), "es": eq * es}
        st2 = system_ladder(system, b2)
        t2 = replace(task0, es_share=float(es))
        t2 = replace(t2, risk_overlay=overlay_of(st2, survival_table(rets.to_numpy(), st2, h),
                                                 max_dd, cap))  # fmt: skip
        mix2, risk2, _ = specs(t2, st)
        crisis = min(s.drawdown for s in R.run_stress(st.history, mix2, risk2, R.ZERO_MARGIN,
                                                       st.estr, st.shapes))  # fmt: skip
        sens[f"España {es * 100:.0f} % de la RV"] = (worst_p(t2), crisis)
    sens["comisión mínima en el riesgo"] = (worst_p(task, "wealth"), None)
    sens["P con margen fijo del 1.2"] = (u.extra.get("p_margen_fijo_1_2", float("nan")), None)
    sens["P con caída mensual sin margen"] = (u.extra.get("p_caida_mensual_sin_margen",
                                                          float("nan")), None)  # fmt: skip
    flagged = [k for k, (p, c) in sens.items() if p > 0.05 or (c is not None and c < -max_dd)]

    mix, _, wealth_spec = specs(task0, st)
    cond: dict[str, dict[str, float]] = {}
    for block in pr14["bloques"]:
        kw: dict[str, Any] = {"block": block, "n_paths": int(pr14["trayectorias"]),
                              "months": int(pr14["meses"]), "seed": s1}  # fmt: skip
        a = R.simulate_mix(st.history, st.annual[central], st.estr, mix, wealth_spec, **kw)
        b = R.simulate_mix(st.history, st.annual[central], st.estr, mix,
                           replace(wealth_spec, risk_overlay=task.risk_overlay), **kw)  # fmt: skip
        assert b.reduced_months is not None and b.max_step is not None
        act = b.reduced_months > 0
        gap = b.final_net / a.final_net - 1
        m = b.reduced_months[act]
        cond[block] = {
            "frecuencia": float(act.mean()),
            "patrimonio_rel_p50": float(np.median(gap[act])) if act.any() else 0.0,
            "patrimonio_rel_p10": float(np.percentile(gap[act], 10)) if act.any() else 0.0,
            "meses_p50": float(np.median(m)) if act.any() else 0.0,
            "meses_p90": float(np.percentile(m, 90)) if act.any() else 0.0,
            "meses_max": float(m.max()) if act.any() else 0.0,
            "escalon_p50": float(np.median(b.max_step[act])) if act.any() else 0.0,
            "escalon_p90": float(np.percentile(b.max_step[act], 90)) if act.any() else 0.0,
        }
    t_sim = time.time() - t0
    print(f"simulador listo en {t_sim:.0f} s; reproducido: {reproduced}; {conds}", flush=True)

    # --- Motor: arranques escalonados y control de implementación -------------------------------
    df, _q, _w, market, current, _sw = RF.load_data(engine, pr15)
    df = df[list(CLASSES)]
    daily = {ts.date(): row for ts, row in zip(pd.DatetimeIndex(df.index), df.to_numpy(),
                                                strict=True)}  # fmt: skip
    gold = pr["motor_arranques_escalonados"]["oro"]
    ids = {**{k: current[k] for k in CLASSES}, "oro": symbol_ids(engine, [gold])[gold]}
    end = date.fromisoformat(pr["motor_arranques_escalonados"]["fin"])
    a0, a1 = pr["motor_arranques_escalonados"]["inicios"]
    starts = list(pd.period_range(a0, a1, freq="M"))
    if smoke:
        starts = [starts[0], starts[len(starts) // 2], starts[-1]]
    s_by_month = monthly_tables(
        rets, steps, h, pd.period_range(starts[0].start_time, end, freq="M")
    )
    tracker: Tracker | MlflowTracker
    if smoke:
        tracker = SinRegistro("prueba de humo del 1.6")
    else:
        tracker = MlflowTracker(os.environ["MLFLOW_TRACKING_URI"], engine, FAMILY,
                                f"as_of={datetime.now(UTC).isoformat()}")  # fmt: skip
    stag: list[dict[str, Any]] = []
    for p in starts:
        win = (p.start_time.date(), end)
        strat = SurvivalWeights(CLASSES, ids, steps, daily, s_by_month, max_dd, cap,
                                name="sistema_fase1")  # fmt: skip
        res = V.engine_run(market, reader, ids, Mix("sistema_fase1", base), tracker,
                           fractional=True, limits=True, tariff="ibkr_fija", min_order=500.0,
                           configuracion=f"integracion_motor:inicio={p}", window=win,
                           strategy=strat, min_liquidity=0.0)  # fmt: skip
        twr = V.twr_series(res)
        stag.append({"inicio": str(p), "caida": V.drawdown_of(twr),
                     "twr": V.annualized(V.month_end(twr)), "cambios": len(strat.log)})  # fmt: skip
    stag_ok = all(r["caida"] >= -max_dd for r in stag)

    ctl = pr["control_implementacion"]
    cwin = (date.fromisoformat(ctl["periodo"][0]), date.fromisoformat(ctl["periodo"][1]))
    cdd = float(ctl["caida_maxima_control"])
    const = {k: s_full for k in s_by_month} | {
        (pp.year, pp.month): s_full for pp in pd.period_range(cwin[0], cwin[1], freq="M")
    }
    spreads = V.half_spreads(load_costs(), market, ids, market.sessions(*cwin))
    control: dict[str, dict[str, float]] = {}
    for on in (False, True):
        strat = SurvivalWeights(CLASSES, ids, steps, daily, const, cdd, cap, act=on,
                                name=f"control_{on}")  # fmt: skip
        res = V.engine_run(market, reader, ids, Mix("sistema_fase1", base), tracker,
                           fractional=True, limits=True, tariff="ibkr_fija", min_order=500.0,
                           configuracion=f"integracion_control:regla={on}", window=cwin,
                           strategy=strat, min_liquidity=0.0)  # fmt: skip
        eng_m = V.month_end(V.twr_series(res))
        sim, _, _ = V.sim_history_run(
            st.history, Mix("sistema_fase1", base), spreads, limits=True, min_order=500.0,
            window=cwin, min_liquidity=0.0,
            risk_overlay=overlay_of(steps, s_full, cdd, cap) if on else None,
        )  # fmt: skip
        control["con" if on else "sin"] = {
            "twr_motor": V.annualized(eng_m), "twr_sim": V.annualized(sim),
            "dd_motor": V.drawdown_of(eng_m), "dd_sim": V.drawdown_of(sim),
            "cambios_motor": float(len(strat.log)),
        }  # fmt: skip
    eff_twr = ((control["con"]["twr_sim"] - control["sin"]["twr_sim"])
               - (control["con"]["twr_motor"] - control["sin"]["twr_motor"])) * 100  # fmt: skip
    eff_dd = ((control["con"]["dd_sim"] - control["sin"]["dd_sim"])
              - (control["con"]["dd_motor"] - control["sin"]["dd_motor"])) * 100  # fmt: skip
    control_ok = abs(eff_twr) < 0.25 and abs(eff_dd) < 2.0

    trials = None
    if not smoke:
        assert isinstance(tracker, MlflowTracker)
        tracker.record_series(
            configuracion="integracion_simulador:sistema_fase1", variante=None,
            params={"preregistro_sha": sha, "huella_datos": fp, "as_of": as_of.isoformat()},
            metrics={"p_peor": worst, "reproducido": float(reproduced),
                     **{f"cond_{i}": float(v) for i, v in enumerate(conds.values())},
                     "arranques_ok": float(stag_ok), "control_ok": float(control_ok)},
            returns=pd.Series(hist, index=pd.DatetimeIndex(st.history.returns.index)),
            notes="integración del sistema congelado de la Fase 1 (hito 1.6)",
        )  # fmt: skip
        trials = count_trials(engine, FAMILY)
    elapsed = time.time() - t0
    out_dir = (Path(os.environ.get("SCRATCH", "/tmp")) if smoke
               else REPO_ROOT / "docs" / "calidad")  # fmt: skip
    out = out_dir / f"{datetime.now(UTC).date()}_integracion{'_smoke' if smoke else ''}.md"
    out.write_text(render(locals()), encoding="utf-8")
    print(out)
    print("reproducido:", reproduced, conds, "arranques:", stag_ok, "control:", control_ok)
    return out


def eur(x: float) -> str:
    return f"{x:,.0f} €".replace(",", ".")


def render(v: dict[str, Any]) -> str:
    L: list[str] = []
    a = L.append
    a(f"# Hito 1.6: integración del sistema congelado de la Fase 1 — {datetime.now(UTC).date()}")
    a("")
    if v["smoke"]:
        a("**PRUEBA (smoke): no registrada, no cuenta; solo 3 arranques del motor.**")
        a("")
    a(f"Preregistro `{PREREG}` (commit `{v['sha'][:10]}`); sistema `config/sistema_fase1.yaml`; "
      f"datos "
      f"`as_of={v['as_of'].isoformat()}` (los del 1.5b v4); huella `{v['fp'][:16]}…`. "
      f"Tiempo: {v['elapsed'] / 60:.1f} min." + (f" Ensayos en `{FAMILY}`: {v['trials']}."
                                                  if v["trials"] else ""))  # fmt: skip
    a("")
    a("## 1. Reproducción del 1.5b v4")
    a("")
    ok = "✔ Idéntico" if v["reproduced"] else "✘ NO coincide"
    a(f"{ok}: peor probabilidad {pct(v['worst'])} y patrimonio mediano "
      f"{eur(v['u'].wealth[v['central']])} (informe: 0,02 % y 35.432 €).")  # fmt: skip
    a("")
    a("## 2. ¿Cumple el sistema completo el −25 %?")
    a("")
    for k, ok in v["conds"].items():
        a(f"- {'✔' if ok else '✘'} {k}")
    a("")
    a("| Escenario | Caída diaria máxima del TWR |")
    a("|---|---|")
    for k, d in v["u"].stress.items():
        a(f"| {k} | {pct(d, 1)} |")
    a("")
    a("**Sensibilidades** (todas con la regla; se marcan las que pasan del límite):")
    a("")
    a("| Sensibilidad | Peor probabilidad | Peor crisis |")
    a("|---|---|---|")
    for k, (p, c) in v["sens"].items():
        mark = " ⚠" if k in v["flagged"] else ""
        a(f"| {k}{mark} | {pct(p)} | {'—' if c is None else pct(c, 1)} |")
    a("")
    a("**Coste y encierro cuando la regla actúa** (prima central, semilla 1):")
    a("")
    a("| Bloque | Actúa en | Patrimonio vs sin regla p50 / p10 | "
      "Meses bajo el escalón 0 p50 / p90 / máx | "
      "Escalón máx. p50 / p90 |")  # fmt: skip
    a("|---|---|---|---|---|")
    for b, c in v["cond"].items():
        a(f"| {b} | {pct(c['frecuencia'], 1)} | {pct(c['patrimonio_rel_p50'], 1)} / "
          f"{pct(c['patrimonio_rel_p10'], 1)} | {c['meses_p50']:.0f} / {c['meses_p90']:.0f} / "
          f"{c['meses_max']:.0f} | {c['escalon_p50']:.0f} / {c['escalon_p90']:.0f} |")  # fmt: skip
    a("")
    a(f"## 3. Motor: {len(v['stag'])} arranques escalonados hasta {v['end']}")
    a("")
    dd = np.array([r["caida"] for r in v["stag"]])
    tw = np.array([r["twr"] for r in v["stag"]])
    ch = sum(r["cambios"] for r in v["stag"])
    a(f"{'✔' if v['stag_ok'] else '✘'} Ninguna trayectoria peor que −25 %. Caída máxima diaria: "
      f"peor {pct(dd.min(), 1)}, mediana {pct(float(np.median(dd)), 1)}. TWR anual: p10 "
      f"{pct(float(np.percentile(tw, 10)))}, mediana {pct(float(np.median(tw)))}, p90 "
      f"{pct(float(np.percentile(tw, 90)))}. Cambios de escalón en total: {ch}.")  # fmt: skip
    a("")
    a("## 4. Control de implementación simulador-motor (límite de control 17 %, no es la regla)")
    a("")
    a("| | TWR motor | TWR simulador | Caída mensual motor | Caída simulador | Cambios (motor) |")
    a("|---|---|---|---|---|---|")
    for k, c in v["control"].items():
        a(f"| {k} regla | {pct(c['twr_motor'])} | {pct(c['twr_sim'])} | {pct(c['dd_motor'], 1)} | "
          f"{pct(c['dd_sim'], 1)} | {c['cambios_motor']:.0f} |")  # fmt: skip
    a("")
    a(f"{'✔' if v['control_ok'] else '✘'} Efecto de la regla, simulador menos motor: "
      f"{num(v['eff_twr'], 2)} pp de TWR anual (tolerancia 0,25) y {num(v['eff_dd'], 2)} pp de "
      "caída "
      "(tolerancia 2).")  # fmt: skip
    a("")
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    main("--smoke" in sys.argv)
