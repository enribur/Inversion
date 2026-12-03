"""Revisión 2 del preregistro 1.4: toda la liquidez en XEON (config/preregistro_1_4.yaml).

Familia `fase1_operativa`: registra UN ensayo más (la variante corregida). La elegida de la v. 1
se vuelve a evaluar con los mismos datos solo para comparar (no se registra: ya es un ensayo).
Escribe docs/calidad/<fecha>_operativa_rev2.md.
"""

# ruff: noqa: E402
from __future__ import annotations

import os
import sys

for _v in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(_v, "1")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import operativa_fase1 as OP
import pandas as pd
import sqlalchemy as sa

from inversion.backtest.results import require_clean_tree
from inversion.core.config import REPO_ROOT, config_dir
from inversion.db.schema import metadata
from inversion.pit.api import SqlPitReader
from inversion.simulation.allocation import init
from inversion.simulation.operativa import Variant, risk_ok
from inversion.simulation.selection import load_prereg
from inversion.validation.tracking import MlflowTracker, count_trials


def main() -> Path:
    require_clean_tree()
    sha = OP.check_prereg()
    pr = load_prereg(config_dir() / "preregistro_1_4.yaml")
    rv2 = pr["revision_2"]["variante"]
    as_of = datetime.now(UTC)
    engine = sa.create_engine(os.environ["INVERSION_DATABASE_URL"])
    reader = SqlPitReader(engine, metadata)
    tracker = MlflowTracker(os.environ["MLFLOW_TRACKING_URI"], engine, OP.FAMILY,
                            f"as_of={as_of.isoformat(timespec='seconds')}")  # fmt: skip
    st = OP.build_state(engine, reader, as_of, pr)
    v1 = Variant("ibkr_fija", 500.0, "monetario")
    old = OP.task_of(v1, pr)
    new = replace(old, name="fija_umbral500_monetario_todo", money=float(rv2["monetario"]),
                  min_liquidity=float(rv2["liquidez_minima_efectivo"]))  # fmt: skip
    with ProcessPoolExecutor(max_workers=2, initializer=init, initargs=(st,)) as ex:
        (u_old, _, w2_old), (u_new, hist, w2_new) = list(ex.map(OP._eval, [old, new]))
    months = pd.DatetimeIndex(st.history.returns.index)
    tracker.record_series(
        configuracion=f"{new.name}@moderado",
        variante="revision_2",
        params={"tarifa": new.tariff, "umbral_compra_eur": new.min_order, "monetario": new.money,
                "liquidez_minima_efectivo": new.min_liquidity, "preregistro_sha": sha},
        metrics={**{f"patrimonio_neto_p50_{p:.3f}": x for p, x in u_new.wealth.items()},
                 "patrimonio_neto_p50_semilla2": w2_new, "p_peor": max(u_new.p.values()),
                 **u_new.extra},
        returns=pd.Series(hist, index=months),
        notes="revisión 2 del preregistro 1.4: toda la liquidez en XEON",
    )  # fmt: skip
    ok, why = risk_ok(u_new, pr.profiles[0].limit, pr)
    central = pr["prima_central"]
    real = {n: d for n, d in u_new.stress.items() if not n.startswith("sintético")}
    syn = min(d for n, d in u_new.stress.items() if n.startswith("sintético"))
    rows = [(p, u_old.wealth[p], u_new.wealth[p]) for p in pr["primas"]]
    lines = [
        f"# Revisión 2 del hito 1.4: toda la liquidez en XEON — {as_of.date()}",
        "",
        f"Generado por `scripts/operativa_fase1_rev2.py` (familia `{OP.FAMILY}`, "
        f"{count_trials(engine, OP.FAMILY)} ensayos) con `config/preregistro_1_4.yaml` versión 2 "
        f"(commit {sha[:7]}). Corrección para cumplir `config/risk_limits.yaml` (liquidez mínima "
        "«siempre invertida en letras o monetarios»): tarifa fija, umbral de 500 €, 20 % en XEON "
        "y sin efectivo mínimo.",
        "",
        f"**Resultado: {'se adopta' if ok else 'NO se adopta: ' + why}** (regla: cumplir las "
        "condiciones de riesgo de la versión 1).",
        "",
        "| Prima | Elegida (15 % XEON + 5 % efectivo) | Corregida (20 % XEON) | Diferencia |",
        "|---|---|---|---|",
        *[
            f"| {OP.num(p * 100, 1)} % | {OP.eur(a)} | {OP.eur(b)} | {OP.pct(b / a - 1)} |"
            for p, a, b in rows
        ],
        f"| {OP.num(central * 100, 1)} %, semilla 2 | {OP.eur(w2_old)} | {OP.eur(w2_new)} | "
        f"{OP.pct(w2_new / w2_old - 1)} |",
        "",
        f"Riesgo de la corregida: peor probabilidad de superar el −25 % "
        f"{OP.num(max(u_new.p.values()) * 100, 1)} % (elegida "
        f"{OP.num(max(u_old.p.values()) * 100, 1)} %); peor crisis real "
        f"{OP.num(min(real.values()) * 100, 1)} %; sintético {OP.num(syn * 100, 1)} %. "
        f"Costes p50 {OP.eur(u_new.extra['costes_p50'])}, IRPF p50 "
        f"{OP.eur(u_new.extra['irpf_p50'])}.",
        "",
    ]
    out = REPO_ROOT / "docs" / "calidad" / f"{as_of.date()}_operativa_rev2.md"
    out.write_text("\n".join(lines) + "\n")
    print(out, "adopta" if ok else why)
    for p, a, b in rows:
        print(p, round(a), round(b), f"{(b / a - 1) * 100:+.2f} %")
    return out


if __name__ == "__main__":
    main()
