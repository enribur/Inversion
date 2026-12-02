"""Validación de la caída diaria con recorridos por mes (plan 1.3 §3, familia `validacion_motor`).

Preregistrada en docs/plan_hito_1_3.md: con el 60/40 y la cartera permanente (ya vistos), la caída
diaria que reconstruye el simulador con la historia real de 2010-10 a 2026-11 frente a la del motor
diario; tolerancia 2 pp. Información: la misma medida con los sustitutos en vez de los ETFs.
Escribe docs/calidad/<fecha>_recorridos.md.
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
from inversion.simulation.daily import build_shapes, coverage, daily_sources
from inversion.simulation.inputs import load_history
from inversion.validation.tracking import MlflowTracker

SYMBOLS = {"rv": "EUNL.XETRA", "bonos": "SXRP.XETRA", "oro": "4GLD.XETRA"}


def pct(x: float) -> str:
    return f"{x * 100:.1f} %".replace(".", ",")


def main() -> Path:
    require_clean_tree()
    as_of = datetime.now(UTC)
    engine = sa.create_engine(os.environ["INVERSION_DATABASE_URL"])
    reader = SqlPitReader(engine, metadata)
    tracker = MlflowTracker(
        os.environ["MLFLOW_TRACKING_URI"], engine, "validacion_motor",
        f"as_of={as_of.isoformat(timespec='seconds')}",
    )  # fmt: skip
    history = load_history(engine, reader, as_of)
    ids = symbol_ids(engine, list(SYMBOLS.values()))
    cls = {k: ids[s] for k, s in SYMBOLS.items()}
    market = load_market(engine, list(cls.values()), date(2007, 1, 1), V.END)
    months = pd.DatetimeIndex(history.returns.index)
    sources = daily_sources(reader, as_of, market, cls)
    shapes = build_shapes(months, sources)
    proxies = build_shapes(months, V.without_etfs(sources))
    hs = V.half_spreads(load_costs(), market, cls, market.sessions(V.START, V.END))

    checks = []
    for mix in V.VALIDATION_MIXES:
        res = V.engine_run(market, reader, cls, mix, tracker, fractional=True, capital=100_000.0)
        for label, sh in (("ETFs", shapes), ("sustitutos", proxies)):
            c = V.daily_check(history, sh, mix, hs, res, label)
            checks.append(c)
            tracker.record_series(
                configuracion=f"caida_diaria_recorridos:{mix.name}",
                variante=label,
                params={**V.params_of(mix), "capital": 100_000, "tolerancia_pp": V.DAILY_TOL_PP},
                metrics={"caida_motor": c.engine_daily, "caida_simulador": c.sim_daily,
                         "caida_mensual_simulador": c.sim_monthly, "dif_pp": c.diff_pp},
                returns=pd.Series(dtype=float),
            )  # fmt: skip

    cov = coverage(shapes, months)
    lines = [
        f"# Caída diaria con recorridos por mes: validación — {as_of.date()}",
        "",
        "Generado por `scripts/validacion_recorridos.py` (familia `validacion_motor`), "
        "preregistrado "
        "en `docs/plan_hito_1_3.md` §3. 100.000 € sin aportaciones, aportaciones con banda, "
        f"{V.START} a {V.END}. Tolerancia: {V.DAILY_TOL_PP:.0f} pp frente al motor diario, con los "
        "ETFs. La fila de sustitutos es información (cuánto se equivocan en este periodo).",
        "",
        "| Mezcla | Recorridos | Caída diaria motor | Caída diaria simulador | Dif. (pp) | "
        "Caída mensual simulador | Resultado |",
        "|---|---|---|---|---|---|---|",
    ]
    for c in checks:
        verdict = ("pasa" if c.passes else "FALLA") if c.shapes == "ETFs" else "información"
        lines.append(
            f"| {c.mix} | {c.shapes} | {pct(c.engine_daily)} | {pct(c.sim_daily)} | "
            f"{c.diff_pp:+.2f} | {pct(c.sim_monthly)} | {verdict} |"
        )
    lines += ["", "## Fuentes de los recorridos por clase", "",
              "| Clase | Fuente | Meses | Desde | Hasta |", "|---|---|---|---|---|"]  # fmt: skip
    for _, row in cov.iterrows():
        lines.append(f"| {row['clase']} | {row['fuente']} | {row['meses']} | "
                     f"{row['desde']:%Y-%m} | {row['hasta']:%Y-%m} |")  # fmt: skip
    lines += ["", "## Notas", ""]
    out = REPO_ROOT / "docs" / "calidad" / f"{as_of.date()}_recorridos.md"
    out.write_text("\n".join(lines) + "\n")
    print(out)
    for c in checks:
        print(c.mix, c.shapes, f"{c.diff_pp:+.2f} pp", "pasa" if c.passes else "FALLA")
    return out


if __name__ == "__main__":
    main()
