"""Adaptador del Banco de España (ficheros CSV del boletín estadístico). Docs: docs/fuentes/bde.md.

Dataset actual: tipo marginal de las subastas de Letras del Tesoro por plazo (`ti_1_4`), cargado en
`yield_curve`. El fichero completo se descarga en cada ingesta (unos 500 KB): es idempotente.

Formato: latin-1; cabecera de seis filas (código, número secuencial, alias, descripción, unidades
y frecuencia); filas de datos con fecha "26 JUN 1987" y "_" para los huecos; pie con FUENTE y NOTAS.
"""

from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import polars as pl
from pydantic import Field

from inversion.core.config import FrozenModel, _load_yaml, config_dir
from inversion.core.enums import Naturaleza, QualityFlag
from inversion.ingest.known_at import BDE_LETRAS_ISSUE
from inversion.providers.base import RawContext, Request

PROVIDER = "bde"
MONTHS = {
    "ENE": 1,
    "FEB": 2,
    "MAR": 3,
    "ABR": 4,
    "MAY": 5,
    "JUN": 6,
    "JUL": 7,
    "AGO": 8,
    "SEP": 9,
    "OCT": 10,
    "NOV": 11,
    "DIC": 12,
}
_DATE_RE = re.compile(r"^(\d{2}) ([A-Z]{3}) (\d{4})$")
NOTE = "fecha = emisión; known_at = fin del día de emisión (la subasta es anterior)"


class BdeFormatError(ValueError):
    pass


class BdeCurveFile(FrozenModel):
    file: str = Field(pattern=r"^[a-z0-9_]+$")
    curve_code: str = Field(pattern=r"^[A-Z0-9_]+$")
    tenors: dict[str, int]


def load_bde_files(path: Path | None = None) -> tuple[BdeCurveFile, ...]:
    raw = _load_yaml(path or config_dir() / "series.yaml")
    if not isinstance(raw, dict) or "bde" not in raw:
        raise ValueError("series.yaml sin sección bde")
    return tuple(BdeCurveFile.model_validate(s) for s in raw["bde"])


def parse_bde_date(text: str) -> date | None:
    m = _DATE_RE.match(text.strip())
    if not m:
        return None
    if m.group(2) not in MONTHS:
        raise BdeFormatError(f"mes no reconocido: {text!r}")
    return date(int(m.group(3)), MONTHS[m.group(2)], int(m.group(1)))


@dataclass(frozen=True)
class BdeCurveAdapter:
    spec: BdeCurveFile
    base_url: str
    provider: str = PROVIDER
    table: str = "yield_curve"

    @property
    def dataset(self) -> str:
        return self.spec.file

    def watermark_filter(self) -> dict[str, object]:
        return {"curve_code": self.spec.curve_code}

    def request(self, since: date | None) -> Request:
        del since  # el BdE solo ofrece el fichero completo
        return Request(url=f"{self.base_url}/{self.spec.file}.csv", ext="csv")

    def transform(self, content: bytes, ctx: RawContext) -> pl.DataFrame:
        rows = list(csv.reader(io.StringIO(content.decode("latin-1"))))
        if not rows or not rows[0] or "DIGO DE LA SERIE" not in rows[0][0]:
            raise BdeFormatError("cabecera del Banco de España no reconocida")
        codes = rows[0][1:]
        missing = set(self.spec.tenors) - set(codes)
        if missing:
            raise BdeFormatError(f"faltan series en el fichero: {sorted(missing)}")
        out = []
        for row in rows[6:]:
            if not row:
                continue
            day = parse_bde_date(row[0])
            if day is None:
                if row[0] in {"FUENTE", "NOTAS"}:
                    continue
                raise BdeFormatError(f"fila no reconocida: {row[0]!r}")
            for code, raw_value in zip(codes, row[1:], strict=False):
                if code not in self.spec.tenors or raw_value.strip() in {"", "_"}:
                    continue
                try:
                    value = float(raw_value)
                except ValueError as exc:
                    raise BdeFormatError(f"valor no numérico: {raw_value!r}") from exc
                out.append(
                    {
                        "curve_code": self.spec.curve_code,
                        "tenor_months": self.spec.tenors[code],
                        "valid_from": day,
                        "yield_pct": value,
                        "known_at": BDE_LETRAS_ISSUE.known_at(day),
                        "naturaleza": Naturaleza.HECHO.value,
                        "quality_flag": QualityFlag.OK.value,
                        "quality_note": NOTE,
                        "source": PROVIDER,
                        "source_record_id": f"{self.spec.file}:{code}:{day}",
                    }
                )
        schema: dict[str, pl.DataType] = {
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
        return pl.DataFrame(out, schema=schema)


def bde_adapters(
    base_url: str, files: tuple[BdeCurveFile, ...] | None = None
) -> list[BdeCurveAdapter]:
    return [BdeCurveAdapter(f, base_url) for f in (files or load_bde_files())]
