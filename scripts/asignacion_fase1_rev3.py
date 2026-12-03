"""Revisión 3 del hito 1.3: regla de reserva sobre los ensayos ya registrados.

Aprobada por el titular el 2026-12-03 y declarada en `config/preregistro_fase1.yaml` (versión 2)
antes de aplicarse. No simula mezclas nuevas: reconstruye los resultados de los 303 ensayos de la
ejecución de la versión 1 desde MLflow y aplica la regla. Solo simula las sensibilidades de las
mezclas adoptadas y la serie histórica para el Deflated Sharpe, con los datos conocidos en la fecha
de la ejecución original. Escribe docs/calidad/<fecha>_asignacion_rev3.md.
"""

from __future__ import annotations

import ast
import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import mlflow
import pandas as pd
import sqlalchemy as sa

sys.path.insert(0, str(Path(__file__).resolve().parent))
import asignacion_fase1 as af

from inversion.backtest.results import require_clean_tree
from inversion.core.config import REPO_ROOT
from inversion.db.schema import metadata
from inversion.pit.api import SqlPitReader
from inversion.simulation import run as R
from inversion.simulation.allocation import Task, specs
from inversion.simulation.inputs import CLASSES
from inversion.simulation.policy import simulate
from inversion.simulation.selection import (
    Prereg,
    UnitEval,
    load_prereg,
    select,
    versus_alternatives,
)
from inversion.validation.tracking import MlflowTracker, count_trials

CRISES = [s.name for s in R.SCENARIOS] + [R.SYNTHETIC[0]]  # orden de crisis_i en el registro


def unit_from_row(row: pd.Series, pr: Prereg) -> UnitEval:
    """Reconstruye un `UnitEval` desde las métricas registradas (inversa de af.flat_metrics)."""
    m = {str(k)[len("metrics.") :]: v for k, v in row.items() if str(k).startswith("metrics.")}
    p = {}
    for s in pr["submuestras"]:
        for b in pr["bloques"]:
            for prem in pr["primas"]:
                for seed in pr["semillas"]:
                    p[(s, b, prem, seed)] = float(m[f"p_{s}_{b}_{prem:.3f}_{seed}"])
    halves = {(h, b): float(m[f"p_mitad_{h}_{b}"]) for h in pr["mitades"] for b in pr["bloques"]}
    wealth = {prem: float(m[f"patrimonio_neto_p50_{prem:.3f}"]) for prem in pr["primas"]}
    stress = {name: float(m[f"crisis_{i}"]) for i, name in enumerate(CRISES)}
    known = {k for k in m if k.startswith(("p_", "patrimonio_neto_p50_", "crisis_"))}
    extra = {k: float(v) for k, v in m.items() if k not in known or k.startswith("p_margen")
             or k.startswith("p_caida")}  # fmt: skip
    w = ast.literal_eval(row["params.pesos_rv_bonos_oro_liq"])
    conf = str(row["tags.configuracion"])
    name = conf.rsplit("@", 1)[0]
    alt = row.get("params.alternativa") or None
    if isinstance(alt, float):  # NaN
        alt = None
    return UnitEval(name, str(row["params.perfil"]), (float(w[0]), float(w[1]), float(w[2]),
                    float(w[3])), stress, p, halves, wealth, extra, alt)  # fmt: skip


def main() -> Path:
    require_clean_tree()
    sha = af.check_prereg()
    pr = load_prereg()
    if pr["version"] != 2 or not pr["regla_reserva"]:
        raise SystemExit("el preregistro no declara la revisión 3")
    v1 = pr["revision_3"]["ensayos_de"]
    mlflow.set_tracking_uri(os.environ["MLFLOW_TRACKING_URI"])
    found = mlflow.search_runs(experiment_names=[af.FAMILY], max_results=5000)
    assert isinstance(found, pd.DataFrame)
    df = found
    df = df[df["params.preregistro_sha"] == v1]
    if len(df) != 303:
        raise SystemExit(f"se esperaban 303 ensayos de la versión 1 y hay {len(df)}")
    snap = str(df["tags.datos"].iloc[0])
    if (df["tags.datos"] != snap).any():
        raise SystemExit("los ensayos no comparten la fecha de datos")
    as_of = datetime.fromisoformat(snap.removeprefix("as_of="))
    units = [unit_from_row(row, pr) for _, row in df.iterrows()]
    # El orden de la elección no puede depender del orden de MLflow.
    units.sort(key=lambda u: (u.profile, u.alternative or "", u.name))

    engine = sa.create_engine(os.environ["INVERSION_DATABASE_URL"])
    reader = SqlPitReader(engine, metadata)
    state, estr, bond, hs = af.build_state(engine, reader, as_of, pr)
    profs = {p.name: p for p in pr.profiles}
    grid_units = [u for u in units if u.alternative is None]
    competing = [u for u in units if u.alternative in pr["alternativas"]]
    selections = {p.name: select(units, p, pr) for p in pr.profiles}
    verdicts = {n: versus_alternatives(s, competing, pr) for n, s in selections.items()}

    sens: dict[str, dict[str, Any]] = {}
    for name, v in verdicts.items():
        if v.adopted is not None:
            u = v.adopted
            task = Task(u.name, u.weights, profs[name], alternative=u.alternative)
            sens[name] = af.sensitivities(state, task, u, selections[name], grid_units)

    # Serie histórica real de cada unidad de la rejilla (igual que en la ejecución original).
    results = []
    rets = state.history.returns[list(CLASSES)].to_numpy()
    for u in grid_units:
        task = Task(u.name, u.weights, profs[u.profile])
        _, risk, _ = specs(task, state)
        hist = simulate(rets[None], risk, state.history.cash_rate.to_numpy(),
                        start_month=int(state.history.returns.index[0].month))  # fmt: skip
        results.append((task, u, hist.twr[0]))
    defl = af.deflate(results, state.history)

    # La revisión cuenta como un ensayo más de la familia (preregistro, cabecera).
    tracker = MlflowTracker(os.environ["MLFLOW_TRACKING_URI"], engine, af.FAMILY, snap)
    tracker.record_series(
        configuracion="revision_3:regla_reserva",
        variante=None,
        params={"preregistro_sha": sha, "ensayos_de": v1,
                **{f"adoptada_{n}": (v.adopted.name if v.adopted else "ninguna")
                   for n, v in verdicts.items()}},
        metrics={f"caida_sintetico_{n}": min(v.adopted.stress.values()) for n, v in
                 verdicts.items() if v.adopted},
        returns=pd.Series(dtype=float),
        notes="aplica la regla de reserva a los 303 ensayos de la versión 1; no simula mezclas",
    )  # fmt: skip
    trials = count_trials(engine, af.FAMILY)
    preface = (
        "**Revisión 3** (aprobada el 2026-12-03, preregistro versión 2, commit "
        f"{sha[:10]}): si en un perfil ninguna mezcla supera el escenario sintético, se elige la "
        "que menos pierde en él entre las que cumplen las crisis reales, la probabilidad, la "
        "segunda semilla y las mitades. Reutiliza los 303 ensayos de la versión 1 (commit "
        f"{v1[:10]}, datos del {snap.removeprefix('as_of=')}); el informe original es "
        "`docs/calidad/2026-12-02_asignacion.md`."
    )
    now = datetime.now(UTC)
    out = REPO_ROOT / "docs" / "calidad" / f"{now.date().isoformat()}_asignacion_rev3.md"
    text = af.render(as_of, pr, sha, estr, bond, hs, selections, verdicts, sens, units, defl,
                     trials, 0.0, len(units), preface=preface)  # fmt: skip
    text = text.replace(f"{len(units)} evaluaciones en 0 min.",
                        f"{len(units)} evaluaciones reutilizadas.")  # fmt: skip
    out.write_text(text)
    print(out)
    for n, v in verdicts.items():
        print(n, v.adopted.name if v.adopted else "ninguna", "|", v.reason)
    return out


if __name__ == "__main__":
    main()
