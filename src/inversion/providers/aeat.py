"""AEAT: lista anual de sociedades sujetas al Impuesto sobre las Transacciones Financieras (ITF).

Un PDF por ejercicio con las sociedades españolas cuya capitalización supera 1.000 M€ a 1 de
diciembre del año anterior. Filas: "2026 A15075062 INDUSTRIA DE DISEÑO TEXTIL, S.A. ES0148396007
153.619.777.080,00 AEAT". Se carga en `ftt_eligibility`: `valid_from` = 1 de enero del ejercicio,
`valid_to` = 31 de diciembre. `instrument_id` queda vacío: un ISIN tiene varias cotizaciones y el
cruce se hace al usar el dato (backtester, hito 0.6).

`known_at`: la AEAT publica la lista en diciembre del año anterior (la de 2026, el 11-12-2025). Para
las listas antiguas se usa el 31 de diciembre del año anterior a las 12:00 de Madrid
(`pit_aproximado`): siempre antes de que la lista entre en vigor, y nunca antes de publicarse.
Docs: docs/fuentes/aeat.md.
"""

from __future__ import annotations

import io
import re
from dataclasses import dataclass
from datetime import date, datetime, time
from pathlib import Path
from zoneinfo import ZoneInfo

import polars as pl
from pydantic import Field
from pypdf import PdfReader
from pypdf.errors import PdfReadError

from inversion.core.config import FrozenModel, _load_yaml, config_dir
from inversion.core.enums import Naturaleza, QualityFlag
from inversion.providers.base import RawContext, Request

PROVIDER = "aeat"
MADRID = ZoneInfo("Europe/Madrid")
NOTE = "lista de la AEAT; known_at = 31-12 del año anterior a las 12:00 (publicación en diciembre)"
_ROW = re.compile(
    r"^\s*(?P<year>20\d\d)\s+(?P<nif>[A-Z]\d{7}[A-Z0-9])\s+(?P<name>.+?)\s+"
    r"(?P<isin>ES0[A-Z0-9]{9})\s+(?P<cap>[\d.]+,\d{2})"
)


class AeatFormatError(ValueError):
    pass


class AeatList(FrozenModel):
    year: int = Field(ge=2021)
    url: str
    # Copia de la Wayback Machine (listas retiradas de la sede): la fecha de la primera captura
    # demuestra que la lista ya estaba publicada; se usa si es posterior a la regla general.
    archived_at: datetime | None = None


def load_aeat_lists(path: Path | None = None) -> tuple[AeatList, ...]:
    raw = _load_yaml(path or config_dir() / "series.yaml")
    if not isinstance(raw, dict) or "aeat_itf" not in raw:
        raise ValueError("series.yaml sin sección aeat_itf")
    return tuple(AeatList.model_validate(s) for s in raw["aeat_itf"])


def list_known_at(year: int) -> datetime:
    return datetime.combine(date(year - 1, 12, 31), time(12, 0), MADRID).astimezone(ZoneInfo("UTC"))


def effective_known_at(spec: AeatList) -> datetime:
    """Regla general o, si es posterior, la primera captura de la Wayback Machine."""
    rule = list_known_at(spec.year)
    if spec.archived_at is None:
        return rule
    return max(rule, spec.archived_at.astimezone(ZoneInfo("UTC")))


_ISIN = re.compile(r"\bES0[A-Z0-9]{9}\b")


def parse_itf_text(text: str, year: int) -> list[dict[str, object]]:
    """Sociedades de la lista: todos los ISIN del documento (solo contiene la lista), en orden.

    El nombre se toma de la fila ("2026 NIF NOMBRE ISIN CAPITALIZACIÓN"), uniendo la línea anterior
    si el nombre está partido en dos. Si no se reconoce (p. ej., las dos clases de Grifols, sin
    nombre en su fila), queda vacío: no se inventa.
    """
    lines = text.splitlines()
    names: dict[str, str] = {}
    for i, line in enumerate(lines):
        candidates = [line] + ([f"{lines[i - 1]} {line}"] if i > 0 else [])
        for cand in candidates:
            m = _ROW.match(cand)
            if m:
                if int(m["year"]) != year:
                    raise AeatFormatError(f"fila del ejercicio {m['year']} en la lista de {year}")
                names.setdefault(m["isin"], " ".join(m["name"].split()))
                break
    for m in re.finditer(r"^\s*(20\d\d)\s+[A-Z]\d{7}[A-Z0-9]\b", text, re.MULTILINE):
        if int(m.group(1)) != year:
            raise AeatFormatError(f"fila del ejercicio {m.group(1)} en la lista de {year}")
    seen: dict[str, dict[str, object]] = {}
    for isin in _ISIN.findall(text):
        seen.setdefault(isin, {"isin": isin, "name": names.get(isin)})
    return list(seen.values())


SCHEMA: dict[str, pl.DataType] = {
    "isin": pl.String(),
    "year": pl.Int32(),
    "instrument_id": pl.Int64(),
    "company_name": pl.String(),
    "valid_from": pl.Date(),
    "valid_to": pl.Date(),
    "known_at": pl.Datetime("us", "UTC"),
    "naturaleza": pl.String(),
    "quality_flag": pl.String(),
    "quality_note": pl.String(),
    "source": pl.String(),
    "source_record_id": pl.String(),
}


@dataclass(frozen=True)
class AeatItfAdapter:
    spec: AeatList
    provider: str = PROVIDER
    table: str = "ftt_eligibility"
    incremental: bool = False

    @property
    def dataset(self) -> str:
        return f"itf_{self.spec.year}"

    def watermark_filter(self) -> dict[str, object]:
        return {"year": self.spec.year}

    def closed(self, today: date) -> bool:
        """Ejercicio terminado: su lista ya no cambia (`ingest.runner.already_complete`)."""
        return self.spec.year < today.year

    def request(self, since: date | None) -> Request:
        del since
        return Request(url=self.spec.url, ext="pdf")

    def transform(self, content: bytes, ctx: RawContext) -> pl.DataFrame:
        del ctx
        try:
            reader = PdfReader(io.BytesIO(content))
            text = "\n".join(page.extract_text() or "" for page in reader.pages)
        except PdfReadError as exc:
            raise AeatFormatError("el fichero de la AEAT no es un PDF legible") from exc
        parsed = parse_itf_text(text, self.spec.year)
        if len(parsed) < 20:
            # La lista real tiene 50-60 sociedades: menos indica un cambio de formato.
            raise AeatFormatError(f"solo {len(parsed)} sociedades en la lista de {self.spec.year}")
        y = self.spec.year
        known_at = effective_known_at(self.spec)
        return pl.DataFrame(
            [
                {
                    "isin": r["isin"],
                    "year": y,
                    "instrument_id": None,
                    "company_name": r["name"],
                    "valid_from": date(y, 1, 1),
                    "valid_to": date(y, 12, 31),
                    "known_at": known_at,
                    "naturaleza": Naturaleza.HECHO.value,
                    "quality_flag": QualityFlag.PIT_APROXIMADO.value,
                    "quality_note": NOTE,
                    "source": PROVIDER,
                    "source_record_id": f"itf:{y}:{r['isin']}",
                }
                for r in parsed
            ],
            schema=SCHEMA,
        )


def aeat_adapters(lists: tuple[AeatList, ...] | None = None) -> list[AeatItfAdapter]:
    return [AeatItfAdapter(s) for s in (lists or load_aeat_lists())]
