"""Adaptador del INE (API JSON Tempus3, sin clave). Docs: docs/fuentes/ine.md.

Un dataset = una serie del INE (p. ej., IPC290751), cargada en `macro_observation`. El INE no
conserva vintages en esta API: la carga histórica es `pit_aproximado`.
"""

from __future__ import annotations

import json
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

PROVIDER = "ine"
_MONTH_RE = re.compile(r"^M(\d{2})$")
FAR_FUTURE = "20991231"


class IneFormatError(ValueError):
    pass


class IneSeries(FrozenModel):
    code: str = Field(pattern=r"^[A-Z0-9_]+$")
    ine_code: str = Field(pattern=r"^[A-Z0-9]+$")
    start: str
    unit: str
    rule: str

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


def load_ine_series(path: Path | None = None) -> tuple[IneSeries, ...]:
    raw = _load_yaml(path or config_dir() / "series.yaml")
    if not isinstance(raw, dict) or "ine" not in raw:
        raise ValueError("series.yaml sin sección ine")
    return tuple(IneSeries.model_validate(s) for s in raw["ine"])


@dataclass(frozen=True)
class IneAdapter:
    series: IneSeries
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
        start = parse_period(self.series.start)[0]
        if since is not None and since > start:
            start = since
        # tip=A: etiquetas legibles (T3_TipoDato = Definitivo / Avance / Provisional).
        return Request(
            url=f"{self.base_url}/DATOS_SERIE/{self.series.ine_code}",
            params={"date": f"{start:%Y%m%d}:{FAR_FUTURE}", "tip": "A"},
            ext="json",
        )

    def transform(self, content: bytes, ctx: RawContext) -> pl.DataFrame:
        try:
            doc = json.loads(content)
        except json.JSONDecodeError as exc:
            raise IneFormatError("respuesta no es JSON") from exc
        if not isinstance(doc, dict) or doc.get("COD") != self.series.ine_code:
            raise IneFormatError(
                f"serie inesperada: {doc.get('COD') if isinstance(doc, dict) else doc!r}"
            )
        obs: list[MacroObs] = []
        for item in doc.get("Data") or []:
            if item.get("Secreto") or item.get("Valor") is None:
                continue
            m = _MONTH_RE.match(str(item.get("T3_Periodo", "")))
            if not m:
                raise IneFormatError(f"periodo no mensual: {item.get('T3_Periodo')!r}")
            period = f"{int(item['Anyo']):04d}-{m.group(1)}"
            tipo = str(item.get("T3_TipoDato") or "")
            obs.append(
                MacroObs(
                    period=period,
                    value=float(item["Valor"]),
                    official=tipo == "Definitivo",
                    note=None if tipo == "Definitivo" else f"T3_TipoDato={tipo}",
                    record_id=f"{self.series.ine_code}:{period}",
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


def ine_adapters(base_url: str, series: tuple[IneSeries, ...] | None = None) -> list[IneAdapter]:
    return [IneAdapter(s, base_url) for s in (series or load_ine_series())]
