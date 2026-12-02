"""Adaptador de FRED/ALFRED (Fed de St. Louis, clave gratuita). Docs: docs/fuentes/fred.md.

Se piden **todos los vintages** de cada serie (`realtime_start=1776-07-04` a `9999-12-31`) y cada
fila de ALFRED (observación + periodo de validez en tiempo real) es una versión:
`known_at` = inicio del vintage al final del día en St. Louis (conservador). Se carga con
`load_vintages` (`vintages = True`).

Observaciones cuya primera versión en ALFRED llega mucho después del periodo (series añadidas
a ALFRED con historia anterior): su primera publicación real se desconoce. Esa primera versión
se fecha con fin de periodo + retraso y se marca `pit_aproximado` (valor revisado de entonces).

Series **diarias** (tipos de mercado): la API limita a 2.000 las fechas de vintage por petición y
estas series tienen más de 5.000, así que se piden **sin vintages** (valores actuales) y se cargan
en modo histórico (`approximate_history`), como Eurostat: la carga inicial fecha cada dato con
observación + 4 días hábiles a las 23:59 de St. Louis y lo marca `pit_aproximado`; después,
`known_at` = instante de descarga. Medido en ALFRED (DGS10, 2019-2026): 1.932 de 1.938 datos se
publican en ≤ 2 días hábiles y todos en ≤ 4; solo 3 revisiones, de 0,01 puntos.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo

import polars as pl
from pydantic import Field

from inversion.core.config import FrozenModel, _load_yaml, config_dir
from inversion.core.enums import Naturaleza, QualityFlag
from inversion.ingest.periods import HISTORY_NOTE, month_period
from inversion.providers.base import RawContext, Request

PROVIDER = "fred"
ALFRED_START = "1776-07-04"
ALFRED_END = "9999-12-31"
ST_LOUIS = ZoneInfo("America/Chicago")
END_OF_DAY = time(23, 59)
APPROX_NOTE = "primera versión de ALFRED muy posterior al periodo: known_at aproximado"


@dataclass(frozen=True)
class FrequencyRule:
    """Retraso para fechar versiones aproximadas y umbral para detectarlas."""

    approx_lag_days: int
    detect_after_days: int


FREQUENCY_RULES: dict[str, FrequencyRule] = {
    "m": FrequencyRule(approx_lag_days=45, detect_after_days=120),
    "q": FrequencyRule(approx_lag_days=100, detect_after_days=200),
}


DAILY_PUBLICATION_WEEKDAYS = 4


class FredFormatError(ValueError):
    pass


class FredSeries(FrozenModel):
    code: str = Field(pattern=r"^[A-Z0-9_]+$")
    fred_id: str = Field(pattern=r"^[A-Z0-9]+$")
    frequency: Literal["d", "m", "q"]
    unit: str


def load_fred_series(path: Path | None = None) -> tuple[FredSeries, ...]:
    raw = _load_yaml(path or config_dir() / "series.yaml")
    if not isinstance(raw, dict) or "fred" not in raw:
        raise ValueError("series.yaml sin sección fred")
    return tuple(FredSeries.model_validate(s) for s in raw["fred"])


def vintage_known_at(realtime_start: date) -> datetime:
    return datetime.combine(realtime_start, END_OF_DAY, tzinfo=ST_LOUIS).astimezone(ZoneInfo("UTC"))


def daily_known_at(obs_date: date) -> datetime:
    """Regla conservadora para series diarias sin vintages: + 4 días hábiles, 23:59 St. Louis."""
    day, left = obs_date, DAILY_PUBLICATION_WEEKDAYS
    while left:
        day += timedelta(days=1)
        if day.weekday() < 5:
            left -= 1
    return vintage_known_at(day)


def period_bounds(obs_date: date, frequency: str) -> tuple[date, date]:
    if frequency == "d":
        return obs_date, obs_date
    if frequency == "m":
        return month_period(obs_date.year, obs_date.month)
    if obs_date.month not in (1, 4, 7, 10) or obs_date.day != 1:
        raise FredFormatError(f"fecha trimestral no válida: {obs_date}")
    return obs_date, month_period(obs_date.year, obs_date.month + 2)[1]


@dataclass(frozen=True)
class FredAdapter:
    series: FredSeries
    base_url: str
    # None: la petición se construye sin clave (tests, reproceso). Fuera del repr: es un secreto.
    api_key: str | None = field(default=None, repr=False)
    provider: str = PROVIDER
    table: str = "macro_observation"

    @property
    def dataset(self) -> str:
        return self.series.code

    @property
    def vintages(self) -> bool:
        """Mensuales y trimestrales: todos los vintages (`load_vintages`)."""
        return self.series.frequency != "d"

    @property
    def approximate_history(self) -> bool:
        """Diarias: sin vintages (límite de la API), modo histórico del runner."""
        return not self.vintages

    def watermark_filter(self) -> dict[str, object]:
        return {"series_code": self.series.code}

    def request(self, since: date | None) -> Request:
        params = {"series_id": self.series.fred_id, "file_type": "json"}
        if self.vintages:
            params |= {"realtime_start": ALFRED_START, "realtime_end": ALFRED_END}
        if since is not None:
            # Filtra por fecha de observación (no de vintage): trae todas las versiones de las
            # observaciones recientes, que es donde se concentran las revisiones.
            params["observation_start"] = since.isoformat()
        if self.api_key:
            params["api_key"] = self.api_key
        return Request(url=f"{self.base_url}/series/observations", params=params, ext="json")

    def transform(self, content: bytes, ctx: RawContext) -> pl.DataFrame:
        try:
            doc = json.loads(content)
        except json.JSONDecodeError as exc:
            raise FredFormatError("respuesta no es JSON") from exc
        if not isinstance(doc, dict) or "observations" not in doc:
            raise FredFormatError(f"respuesta sin observaciones: {str(doc)[:200]}")
        observations = doc["observations"]
        if int(doc.get("count", len(observations))) > len(observations):
            raise FredFormatError("respuesta truncada (count > observaciones): hace falta paginar")
        if not self.vintages:
            return self._transform_current(observations)
        rule = FREQUENCY_RULES[self.series.frequency]
        first_vintage: dict[date, date] = {}
        parsed: list[tuple[date, date, float]] = []
        for o in observations:
            raw_value = str(o.get("value", "")).strip()
            obs_date = date.fromisoformat(o["date"])
            start = date.fromisoformat(o["realtime_start"])
            first_vintage[obs_date] = min(first_vintage.get(obs_date, start), start)
            if raw_value in {"", "."}:
                continue  # sin valor en ese vintage
            try:
                parsed.append((obs_date, start, float(raw_value)))
            except ValueError as exc:
                raise FredFormatError(f"valor no numérico: {raw_value!r}") from exc
        rows = []
        for obs_date, start, value in parsed:
            p_start, p_end = period_bounds(obs_date, self.series.frequency)
            known_at = vintage_known_at(start)
            flag, note, nat = QualityFlag.OK.value, None, Naturaleza.HECHO.value
            is_first = start == first_vintage[obs_date]
            if is_first and (start - p_end).days > rule.detect_after_days:
                approx = p_end + timedelta(days=rule.approx_lag_days)
                known_at = datetime.combine(approx, END_OF_DAY, tzinfo=ST_LOUIS).astimezone(
                    ZoneInfo("UTC")
                )
                flag, note = QualityFlag.PIT_APROXIMADO.value, APPROX_NOTE
            rows.append(
                {
                    "series_code": self.series.code,
                    "valid_from": p_start,
                    "valid_to": p_end,
                    "value": value,
                    "unit": self.series.unit,
                    "known_at": known_at,
                    "naturaleza": nat,
                    "quality_flag": flag,
                    "quality_note": note,
                    "source": PROVIDER,
                    "source_record_id": f"{self.series.fred_id}:{obs_date}:{start}",
                }
            )
        return pl.DataFrame(rows, schema=SCHEMA)

    def _transform_current(self, observations: list[dict[str, object]]) -> pl.DataFrame:
        rows = []
        seen: set[date] = set()
        for o in observations:
            obs_date = date.fromisoformat(str(o["date"]))
            if obs_date in seen:
                raise FredFormatError(
                    f"varias versiones de {obs_date} en una petición sin vintages"
                )
            seen.add(obs_date)
            raw_value = str(o.get("value", "")).strip()
            if raw_value in {"", "."}:
                continue
            try:
                value = float(raw_value)
            except ValueError as exc:
                raise FredFormatError(f"valor no numérico: {raw_value!r}") from exc
            rows.append(
                {
                    "series_code": self.series.code,
                    "valid_from": obs_date,
                    "valid_to": obs_date,
                    "value": value,
                    "unit": self.series.unit,
                    "known_at": daily_known_at(obs_date),
                    "naturaleza": Naturaleza.HECHO.value,
                    "quality_flag": QualityFlag.PIT_APROXIMADO.value,
                    "quality_note": HISTORY_NOTE,
                    "source": PROVIDER,
                    "source_record_id": f"{self.series.fred_id}:{obs_date}",
                }
            )
        return pl.DataFrame(rows, schema=SCHEMA)


SCHEMA: dict[str, pl.DataType] = {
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


def fred_adapters(
    base_url: str, series: tuple[FredSeries, ...] | None = None, api_key: str | None = None
) -> list[FredAdapter]:
    return [FredAdapter(s, base_url, api_key) for s in (series or load_fred_series())]
