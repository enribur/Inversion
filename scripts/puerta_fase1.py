"""Hito 1.6: auditorías de la puerta de la Fase 1 (docs/plan_hito_1_6.md §3).

Uso:  uv run python scripts/puerta_fase1.py        (imprime los hallazgos; no registra ensayos)
"""

from __future__ import annotations

import os
import subprocess
from datetime import datetime

import sqlalchemy as sa
import yaml

from inversion.core.config import REPO_ROOT
from inversion.db.schema import trial_ledger
from inversion.validation.gate import Commit, Trial, audit_ledger, audit_prereg
from inversion.validation.tracking import ledger_vs_mlflow

PREREGS = {  # familia → preregistro
    "fase1_asignacion": "config/preregistro_fase1.yaml",
    "fase1_operativa": "config/preregistro_1_4.yaml",
    "fase1_riesgo": "config/preregistro_1_5.yaml",
    "fase1_limites": "config/preregistro_1_5b.yaml",
}
FAMILIES = ["fase1_diagnostico", *PREREGS, "fase1_puerta"]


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
        if fam in PREREGS:
            first = min((t.recorded_at for t in ft), default=None)
            findings[f"preregistro:{PREREGS[fam]}"] = audit_prereg(
                PREREGS[fam], prereg_commits(PREREGS[fam]), first
            )
    bad = 0
    for k, v in findings.items():
        print(("✔ " if not v else "✘ ") + k)
        for f in v:
            print("    ·", f)
        bad += len(v)
    return bad


if __name__ == "__main__":
    raise SystemExit(1 if main() else 0)
