"""Bundesbank: curva cupón cero de la deuda federal alemana (Svensson), mensual desde 1972-09, y
tipo del dinero a un día en Fráncfort (SU0101, media mensual 1959-12 a 2012-05), que es la liquidez
en DEM/EUR antes del EONIA (1999), y fixing diario del oro en la Bolsa de Fráncfort (DM por kg de
oro fino, 1968-06-18 a 1998-12-31; hito 1.1), que es el oro antes de 1999.

API SDMX (`format=sdmx_csv`): separador ";", columnas `TIME_PERIOD` ("1972-09") y `OBS_VALUE` (%).
El valor mensual es el de **fin de mes** (comprobado: coincide con el último día hábil de la serie
diaria en 10 y 11-2026). Se guarda en `yield_curve` con `valid_from` = último día del mes.

Sin vintages: la carga histórica usa fin de mes + 5 días (`pit_aproximado`); después, el instante
de descarga. Docs: docs/fuentes/bundesbank.md.
"""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass
from datetime import date, time
from pathlib import Path
from typing import Literal

import polars as pl
from pydantic import Field

from inversion.core.config import FrozenModel, _load_yaml, config_dir
from inversion.core.enums import Naturaleza, QualityFlag
from inversion.ingest.known_at import PeriodLagRule
from inversion.ingest.periods import HISTORY_NOTE, PeriodFormatError, parse_period
from inversion.providers.base import RawContext, Request

PROVIDER = "bundesbank"
BUNDESBANK_RULE = PeriodLagRule(5, time(23, 59), "Europe/Berlin", "Bundesbank: fin de mes + 5 días")
NOTE = "curva cupón cero de la deuda federal alemana; valor de fin de mes"


class BundesbankFormatError(ValueError):
    pass


class BundesbankSeries(FrozenModel):
    code: str = Field(pattern=r"^[A-Z0-9_]+$")
    key: str  # p. ej., BBSIS/M.I.ZST.ZI.EUR.S1311.B.A604.R02XX.R.A.A._Z._Z.A
    tenor_months: int | None = Field(default=None, gt=0)  # solo curvas
    kind: Literal["curve", "rate", "index"] = "curve"
    currency: str | None = Field(default=None, pattern=r"^[A-Z]{3}$")  # solo índices
    end: str | None = (
        None  # "AAAA-MM": último mes que se carga (los posteriores los cubre otra fuente)
    )


def load_bundesbank_series(path: Path | None = None) -> tuple[BundesbankSeries, ...]:
    raw = _load_yaml(path or config_dir() / "series.yaml")
    if not isinstance(raw, dict) or "bundesbank" not in raw:
        raise ValueError("series.yaml sin sección bundesbank")
    return tuple(BundesbankSeries.model_validate(s) for s in raw["bundesbank"])


SCHEMA: dict[str, pl.DataType] = {
    "curve_code": pl.String(),
    "tenor_months": pl.Int32(),
    "valid_from": pl.Date(),
    "yield_pct": pl.Float64(),
    "known_at": pl.Datetime("us", "UTC"),
    "naturaleza": pl.String(),
    "quality_flag": pl.String(),
    "quality_note": pl.String(),
    "source": pl.String(),
    "source_record_id": pl.String(),
}


@dataclass(frozen=True)
class BundesbankCurveAdapter:
    spec: BundesbankSeries
    base_url: str
    provider: str = PROVIDER
    table: str = "yield_curve"
    approximate_history: bool = True

    @property
    def dataset(self) -> str:
        assert self.spec.tenor_months is not None
        return f"{self.spec.code}_{self.spec.tenor_months}m"

    def watermark_filter(self) -> dict[str, object]:
        return {"curve_code": self.spec.code, "tenor_months": self.spec.tenor_months}

    def request(self, since: date | None) -> Request:
        params = {"format": "sdmx_csv"}
        if since is not None:
            params["startPeriod"] = f"{since.year:04d}-{since.month:02d}"
        return Request(url=f"{self.base_url}/{self.spec.key}", params=params, ext="csv")

    def transform(self, content: bytes, ctx: RawContext) -> pl.DataFrame:
        del ctx
        text = content.decode("utf-8-sig")
        reader = csv.DictReader(io.StringIO(text), delimiter=";")
        if reader.fieldnames is None or not {"TIME_PERIOD", "OBS_VALUE"} <= set(reader.fieldnames):
            raise BundesbankFormatError("CSV del Bundesbank sin TIME_PERIOD/OBS_VALUE")
        rows = []
        for rec in reader:
            raw = (rec["OBS_VALUE"] or "").strip()
            if raw in {"", "."}:
                continue  # sin dato (no se inventa)
            try:
                _, end = parse_period(rec["TIME_PERIOD"].strip())
                value = float(raw)
            except (PeriodFormatError, ValueError) as exc:
                raise BundesbankFormatError(f"fila no reconocida: {rec}") from exc
            rows.append(
                {
                    "curve_code": self.spec.code,
                    "tenor_months": self.spec.tenor_months,
                    "valid_from": end,
                    "yield_pct": value,
                    "known_at": BUNDESBANK_RULE.known_at(end),
                    "naturaleza": Naturaleza.ESTIMACION.value,  # cupón cero de un ajuste Svensson
                    "quality_flag": QualityFlag.PIT_APROXIMADO.value,
                    "quality_note": f"{NOTE}; {HISTORY_NOTE}",
                    "source": PROVIDER,
                    "source_record_id": f"{self.spec.key}:{rec['TIME_PERIOD']}",
                }
            )
        return pl.DataFrame(rows, schema=SCHEMA)


RATE_SCHEMA: dict[str, pl.DataType] = {
    "rate_code": pl.String(),
    "valid_from": pl.Date(),
    "rate_pct": pl.Float64(),
    "known_at": pl.Datetime("us", "UTC"),
    "naturaleza": pl.String(),
    "quality_flag": pl.String(),
    "quality_note": pl.String(),
    "source": pl.String(),
    "source_record_id": pl.String(),
}
RATE_NOTE = (
    "tipo del dinero a un día en Fráncfort, media mensual no ponderada (Bundesbank); no oficial "
    "ni invertible por un particular: aproximación de la liquidez antes del EONIA"
)


@dataclass(frozen=True)
class BundesbankRateAdapter:
    """Tipo monetario mensual en `risk_free_rate`: una fila por mes, `valid_from` = fin de mes."""

    spec: BundesbankSeries
    base_url: str
    provider: str = PROVIDER
    table: str = "risk_free_rate"
    approximate_history: bool = True

    @property
    def dataset(self) -> str:
        return self.spec.code

    def watermark_filter(self) -> dict[str, object]:
        return {"rate_code": self.spec.code}

    def request(self, since: date | None) -> Request:
        params = {"format": "sdmx_csv"}
        if since is not None:
            params["startPeriod"] = f"{since.year:04d}-{since.month:02d}"
        if self.spec.end:
            params["endPeriod"] = self.spec.end
        return Request(url=f"{self.base_url}/{self.spec.key}", params=params, ext="csv")

    def transform(self, content: bytes, ctx: RawContext) -> pl.DataFrame:
        del ctx
        rows = []
        for period, value in _observations(content):
            if self.spec.end and period > self.spec.end:
                continue
            _, end = parse_period(period)
            rows.append(
                {
                    "rate_code": self.spec.code,
                    "valid_from": end,
                    "rate_pct": value,
                    "known_at": BUNDESBANK_RULE.known_at(end),
                    "naturaleza": Naturaleza.HECHO.value,
                    "quality_flag": QualityFlag.PIT_APROXIMADO.value,
                    "quality_note": f"{RATE_NOTE}; {HISTORY_NOTE}",
                    "source": PROVIDER,
                    "source_record_id": f"{self.spec.key}:{period}",
                }
            )
        return pl.DataFrame(rows, schema=RATE_SCHEMA)


def _observations(content: bytes, daily: bool = False) -> list[tuple[str, float]]:
    reader = csv.DictReader(io.StringIO(content.decode("utf-8-sig")), delimiter=";")
    if reader.fieldnames is None or not {"TIME_PERIOD", "OBS_VALUE"} <= set(reader.fieldnames):
        raise BundesbankFormatError("CSV del Bundesbank sin TIME_PERIOD/OBS_VALUE")
    out = []
    for rec in reader:
        raw = (rec["OBS_VALUE"] or "").strip()
        if raw in {"", "."}:
            continue  # sin dato (no se inventa)
        period = rec["TIME_PERIOD"].strip()
        try:
            date.fromisoformat(period) if daily else parse_period(period)
            out.append((period, float(raw)))
        except (PeriodFormatError, ValueError) as exc:
            raise BundesbankFormatError(f"fila no reconocida: {rec}") from exc
    return out


INDEX_SCHEMA: dict[str, pl.DataType] = {
    "index_code": pl.String(),
    "valid_from": pl.Date(),
    "valid_to": pl.Date(),
    "level": pl.Float64(),
    "return_type": pl.String(),
    "currency": pl.String(),
    "known_at": pl.Datetime("us", "UTC"),
    "naturaleza": pl.String(),
    "quality_flag": pl.String(),
    "quality_note": pl.String(),
    "source": pl.String(),
    "source_record_id": pl.String(),
}
GOLD_DAILY_RULE = PeriodLagRule(
    5, time(23, 59), "Europe/Berlin", "Bundesbank, serie diaria: día del dato + 5 días"
)
INDEX_NOTE = "fixing de la Bolsa de Fráncfort, kg de oro fino 999,9; serie cerrada en 1998"


@dataclass(frozen=True)
class BundesbankIndexAdapter:
    """Nivel diario (precio negociado) en `index_level_daily`. Serie histórica cerrada: sin
    vintages, `pit_aproximado` con el día del dato + 5 días."""

    spec: BundesbankSeries
    base_url: str
    provider: str = PROVIDER
    table: str = "index_level_daily"
    approximate_history: bool = True

    @property
    def dataset(self) -> str:
        return self.spec.code

    def watermark_filter(self) -> dict[str, object]:
        return {"index_code": self.spec.code}

    def request(self, since: date | None) -> Request:
        params = {"format": "sdmx_csv"}
        if since is not None:
            params["startPeriod"] = since.isoformat()
        return Request(url=f"{self.base_url}/{self.spec.key}", params=params, ext="csv")

    def transform(self, content: bytes, ctx: RawContext) -> pl.DataFrame:
        del ctx
        assert self.spec.currency is not None
        rows = []
        for period, value in _observations(content, daily=True):
            day = date.fromisoformat(period)
            if self.spec.end and period[:7] > self.spec.end:
                continue
            if value <= 0:
                raise BundesbankFormatError(f"nivel no positivo: {period} {value}")
            rows.append(
                {
                    "index_code": self.spec.code,
                    "valid_from": day,
                    "valid_to": day,
                    "level": value,
                    "return_type": "precio",
                    "currency": self.spec.currency,
                    "known_at": GOLD_DAILY_RULE.known_at(day),
                    "naturaleza": Naturaleza.HECHO.value,  # precio negociado
                    "quality_flag": QualityFlag.PIT_APROXIMADO.value,
                    "quality_note": f"{INDEX_NOTE}; {HISTORY_NOTE}",
                    "source": PROVIDER,
                    "source_record_id": f"{self.spec.key}:{period}",
                }
            )
        return pl.DataFrame(rows, schema=INDEX_SCHEMA)


BundesbankAdapter = BundesbankCurveAdapter | BundesbankRateAdapter | BundesbankIndexAdapter


def bundesbank_adapters(
    base_url: str, series: tuple[BundesbankSeries, ...] | None = None
) -> list[BundesbankAdapter]:
    out: list[BundesbankAdapter] = []
    for s in series or load_bundesbank_series():
        if s.kind == "rate":
            out.append(BundesbankRateAdapter(s, base_url))
        elif s.kind == "index":
            out.append(BundesbankIndexAdapter(s, base_url))
        else:
            out.append(BundesbankCurveAdapter(s, base_url))
    return out
