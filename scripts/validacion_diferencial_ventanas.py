"""Validación diferencial con 75 ventanas de 10 años (plan 1.4, §6.2 bis; aprobada el 2026-12-03).

Familia `validacion_motor`. Para cada ventana y variante, motor diario y simulador con la mezcla
moderada y los límites. Δ = patrimonio final de la variante / el de la actual − 1. Error diferencial
= |media Δ simulador − media Δ motor|. Umbral de adopción = máx(0,3 %, 2 × mayor error). Tolerancia
absoluta por variante: mediana de |dif. CAGR| < 0,25 pp y de |dif. caída mensual| < 2 pp.
Escribe docs/calidad/<fecha>_validacion_diferencial_ventanas.md.
"""

# ruff: noqa: E402
from __future__ import annotations

import os

for _v in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(_v, "1")

from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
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
from inversion.simulation import validate as V
from inversion.simulation.inputs import load_history
from inversion.simulation.run import Mix
from inversion.validation.tracking import MlflowTracker

FAMILY = "validacion_motor"
SYMBOLS = {"rv": "EUNL.XETRA", "bonos": "SXRP.XETRA", "oro": "4GLD.XETRA", "mon": "XEON.XETRA"}
MODERADO = Mix("moderado_30_35_15_20", {"rv": 0.30, "bonos": 0.35, "oro": 0.15})
MODERADO_MON = Mix("moderado_monetario", {"rv": 0.30, "bonos": 0.35, "oro": 0.15, "mon": 0.15})
MIN_THRESHOLD = 0.003
STOP_THRESHOLD = 0.02
WORKERS = 8


@dataclass(frozen=True)
class Variant:
    name: str
    mix: Mix
    tariff: str = "ibkr_fija"
    min_order: float = 0.0


VARIANTS = [
    Variant("actual", MODERADO),
    Variant("umbral_500", MODERADO, min_order=500.0),
    Variant("umbral_1000", MODERADO, min_order=1000.0),
    Variant("monetario", MODERADO_MON),
    Variant("escalonada", MODERADO, tariff="ibkr_escalonada"),
    Variant("escalonada_umbral_500", MODERADO, tariff="ibkr_escalonada", min_order=500.0),
]


class _NullTracker:
    def __getattr__(self, name: str) -> Any:
        return lambda *a, **k: None


_CTX: dict[str, Any] = {}


def _init(as_of: datetime) -> None:
    engine = sa.create_engine(os.environ["INVERSION_DATABASE_URL"])
    reader = SqlPitReader(engine, metadata)
    ids = symbol_ids(engine, list(SYMBOLS.values()))
    cls = {k: ids[s] for k, s in SYMBOLS.items()}
    market = load_market(engine, list(cls.values()), date(2009, 1, 1), V.END)
    _CTX.update(
        reader=reader, cls=cls, market=market, history=load_history(engine, reader, as_of),
        hs=V.half_spreads(load_costs(), market, cls, market.sessions(V.START, V.END)),
    )  # fmt: skip


def _run(job: tuple[int, int]) -> dict[str, Any]:
    wi, vi = job
    window, v = V.rolling_windows()[wi], VARIANTS[vi]
    c = _CTX
    res = V.engine_run(c["market"], c["reader"], c["cls"], v.mix, _NullTracker(),
                       fractional=True, limits=True, tariff=v.tariff, min_order=v.min_order,
                       window=window)  # fmt: skip
    cmp = V.compare(c["history"], v.mix, res, c["hs"], v.name, limits=True, tariff=v.tariff,
                    min_order=v.min_order, window=window)  # fmt: skip
    return {"ventana": wi, "inicio": window[0], "variante": v.name,
            "final_motor": cmp.final_engine, "final_sim": cmp.final_sim,
            "dif_cagr_pp": cmp.cagr_diff_pp, "dif_caida_pp": cmp.dd_diff_pp}  # fmt: skip


def pct(x: float) -> str:
    return f"{x * 100:+.2f} %".replace(".", ",")


def main() -> Path:
    require_clean_tree()
    as_of = datetime.now(UTC)
    engine = sa.create_engine(os.environ["INVERSION_DATABASE_URL"])
    tracker = MlflowTracker(os.environ["MLFLOW_TRACKING_URI"], engine, FAMILY,
                            f"as_of={as_of.isoformat(timespec='seconds')}")  # fmt: skip
    windows = V.rolling_windows()
    jobs = [(wi, vi) for wi in range(len(windows)) for vi in range(len(VARIANTS))]
    with ProcessPoolExecutor(WORKERS, initializer=_init, initargs=(as_of,)) as ex:
        df = pd.DataFrame(list(ex.map(_run, jobs, chunksize=4)))
    base = df[df.variante == "actual"].set_index("ventana")
    df["d_motor"] = df.final_motor / df.ventana.map(base.final_motor) - 1
    df["d_sim"] = df.final_sim / df.ventana.map(base.final_sim) - 1
    out_csv = REPO_ROOT / "docs" / "calidad" / f"{as_of.date()}_validacion_diferencial_ventanas.csv"
    df.to_csv(out_csv, index=False, float_format="%.6f")

    rows: list[dict[str, Any]] = []
    for v in VARIANTS:
        d = df[df.variante == v.name]
        err = abs(d.d_sim.mean() - d.d_motor.mean())
        med_cagr = float(d.dif_cagr_pp.abs().median())
        med_dd = float(d.dif_caida_pp.abs().median())
        ok = med_cagr < V.TOL_CAGR_PP and med_dd < V.TOL_DD_PP
        corr = float(np.corrcoef(d.d_motor, d.d_sim)[0, 1]) if v.name != "actual" else float("nan")
        r: dict[str, Any] = {"v": v, "err": err, "ok": ok, "med_cagr": med_cagr,
             "med_dd": med_dd, "corr": corr,
             "m_eng": d.d_motor.mean(), "m_sim": d.d_sim.mean(),
             "q_eng": d.d_motor.quantile([0.1, 0.9]).to_list(),
             "q_sim": d.d_sim.quantile([0.1, 0.9]).to_list(),
             "pos_eng": float((d.d_motor > 0).mean()),
             "pos_sim": float((d.d_sim > 0).mean())}  # fmt: skip
        rows.append(r)
        tracker.record_series(
            configuracion=f"validacion_diferencial_ventanas:{v.name}",
            variante="motor_y_simulador",
            params={**V.params_of(v.mix), "tarifa": v.tariff, "umbral": v.min_order,
                    "ventanas": len(windows), "meses": 120},
            metrics={"media_d_motor": r["m_eng"], "media_d_sim": r["m_sim"], "error": err,
                     "mediana_abs_dif_cagr_pp": med_cagr, "mediana_abs_dif_caida_pp": med_dd},
            returns=pd.Series(dtype=float),
        )  # fmt: skip
    valid = [r for r in rows if r["ok"]]
    max_err = max(r["err"] for r in valid)
    threshold = max(MIN_THRESHOLD, 2 * max_err)

    lines = [
        f"# Validación diferencial con 75 ventanas de 10 años — {as_of.date()}",
        "",
        "Generado por `scripts/validacion_diferencial_ventanas.py` (familia `validacion_motor`), "
        "preregistrado en `docs/plan_hito_1_4.md` §6.2 bis antes de ejecutarlo. Mezcla moderada "
        "con límites, fracciones, 100 € + 250 €/mes; ventanas de 120 meses que empiezan cada mes "
        f"de {windows[0][0]} a {windows[-1][0]} (muy solapadas, no independientes). Δ = patrimonio "
        "final frente a la variante actual en la misma ventana. Datos por ventana: "
        f"`{out_csv.name}`.",
        "",
        f"**Mayor error diferencial** (variantes que cumplen la tolerancia absoluta): "
        f"{pct(max_err)}. **Umbral de adopción:** **{pct(threshold).lstrip('+')}** del "
        f"patrimonio{' — SUPERA EL 2 %: paro y lo planteo' if threshold > STOP_THRESHOLD else ''}.",
        "",
        "| Variante | Media Δ motor | Media Δ simulador | Error | P10-P90 motor | P10-P90 "
        "simulador | Ventanas con Δ > 0 (motor / sim.) | Correlación | Mediana abs. dif. CAGR "
        "(pp) | Mediana abs. dif. caída (pp) | Tolerancia 1.2 |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        if r["v"].name == "actual":
            lines.append(f"| actual | — | — | — | — | — | — | — | {r['med_cagr']:.3f} | "
                         f"{r['med_dd']:.2f} | {'pasa' if r['ok'] else 'FALLA'} |")  # fmt: skip
            continue
        lines.append(
            f"| {r['v'].name} | {pct(r['m_eng'])} | {pct(r['m_sim'])} | "
            f"{pct(r['err']).lstrip('+')} | {pct(r['q_eng'][0])} a {pct(r['q_eng'][1])} | "
            f"{pct(r['q_sim'][0])} a {pct(r['q_sim'][1])} | {r['pos_eng']:.0%} / "
            f"{r['pos_sim']:.0%} | {r['corr']:.2f} | {r['med_cagr']:.3f} | {r['med_dd']:.2f} | "
            f"{'pasa' if r['ok'] else 'FALLA'} |"
        )
    lines += ["", "## Notas", ""]
    out = REPO_ROOT / "docs" / "calidad" / f"{as_of.date()}_validacion_diferencial_ventanas.md"
    out.write_text("\n".join(lines) + "\n")
    print(out)
    for r in rows:
        print(f"{r['v'].name:22s} Δmotor {r['m_eng'] * 100:+.2f} %  Δsim {r['m_sim'] * 100:+.2f} %"
              f"  error {r['err'] * 100:.2f} %  corr {r['corr']:.2f}  CAGR {r['med_cagr']:.3f}"
              f"  caída {r['med_dd']:.2f}  {'pasa' if r['ok'] else 'FALLA'}")  # fmt: skip
    print(f"umbral {threshold * 100:.2f} %")
    return out


if __name__ == "__main__":
    main()
