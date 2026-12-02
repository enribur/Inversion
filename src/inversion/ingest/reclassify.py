"""Reclasificación de naturaleza del hito 0.9 (docs/plan_hito_0_9.md §5).

Ejecución única e idempotente: `uv run python -m inversion.ingest.reclassify`. Los adaptadores ya
emiten `estimacion` para estas series; esto corrige lo cargado antes, con versiones nuevas.
"""

from __future__ import annotations

import os
from datetime import UTC, datetime

import sqlalchemy as sa

from inversion.core.enums import Naturaleza
from inversion.ingest.load import reclassify_naturaleza

TARGETS: tuple[tuple[str, dict[str, object], str], ...] = (
    ("long_history_series", {"series_code": "AQR_TSMOM"}, "backtest de investigación de AQR"),
    ("long_history_series", {"series_code": "AQR_TSMOM_CM"}, "backtest de investigación de AQR"),
    ("long_history_series", {"series_code": "AQR_TSMOM_EQ"}, "backtest de investigación de AQR"),
    ("long_history_series", {"series_code": "AQR_TSMOM_FI"}, "backtest de investigación de AQR"),
    ("long_history_series", {"series_code": "AQR_TSMOM_FX"}, "backtest de investigación de AQR"),
    ("yield_curve", {"curve_code": "EA_ALL"}, "curva del BCE: ajuste Svensson"),
    ("yield_curve", {"curve_code": "EA_AAA"}, "curva del BCE: ajuste Svensson"),
    ("yield_curve", {"curve_code": "DE_BUND_ZERO"}, "cupón cero del Bundesbank: ajuste Svensson"),
)


def run(engine: sa.Engine, as_of: datetime) -> dict[str, int]:
    out = {}
    with engine.begin() as conn:
        for table, filters, reason in TARGETS:
            label = f"{table}:{next(iter(filters.values()))}"
            out[label] = reclassify_naturaleza(
                conn, table, dict(filters), Naturaleza.ESTIMACION, as_of=as_of, reason=reason
            )
    return out


def main() -> None:
    engine = sa.create_engine(os.environ["INVERSION_DATABASE_URL"])
    for label, n in run(engine, datetime.now(UTC)).items():
        print(f"{label}: {n} filas reclasificadas")


if __name__ == "__main__":
    main()
