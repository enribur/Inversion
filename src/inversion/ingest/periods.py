"""Periodos de estadísticas (mensuales y trimestrales) y filas de `macro_observation`.

Convención: `valid_from` = primer día del periodo y `valid_to` = último día.
"""

from __future__ import annotations

import re
from calendar import monthrange
from dataclasses import dataclass
from datetime import date

import polars as pl

from inversion.core.enums import Naturaleza, QualityFlag
from inversion.ingest.known_at import PeriodLagRule

_MONTH = re.compile(r"^(\d{4})-(\d{2})$")
_QUARTER = re.compile(r"^(\d{4})-Q([1-4])$")
HISTORY_NOTE = "histórico sin vintages: known_at = fin de periodo + retraso conservador"


class PeriodFormatError(ValueError):
    pass


def month_period(year: int, month: int) -> tuple[date, date]:
    if not 1 <= month <= 12:
        raise PeriodFormatError(f"mes no válido: {year}-{month}")
    return date(year, month, 1), date(year, month, monthrange(year, month)[1])


def parse_period(text: str) -> tuple[date, date]:
    """'2026-09' → (01-09-2026, 30-09-2026); '2026-Q3' → (01-07-2026, 30-09-2026)."""
    if m := _MONTH.match(text):
        return month_period(int(m.group(1)), int(m.group(2)))
    if m := _QUARTER.match(text):
        year, q = int(m.group(1)), int(m.group(2))
        return month_period(year, 3 * q - 2)[0], month_period(year, 3 * q)[1]
    raise PeriodFormatError(f"periodo no reconocido: {text!r}")


@dataclass(frozen=True)
class MacroObs:
    period: str
    value: float
    official: bool  # False → `estimacion` (avance, provisional, estimado)
    note: str | None
    record_id: str


def macro_frame(
    observations: list[MacroObs], *, series_code: str, unit: str, rule: PeriodLagRule, source: str
) -> pl.DataFrame:
    """Filas de `macro_observation` con el `known_at` de la carga histórica (`pit_aproximado`)."""
    rows = []
    for o in observations:
        start, end = parse_period(o.period)
        notes = [n for n in (o.note, HISTORY_NOTE) if n]
        rows.append(
            {
                "series_code": series_code,
                "valid_from": start,
                "valid_to": end,
                "value": o.value,
                "unit": unit,
                "known_at": rule.known_at(end),
                "naturaleza": (Naturaleza.HECHO if o.official else Naturaleza.ESTIMACION).value,
                "quality_flag": QualityFlag.PIT_APROXIMADO.value,
                "quality_note": "; ".join(notes),
                "source": source,
                "source_record_id": o.record_id,
            }
        )
    schema: dict[str, pl.DataType] = {
        "series_code": pl.String(),
        "valid_from": pl.Date(),
        "valid_to": pl.Date(),
        "value": pl.Float64(),
        "unit": pl.String(),
        "known_at": pl.Datetime("us", "UTC"),
        "naturaleza": pl.String(),
        "quality_flag": pl.String(),
        "quality_note": pl.String(),
        "source": pl.String(),
        "source_record_id": pl.String(),
    }
    return pl.DataFrame(rows, schema=schema)
