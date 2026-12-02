"""Adaptador del BCE (ECB Data Portal, API SDMX en CSV, sin clave). Docs: docs/fuentes/ecb.md.

Datasets: tipos de cambio de referencia (`fx_rate_daily`), €STR y EONIA (`risk_free_rate`) y
curvas cupón cero del área euro (`yield_curve`).
"""

from __future__ import annotations

import io
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Literal

import polars as pl
from pydantic import Field

from inversion.core.config import FrozenModel, _load_yaml, config_dir
from inversion.core.enums import Naturaleza, QualityFlag
from inversion.ingest.known_at import (
    ECB_EONIA,
    ECB_ESTR,
    ECB_FX,
    ECB_YIELD_CURVE,
    PublicationRule,
)
from inversion.providers.base import RawContext, Request

PROVIDER = "ecb"
SOURCE = "ecb"
_KEY_RE = re.compile(r"^[A-Z0-9_]+/[A-Za-z0-9_.+]+$")
_TENOR_RE = re.compile(r"^SR_(\d+)([MY])$")
RATE_RULES: dict[str, PublicationRule] = {"estr": ECB_ESTR, "eonia": ECB_EONIA}


class EcbFormatError(ValueError):
    """La respuesta del BCE no tiene el formato esperado: no se carga nada."""


class EcbSeries(FrozenModel):
    code: str = Field(pattern=r"^[A-Z0-9_]+$")
    key: str
    start: date
    end: date | None = None
    rule: Literal["estr", "eonia"] | None = None


class EcbSeriesConfig(FrozenModel):
    fx: tuple[EcbSeries, ...]
    rates: tuple[EcbSeries, ...]
    curves: tuple[EcbSeries, ...]
    curve_tenors: tuple[str, ...]


def load_ecb_series(path: Path | None = None) -> EcbSeriesConfig:
    raw = _load_yaml(path or config_dir() / "series.yaml")
    if not isinstance(raw, dict) or "ecb" not in raw:
        raise ValueError("series.yaml sin sección ecb")
    return EcbSeriesConfig.model_validate(raw["ecb"])


def tenor_months(code: str) -> int:
    m = _TENOR_RE.match(code)
    if not m:
        raise EcbFormatError(f"plazo no reconocido: {code}")
    n = int(m.group(1))
    return n if m.group(2) == "M" else 12 * n


def parse_csvdata(content: bytes, expected_key_prefix: str) -> pl.DataFrame:
    """CSV `csvdata` del BCE → columnas KEY, TIME_PERIOD (Date), OBS_VALUE (float), OBS_STATUS."""
    cols = {
        "KEY": pl.String,
        "TIME_PERIOD": pl.Date,
        "OBS_VALUE": pl.Float64,
        "OBS_STATUS": pl.String,
    }
    if not content.strip():
        return pl.DataFrame(schema=cols)  # el BCE responde 200 sin cuerpo si no hay datos
    df = pl.read_csv(io.BytesIO(content), infer_schema=False)
    missing = [c for c in cols if c not in df.columns]
    if missing:
        raise EcbFormatError(f"faltan columnas {missing}")
    bad_keys = df.filter(~pl.col("KEY").str.starts_with(expected_key_prefix))
    if not bad_keys.is_empty():
        raise EcbFormatError(f"series inesperadas: {bad_keys['KEY'].unique().to_list()[:3]}")
    df = df.filter(
        pl.col("OBS_VALUE").is_not_null() & (pl.col("OBS_VALUE").str.strip_chars() != "")
    )
    extra = ["DATA_TYPE_FM"] if "DATA_TYPE_FM" in df.columns else []
    try:
        return df.select(
            "KEY",
            pl.col("TIME_PERIOD").str.to_date("%Y-%m-%d"),
            pl.col("OBS_VALUE").cast(pl.Float64),
            pl.col("OBS_STATUS"),
            *extra,
        )
    except pl.exceptions.InvalidOperationError as exc:
        raise EcbFormatError(f"valores no numéricos o fechas no válidas: {exc}") from exc


def _meta(df: pl.DataFrame, rule: PublicationRule) -> pl.DataFrame:
    """Añade known_at, naturaleza, calidad y trazabilidad."""
    known = [rule.known_at(d) for d in df["TIME_PERIOD"].to_list()]
    official = pl.col("OBS_STATUS") == "A"
    return df.with_columns(
        pl.col("TIME_PERIOD").alias("valid_from"),
        pl.Series("known_at", known, dtype=pl.Datetime("us", "UTC")),
        pl.when(official)
        .then(pl.lit(Naturaleza.HECHO.value))
        .otherwise(pl.lit(Naturaleza.ESTIMACION.value))
        .alias("naturaleza"),
        pl.lit(QualityFlag.OK.value).alias("quality_flag"),
        pl.when(official)
        .then(pl.lit(None, dtype=pl.String))
        .otherwise(pl.concat_str(pl.lit("OBS_STATUS="), pl.col("OBS_STATUS").fill_null("")))
        .alias("quality_note"),
        pl.lit(SOURCE).alias("source"),
        pl.concat_str(pl.col("KEY"), pl.lit(":"), pl.col("TIME_PERIOD").cast(pl.String)).alias(
            "source_record_id"
        ),
    )


_META_COLS = [
    "valid_from",
    "known_at",
    "naturaleza",
    "quality_flag",
    "quality_note",
    "source",
    "source_record_id",
]


@dataclass(frozen=True)
class EcbAdapter:
    """Un dataset del BCE: una serie (fx, tipo) o una curva con todos sus plazos."""

    kind: Literal["fx", "rate", "curve"]
    series: EcbSeries
    base_url: str
    tenors: tuple[str, ...] = ()
    provider: str = PROVIDER

    def __post_init__(self) -> None:
        if not _KEY_RE.match(self.full_key):
            raise ValueError(f"clave SDMX no válida: {self.full_key}")
        if self.kind == "rate" and self.series.rule is None:
            raise ValueError(f"el tipo {self.series.code} necesita una regla de known_at")

    @property
    def full_key(self) -> str:
        if self.kind == "curve":
            return f"{self.series.key}.{'+'.join(self.tenors)}"
        return self.series.key

    @property
    def dataset(self) -> str:
        return f"{self.kind}_{self.series.code}"

    @property
    def table(self) -> str:
        return {"fx": "fx_rate_daily", "rate": "risk_free_rate", "curve": "yield_curve"}[self.kind]

    @property
    def rule(self) -> PublicationRule:
        if self.kind == "fx":
            return ECB_FX
        if self.kind == "curve":
            return ECB_YIELD_CURVE
        assert self.series.rule is not None
        return RATE_RULES[self.series.rule]

    def watermark_filter(self) -> dict[str, object]:
        col = {"fx": "pair", "rate": "rate_code", "curve": "curve_code"}[self.kind]
        return {col: self.series.code}

    def request(self, since: date | None) -> Request:
        start = max(since, self.series.start) if since else self.series.start
        params = {"format": "csvdata", "startPeriod": start.isoformat()}
        if self.series.end is not None:
            params["endPeriod"] = self.series.end.isoformat()
        return Request(url=f"{self.base_url}/{self.full_key}", params=params, ext="csv")

    def transform(self, content: bytes, ctx: RawContext) -> pl.DataFrame:
        flow, key = self.series.key.split("/", 1)
        df = parse_csvdata(content, f"{flow}.{key}")
        df = df.filter(pl.col("TIME_PERIOD") >= self.series.start)
        if self.series.end is not None:
            df = df.filter(pl.col("TIME_PERIOD") <= self.series.end)
        df = _meta(df, self.rule)
        if self.kind == "fx":
            return df.select(
                pl.lit(self.series.code).alias("pair"),
                pl.col("OBS_VALUE").alias("rate"),
                *_META_COLS,
            )
        if self.kind == "rate":
            return df.select(
                pl.lit(self.series.code).alias("rate_code"),
                pl.col("OBS_VALUE").alias("rate_pct"),
                *_META_COLS,
            )
        # Curva: estadística oficial, pero su valor sale de un ajuste Svensson y no de un precio
        # negociado (hito 0.9; docs/fuentes.md): `estimacion` aunque OBS_STATUS sea "A".
        df = df.with_columns(pl.lit(Naturaleza.ESTIMACION.value).alias("naturaleza"))
        if "DATA_TYPE_FM" not in df.columns:
            raise EcbFormatError("curva sin columna DATA_TYPE_FM")
        unexpected = set(df["DATA_TYPE_FM"].unique()) - set(self.tenors)
        if unexpected:
            raise EcbFormatError(f"plazos inesperados: {unexpected}")
        return df.select(
            pl.lit(self.series.code).alias("curve_code"),
            pl.col("DATA_TYPE_FM")
            .map_elements(tenor_months, return_dtype=pl.Int32)
            .alias("tenor_months"),
            pl.col("OBS_VALUE").alias("yield_pct"),
            *_META_COLS,
        )


def ecb_adapters(base_url: str, cfg: EcbSeriesConfig | None = None) -> list[EcbAdapter]:
    cfg = cfg or load_ecb_series()
    return [
        *(EcbAdapter("fx", s, base_url) for s in cfg.fx),
        *(EcbAdapter("rate", s, base_url) for s in cfg.rates),
        *(EcbAdapter("curve", s, base_url, cfg.curve_tenors) for s in cfg.curves),
    ]
