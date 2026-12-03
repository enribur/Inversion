"""Validación de los límites exteriores con el oro nuevo (8PSG), desde 2020-04 (plan 1.4, §6.1 y
docs/fuentes/instrumentos_1_4.md: «desde 2020-03 se repite con 8PSG»; primer mes completo 2020-04).

Lo demás, como `scripts/validacion_topes.py`:

Familia `validacion_motor`. Mezcla moderada (30 / 35 / 15 / 20, con España dentro de la renta
variable global: su dividendo no se valida aquí, como en el hito 1.2) con la política del titular y
los límites de `config/risk_limits.yaml` activados en los DOS lados, 2010-10 a 2026-11, 100 € + 250
€/mes, con fracciones y con títulos enteros. Tolerancias preregistradas (las del hito 1.2):
CAGR < 0,25 pp, caída máxima mensual < 2 pp, IRPF < 1 % del patrimonio final.
Información: la misma comparación sin límites, para ver cuánto mueven los límites cada lado.
Escribe docs/calidad/<fecha>_validacion_topes.md.
"""

from __future__ import annotations

import os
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
SYMBOLS = {"rv": "EUNL.XETRA", "bonos": "SXRP.XETRA", "oro": "8PSG.XETRA"}
WINDOW = (date(2020, 4, 1), V.END)
MODERADO = Mix("moderado_30_35_15_20", {"rv": 0.30, "bonos": 0.35, "oro": 0.15})


def pct(x: float) -> str:
    return f"{x * 100:.2f} %".replace(".", ",")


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
    hs = V.half_spreads(load_costs(), market, cls, market.sessions(*WINDOW))

    rows: list[tuple[str, V.EngineComparison]] = []
    for limits in (True, False):
        for frac in (True, False):
            res = V.engine_run(market, reader, cls, MODERADO, tracker, fractional=frac,
                               limits=limits, window=WINDOW,
                               configuracion=f"validacion_topes_8psg:{MODERADO.name}")  # fmt: skip
            variant = ("fracciones" if frac else "titulos_enteros") + (
                "_con_limites" if limits else "_sin_limites")  # fmt: skip
            c = V.compare(history, MODERADO, res, hs, variant, limits=limits, window=WINDOW)
            rows.append(("validación" if limits else "información", c))
            tracker.record_series(
                configuracion=f"validacion_topes_8psg:{MODERADO.name}",
                variante=f"simulador_{variant}",
                params={**V.params_of(MODERADO), "limites": limits, "fracciones": frac},
                metrics={"cagr_motor": c.cagr_engine, "cagr_sim": c.cagr_sim,
                         "dif_cagr_pp": c.cagr_diff_pp, "dif_caida_pp": c.dd_diff_pp,
                         "irpf_motor": c.tax_engine, "irpf_sim": c.tax_sim},
                returns=pd.Series(dtype=float),
            )  # fmt: skip

    ok = all(c.passes for kind, c in rows if kind == "validación")
    lines = [
        f"# Límites exteriores con 8PSG (desde 2020-04): simulador frente a motor — {as_of.date()}",
        "",
        "Generado por `scripts/validacion_topes_8psg.py` (familia `validacion_motor`), "
        "preregistrado en `docs/plan_hito_1_4.md` §6.1. Mezcla moderada 30 / 35 / 15 / 20 (España "
        f"dentro de la renta variable global), oro con 8PSG, {WINDOW[0]} a {WINDOW[1]}, 100 € + "
        "250 €/mes, política de aportaciones con banda. Tolerancias del hito 1.2: CAGR < 0,25 pp, "
        "caída mensual < 2 pp, IRPF < 1 % del patrimonio final.",
        "",
        f"**Resultado: {'PASA' if ok else 'FALLA'}.**",
        "",
        "| Tipo | Variante | CAGR motor | CAGR simulador | Dif. (pp) | Caída mensual motor | "
        "Caída simulador | Dif. (pp) | IRPF motor | IRPF simulador | Resultado |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for kind, c in rows:
        verdict = ("pasa" if c.passes else "FALLA") if kind == "validación" else "—"
        lines.append(
            f"| {kind} | {c.variant} | {pct(c.cagr_engine)} | {pct(c.cagr_sim)} | "
            f"{c.cagr_diff_pp:+.3f} | {pct(c.dd_engine_monthly)} | {pct(c.dd_sim)} | "
            f"{c.dd_diff_pp:+.2f} | {c.tax_engine:.0f} € | {c.tax_sim:.0f} € | {verdict} |"
        )
    lines += ["", "## Notas", ""]
    out = REPO_ROOT / "docs" / "calidad" / f"{as_of.date()}_validacion_topes_8psg.md"
    out.write_text("\n".join(lines) + "\n")
    print(out)
    for kind, c in rows:
        tax = f"IRPF {c.tax_engine:.0f}/{c.tax_sim:.0f}"
        print(kind, c.variant, f"CAGR {c.cagr_diff_pp:+.3f} pp, caída {c.dd_diff_pp:+.2f} pp,",
              tax, "pasa" if c.passes else "FALLA")  # fmt: skip
    return out


if __name__ == "__main__":
    main()
