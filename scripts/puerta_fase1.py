"""Hito 1.6: auditorías de la puerta de la Fase 1 (docs/plan_hito_1_6.md §3).

Uso:  uv run python scripts/puerta_fase1.py        (imprime los hallazgos; no registra ensayos)
"""

from __future__ import annotations

import os
import subprocess
from datetime import datetime

import numpy as np
import sqlalchemy as sa
import yaml

from inversion.core.config import REPO_ROOT
from inversion.db.schema import metadata, trial_ledger
from inversion.pit.api import SqlPitReader
from inversion.simulation.allocation import MARGIN_1_2
from inversion.simulation.inputs import CLASSES, Expectations, latest_rates, load_history
from inversion.simulation.selection import grid, load_prereg
from inversion.validation.gate import (
    Commit,
    Trial,
    audit_ledger,
    audit_prereg,
    block_drawdowns,
    calibrated_margin,
    rule_pbo,
)
from inversion.validation.tracking import ledger_vs_mlflow

# preregistro → (familia, texto de configuración de sus ensayos; None = todos los de la familia).
# El preregistro tiene que estar en git antes del PRIMERO de sus ensayos.
PREREGS: dict[str, tuple[str, str | None]] = {
    "config/preregistro_fase1.yaml": ("fase1_asignacion", None),
    "config/preregistro_1_4.yaml": ("fase1_operativa", None),
    "config/preregistro_1_5.yaml": ("fase1_riesgo", None),
    "config/preregistro_1_5b.yaml": ("fase1_limites", None),
    "config/preregistro_1_5c.yaml": ("fase1_limites", "robusta"),
    "config/preregistro_1_6.yaml": ("fase1_puerta", None),
}
FAMILIES = ["fase1_diagnostico", "fase1_asignacion", "fase1_operativa", "fase1_riesgo",
            "fase1_limites", "fase1_puerta"]  # fmt: skip


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=REPO_ROOT, check=True, capture_output=True,
                          text=True).stdout  # fmt: skip


def prereg_commits(path: str) -> list[Commit]:
    out = []
    for line in git("log", "--reverse", "--format=%H %cI", "--", path).splitlines():
        sha, at = line.split()
        doc = yaml.safe_load(git("show", f"{sha}:{path}"))
        out.append(Commit(sha, datetime.fromisoformat(at), doc.get("version")))
    return out


def family_declared(name: str) -> datetime | None:
    lines = git("log", "--reverse", f"-S  {name}:", "--format=%cI", "--",
                "config/familias.yaml").split()  # fmt: skip
    return datetime.fromisoformat(lines[0]) if lines else None


def main() -> int:
    engine = sa.create_engine(os.environ["INVERSION_DATABASE_URL"])
    uri = os.environ["MLFLOW_TRACKING_URI"]
    log = git("log", "--all", "--format=%H %cI").splitlines()
    commits = {sha: datetime.fromisoformat(at) for sha, at in (ln.split() for ln in log)}
    with engine.connect() as conn:
        rows = conn.execute(sa.select(trial_ledger).where(trial_ledger.c.familia.in_(FAMILIES)))
        trials = [Trial(r.familia, r.configuracion, r.recorded_at, r.git_sha, r.borrador)
                  for r in rows]  # fmt: skip
    declared = {f: d for f in FAMILIES if (d := family_declared(f)) is not None}
    findings: dict[str, list[str]] = {}
    for fam in FAMILIES:
        ft = [t for t in trials if t.familia == fam]
        miss_l, miss_m = ledger_vs_mlflow(engine, uri, fam)
        findings[f"registro:{fam} ({len(ft)} altas)"] = audit_ledger(ft, miss_l, miss_m, declared,
                                                                    commits)  # fmt: skip
    for path, (fam, text) in PREREGS.items():
        own = [t for t in trials if t.familia == fam and (text is None or text in t.configuracion)]
        first = min((t.recorded_at for t in own), default=None)
        findings[f"preregistro:{path}"] = audit_prereg(path, prereg_commits(path), first)
    cash = rule_pbo_report(engine, trials)
    dsr_report(cash)
    bad = 0
    for k, v in findings.items():
        print(("✔ " if not v else "✘ ") + k)
        for f in v:
            print("    ·", f)
        bad += len(v)
    return bad


def rule_pbo_report(engine: sa.Engine, trials: list[Trial]) -> np.ndarray:
    """Proxy histórico de la PBO de la regla del 1.3 (no del Sharpe), con los datos del 1.3."""
    with engine.connect() as conn:
        snap = conn.execute(sa.select(trial_ledger.c.datos).where(
            trial_ledger.c.familia == "fase1_asignacion").limit(1)).scalar_one()  # fmt: skip
    as_of = datetime.fromisoformat(snap.removeprefix("as_of="))
    pr = load_prereg(REPO_ROOT / "config" / "preregistro_fase1.yaml")
    reader = SqlPitReader(engine, metadata)
    hist = load_history(engine, reader, as_of)
    estr, bond = latest_rates(reader, as_of)
    annual = np.asarray(Expectations(estr, bond, float(pr["prima_central"])).annual(hist.drag))
    x = hist.returns[list(CLASSES)].to_numpy()
    es = float(pr["espana_en_rv"])
    print(f"Proxy histórico de la PBO de la regla del 1.3 (datos as_of={as_of.isoformat()}, "
          f"{len(x)} meses, 16 bloques):")  # fmt: skip
    for prof in pr.profiles:
        mixes = [w for _, w in grid(pr) if prof.rv_min - 1e-9 <= w[0] <= prof.rv_max + 1e-9]
        w5 = np.array([[rv * (1 - es), rv * es, b, g, c] for rv, b, g, c in mixes])
        pref = w5 @ annual
        limits = np.array([prof.limit - MARGIN_1_2(rv) for rv, *_ in mixes])
        res = rule_pbo(x @ w5.T, pref, limits)
        cal = calibrated_margin(x @ w5.T, pref, limits)
        margin = ("ninguno hasta 0,20" if cal is None else
                  f"{cal[0]:.3f} (fallo fuera {cal[1].p_violation:.3f}, "
                  f"sin factible {cal[1].p_none_feasible:.3f})")  # fmt: skip
        print(
            f"  {prof.name}: {len(mixes)} mezclas; P(rompe fuera de muestra) = "
            f"{res.p_violation:.3f}; sin ninguna factible dentro = {res.p_none_feasible:.3f}; "
            f"margen calibrado al 5 %: {margin}"
        )
    frozen = yaml.safe_load((REPO_ROOT / "config" / "sistema_fase1.yaml").read_text())["mezcla"]
    w = np.array([frozen[c] for c in CLASSES])
    worst = float(block_drawdowns((x @ w)[:, None], 16)[:, 0].max())
    mod = next(p for p in pr.profiles if p.name == "moderado")
    lim = mod.limit - MARGIN_1_2(frozen["rv"] + frozen["es"])
    verdict = "nunca lo rompe" if worst <= lim else "LO ROMPE"
    print(f"  mezcla adoptada (sistema_fase1.yaml): peor caída mensual por bloque {worst:.3f}; "
          f"límite con margen {lim:.3f}: {verdict}")  # fmt: skip
    return np.asarray(hist.cash_rate.to_numpy() / 12)


def dsr_report(cash: np.ndarray, chosen: str = "rv30_bon35_oro15_liq20@moderado") -> None:
    """DSR de la mezcla ELEGIDA (el 1.3 publicó el de la de mejor Sharpe), con las series históricas
    en exceso de liquidez que el 1.3 guardó en MLflow (las de la rejilla, sin las alternativas)."""
    import mlflow
    import pandas as pd

    from inversion.validation import overfit

    mlflow.set_tracking_uri(os.environ["MLFLOW_TRACKING_URI"])
    df = mlflow.search_runs(experiment_names=["fase1_asignacion"], max_results=5000)
    assert isinstance(df, pd.DataFrame)
    grid_runs = df[(df["params.alternativa"].fillna("") == "")
                   & df["params.pesos_rv_bonos_oro_liq"].notna()]  # fmt: skip
    cols, names = [], []
    for _, row in grid_runs.sort_values("tags.configuracion").iterrows():
        path = mlflow.artifacts.download_artifacts(
            run_id=row["run_id"], artifact_path="rentabilidades.parquet"
        )
        cols.append(pd.read_parquet(path)["r"].to_numpy())
        names.append(str(row["tags.configuracion"]))
    r = np.column_stack(cols) - cash[:, None]  # en exceso de liquidez, como `deflate` del 1.3
    srs = np.array([overfit.sharpe(r[:, i]) for i in range(r.shape[1])])
    eff = overfit.effective_trials(r)
    raw_var = float(np.var(srs, ddof=1))
    eff_var = overfit.cluster_sharpe_variance(r, eff.labels) if eff.n > 1 else raw_var
    i = names.index(chosen)
    rank = int((srs > srs[i]).sum()) + 1
    print(f"DSR de la elegida ({chosen}), {len(names)} series de la rejilla:")
    print(
        f"  Sharpe mensual {srs[i]:.3f} (puesto {rank} de {len(names)}; mejor {srs.max():.3f}); "
        f"PSR {overfit.probabilistic_sharpe(r[:, i]):.3f}; DSR con N bruto "
        f"{overfit.deflated_sharpe(r[:, i], r.shape[1], raw_var):.3f}; con N efectivo ({eff.n}) "
        f"{overfit.deflated_sharpe(r[:, i], eff.n, eff_var):.3f}"
    )


if __name__ == "__main__":
    raise SystemExit(1 if main() else 0)
