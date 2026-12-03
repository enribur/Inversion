"""Validación diferencial: ¿reproduce el simulador la DIFERENCIA entre variantes? (plan 1.4, §6.2).

Familia `validacion_motor`. Mezcla moderada con límites, 2010-10 a 2026-11, 100 € + 250 €/mes, con
fracciones. Para cada variante operativa, la diferencia de patrimonio final frente a la actual
(tarifa fija, compra mensual, liquidez en efectivo) en el motor y en el simulador. Preregistrado en
el plan (fallo 7): umbral de adopción = el mayor entre el 0,3 % y dos veces el mayor error
diferencial medido. Cada variante debe cumplir además las tolerancias absolutas del hito 1.2.
Escribe docs/calidad/<fecha>_validacion_diferencial.md.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path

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


@dataclass(frozen=True)
class Variant:
    name: str
    mix: Mix
    tariff: str = "ibkr_fija"
    min_order: float = 0.0


VARIANTS = [
    Variant("actual", MODERADO),
    Variant("umbral_1000", MODERADO, min_order=1000.0),
    Variant("monetario", MODERADO_MON),
    Variant("escalonada", MODERADO, tariff="ibkr_escalonada"),
    Variant("escalonada_umbral_500", MODERADO, tariff="ibkr_escalonada", min_order=500.0),
]


def pct(x: float, d: int = 2) -> str:
    return f"{x * 100:.{d}f} %".replace(".", ",")


def eur(x: float) -> str:
    return f"{x:,.0f} €".replace(",", ".")


def main() -> Path:
    require_clean_tree()
    as_of = datetime.now(UTC)
    engine = sa.create_engine(os.environ["INVERSION_DATABASE_URL"])
    reader = SqlPitReader(engine, metadata)
    tracker = MlflowTracker(os.environ["MLFLOW_TRACKING_URI"], engine, FAMILY,
                            f"as_of={as_of.isoformat(timespec='seconds')}")  # fmt: skip
    history = load_history(engine, reader, as_of)
    ids = symbol_ids(engine, list(SYMBOLS.values()))
    cls = {k: ids[s] for k, s in SYMBOLS.items()}
    market = load_market(engine, list(cls.values()), date(2009, 1, 1), V.END)
    hs = V.half_spreads(load_costs(), market, cls, market.sessions(V.START, V.END))

    comps: dict[str, V.EngineComparison] = {}
    for v in VARIANTS:
        res = V.engine_run(market, reader, cls, v.mix, tracker, fractional=True, limits=True,
                           configuracion=f"validacion_diferencial:{v.name}", tariff=v.tariff,
                           min_order=v.min_order)  # fmt: skip
        comps[v.name] = V.compare(history, v.mix, res, hs, v.name, limits=True, tariff=v.tariff,
                                  min_order=v.min_order)  # fmt: skip
    base = comps["actual"]
    rows = []
    for v in VARIANTS:
        c = comps[v.name]
        d_eng = c.final_engine / base.final_engine - 1
        d_sim = c.final_sim / base.final_sim - 1
        rows.append((v, c, d_eng, d_sim, abs(d_sim - d_eng)))
        tracker.record_series(
            configuracion=f"validacion_diferencial:{v.name}",
            variante="simulador",
            params={**V.params_of(v.mix), "tarifa": v.tariff, "umbral": v.min_order},
            metrics={"cagr_motor": c.cagr_engine, "cagr_sim": c.cagr_sim,
                     "dif_patrimonio_motor": d_eng, "dif_patrimonio_sim": d_sim},
            returns=pd.Series(dtype=float),
        )  # fmt: skip
    err = max(r[4] for r in rows)
    threshold = max(MIN_THRESHOLD, 2 * err)
    ok_abs = all(r[1].passes for r in rows)

    lines = [
        f"# Validación diferencial de las variantes operativas — {as_of.date()}",
        "",
        "Generado por `scripts/validacion_diferencial.py` (familia `validacion_motor`), "
        "preregistrado en `docs/plan_hito_1_4.md` (§6.2 y fallo 7). Mezcla moderada con límites, "
        f"{V.START} a {V.END}, 100 € + 250 €/mes, con fracciones. La diferencia es la del "
        "patrimonio final frente a la opción actual (tarifa fija, compra mensual, efectivo).",
        "",
        f"**Tolerancias absolutas del 1.2:** {'todas pasan' if ok_abs else 'ALGUNA FALLA'}. "
        f"**Mayor error diferencial:** {pct(err)}. **Umbral de adopción** (el mayor entre el 0,3 % "
        f"y dos veces el error): **{pct(threshold)}** del patrimonio.",
        "",
        "| Variante | CAGR motor | CAGR simulador | Dif. (pp) | Patrimonio final motor | "
        "Patrimonio final simulador | Δ motor | Δ simulador | Error diferencial | 1.2 |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for v, c, d_eng, d_sim, e in rows:
        lines.append(
            f"| {v.name} | {pct(c.cagr_engine)} | {pct(c.cagr_sim)} | {c.cagr_diff_pp:+.3f} | "
            f"{eur(c.final_engine)} | {eur(c.final_sim)} | {pct(d_eng)} | {pct(d_sim)} | "
            f"{pct(e)} | {'pasa' if c.passes else 'FALLA'} |"
        )
    lines += ["", "## Notas", ""]
    out = REPO_ROOT / "docs" / "calidad" / f"{as_of.date()}_validacion_diferencial.md"
    out.write_text("\n".join(lines) + "\n")
    print(out)
    for v, c, d_eng, d_sim, e in rows:
        print(f"{v.name:22s} Δmotor {d_eng * 100:+.2f} %  Δsim {d_sim * 100:+.2f} %  "
              f"error {e * 100:.2f} %  1.2 {'pasa' if c.passes else 'FALLA'}")  # fmt: skip
    print(f"umbral {threshold * 100:.2f} %")
    return out


if __name__ == "__main__":
    main()
