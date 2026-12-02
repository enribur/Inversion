"""Adaptador de Eurostat (API SDMX 2.1, SDMX-CSV, sin clave). Docs: docs/fuentes/eurostat.md.

Un dataset = una serie (código de dataset de Eurostat + clave de dimensiones), cargada en
`macro_observation`. Eurostat no conserva vintages: la carga histórica es `pit_aproximado`.
"""

from __future__ import annotations

import io
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import polars as pl
from pydantic import Field, field_validator

from inversion.core.config import FrozenModel, _load_yaml, config_dir
from inversion.ingest.known_at import PERIOD_LAG_RULES, PeriodLagRule
from inversion.ingest.periods import MacroObs, macro_frame, parse_period
from inversion.providers.base import RawContext, Request

PROVIDER = "eurostat"
_KEY_RE = re.compile(r"^[A-Za-z0-9_]+(\.[A-Za-z0-9_]+)*$")
# Marcas de Eurostat que indican un valor no definitivo.
ESTIMATE_FLAGS = frozenset({"e", "p", "f"})
META_COLUMNS = frozenset(
    {"DATAFLOW", "LAST UPDATE", "TIME_PERIOD", "OBS_VALUE", "OBS_FLAG", "CONF_STATUS"}
)


class EurostatFormatError(ValueError):
    pass


class EurostatSeries(FrozenModel):
    code: str = Field(pattern=r"^[A-Z0-9_]+$")
    dataset: str = Field(pattern=r"^[a-z0-9_]+$")
    key: str
    start: str
    unit: str
    rule: str

    @field_validator("key")
    @classmethod
    def _key(cls, v: str) -> str:
        if not _KEY_RE.match(v):
            raise ValueError(f"clave SDMX no válida: {v}")
        return v

    @field_validator("start")
    @classmethod
    def _start(cls, v: str) -> str:
        parse_period(v)
        return v

    @field_validator("rule")
    @classmethod
    def _rule(cls, v: str) -> str:
        if v not in PERIOD_LAG_RULES:
            raise ValueError(f"regla desconocida: {v}")
        return v


def load_eurostat_series(path: Path | None = None) -> tuple[EurostatSeries, ...]:
    raw = _load_yaml(path or config_dir() / "series.yaml")
    if not isinstance(raw, dict) or "eurostat" not in raw:
        raise ValueError("series.yaml sin sección eurostat")
    return tuple(EurostatSeries.model_validate(s) for s in raw["eurostat"])


def _period_param(since: date, quarterly: bool) -> str:
    if quarterly:
        return f"{since.year}-Q{(since.month - 1) // 3 + 1}"
    return f"{since.year}-{since.month:02d}"


@dataclass(frozen=True)
class EurostatAdapter:
    series: EurostatSeries
    base_url: str
    provider: str = PROVIDER
    table: str = "macro_observation"
    approximate_history: bool = True

    @property
    def dataset(self) -> str:
        return self.series.code

    @property
    def rule(self) -> PeriodLagRule:
        return PERIOD_LAG_RULES[self.series.rule]

    def watermark_filter(self) -> dict[str, object]:
        return {"series_code": self.series.code}

    def request(self, since: date | None) -> Request:
        quarterly = "Q" in self.series.start
        start = self.series.start
        if since is not None and since > parse_period(self.series.start)[0]:
            start = _period_param(since, quarterly)
        return Request(
            url=f"{self.base_url}/{self.series.dataset}/{self.series.key}",
            params={"format": "SDMX-CSV", "startPeriod": start},
            ext="csv",
        )

    def transform(self, content: bytes, ctx: RawContext) -> pl.DataFrame:
        obs: list[MacroObs] = []
        if content.strip():
            df = pl.read_csv(io.BytesIO(content), infer_schema=False)
            missing = {"TIME_PERIOD", "OBS_VALUE", "OBS_FLAG"} - set(df.columns)
            if missing:
                raise EurostatFormatError(f"faltan columnas {sorted(missing)}")
            dims = [c for c in df.columns if c not in META_COLUMNS and c != "freq"]
            series_keys = df.select(dims).unique()
            if series_keys.height > 1:
                raise EurostatFormatError(f"la respuesta mezcla {series_keys.height} series")
            for row in df.iter_rows(named=True):
                raw_value = (row["OBS_VALUE"] or "").strip()
                if not raw_value:
                    continue  # observación no disponible (p. ej., confidencial)
                try:
                    value = float(raw_value)
                except ValueError as exc:
                    raise EurostatFormatError(f"valor no numérico: {raw_value!r}") from exc
                flag = (row["OBS_FLAG"] or "").strip()
                obs.append(
                    MacroObs(
                        period=row["TIME_PERIOD"],
                        value=value,
                        official=not (set(flag) & ESTIMATE_FLAGS),
                        note=f"OBS_FLAG={flag}" if flag else None,
                        record_id=f"{self.series.dataset}.{self.series.key}:{row['TIME_PERIOD']}",
                    )
                )
        start = parse_period(self.series.start)[0]
        frame = macro_frame(
            obs,
            series_code=self.series.code,
            unit=self.series.unit,
            rule=self.rule,
            source=PROVIDER,
        )
        return frame.filter(pl.col("valid_from") >= start)


def eurostat_adapters(
    base_url: str, series: tuple[EurostatSeries, ...] | None = None
) -> list[EurostatAdapter]:
    return [EurostatAdapter(s, base_url) for s in (series or load_eurostat_series())]
