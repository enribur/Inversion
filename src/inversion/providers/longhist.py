"""Series largas de baja frecuencia (hito 0.4). Docs: docs/fuentes/series_largas.md.

Cuatro fuentes, cada una un proveedor con su URL y su licencia (`config/providers.yaml`):

- **french**: Kenneth French Data Library. ZIP con un CSV: notas, cabecera ",Mkt-RF,SMB,...", filas
  mensuales "192607,   2.89,..." en %, una línea en blanco y después los datos anuales (se ignoran).
  -99.99 = sin dato.
- **aqr**: AQR Data Library, *Time Series Momentum*. Excel; fila de cabecera con "TSMOM" y filas con
  la fecha de fin de mes y rentabilidades en exceso (decimales).
- **shiller**: `ie_data.xls` de Robert Shiller, hoja "Data". Fecha "1871.01" ("2026.1" es octubre).
  El precio es la **media mensual** de los cierres diarios, no el cierre de fin de mes.
- **jst**: Macrohistory JST, versión R6, fichero Stata. Anual, 1870-2020, 18 países.

Ninguna tiene vintages: la carga histórica usa una regla conservadora (`pit_aproximado`) y, cuando
la serie ya tiene datos, lo nuevo o corregido se conoce al descargarse (`ingest.runner`).
French y AQR **rehacen toda su historia** en cada actualización: las correcciones son versiones
nuevas.
"""

from __future__ import annotations

import io
import math
import re
import zipfile
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta

import numpy as np
import pandas as pd
import polars as pl

from inversion.core.enums import Naturaleza, QualityFlag
from inversion.ingest.known_at import PeriodLagRule
from inversion.ingest.periods import HISTORY_NOTE, month_period
from inversion.providers.base import RawContext, Request

NEW_YORK = "America/New_York"
TABLE = "long_history_series"

# Retrasos conservadores de la carga histórica (comprobados en los ficheros del 2026-12-02).
# French: el CSV de EE. UU. con datos hasta 09-2026 es del 26-10-2026; el internacional hasta
# 10-2026, del 19-11-2026. Cota: fin de mes + 60 días.
FRENCH_RULE = PeriodLagRule(60, time(23, 59), NEW_YORK, "French: fin de mes + 60 días")
# AQR: el 02-12-2026 el último mes publicado es 05-2026 (≈ 6 meses). Cota: fin de mes + 270 días.
AQR_RULE = PeriodLagRule(270, time(23, 59), NEW_YORK, "AQR: fin de mes + 270 días")
# Shiller: precio y tipo (medias mensuales) a la semana; IPC con la publicación de la BLS.
SHILLER_PRICE_RULE = PeriodLagRule(7, time(23, 59), NEW_YORK, "Shiller: fin de mes + 7 días")
SHILLER_CPI_RULE = PeriodLagRule(30, time(23, 59), NEW_YORK, "Shiller IPC: fin de mes + 30 días")
# Dividendos y beneficios: interpolación de datos trimestrales publicados con meses de retraso.
SHILLER_EARNINGS_RULE = PeriodLagRule(
    180, time(23, 59), NEW_YORK, "Shiller D/E: fin de mes + 180 días"
)
# JST R6: documentada como sexta versión de 2022; el fichero descargable es del 10-07-2024
# (marca de tiempo del enlace de la web). Nada de la base se conocía antes de esa fecha.
JST_RELEASE = datetime(2024, 7, 10, 23, 59, tzinfo=UTC)
JST_NOTE = "JST R6: known_at = fecha del fichero publicado (10-07-2024); solo para escenarios"

FRENCH_COLUMNS = {"Mkt-RF": "MKTRF", "RF": "RF", "SMB": "SMB", "HML": "HML"}
FRENCH_FILES = {
    "FF_US": "F-F_Research_Data_Factors",
    "FF_DEV": "Developed_3_Factors",
    "FF_EUR": "Europe_3_Factors",
    "FF_EM": "Emerging_5_Factors",
}
AQR_COLUMNS = {
    "TSMOM": "AQR_TSMOM",
    "TSMOM^CM": "AQR_TSMOM_CM",
    "TSMOM^EQ": "AQR_TSMOM_EQ",
    "TSMOM^FI": "AQR_TSMOM_FI",
    "TSMOM^FX": "AQR_TSMOM_FX",
}
# Columna de la hoja "Data" de Shiller → (serie, unidad, regla, naturaleza).
SHILLER_COLUMNS: dict[int, tuple[str, str, PeriodLagRule, Naturaleza]] = {
    1: ("SHILLER_P", "indice_media_mensual", SHILLER_PRICE_RULE, Naturaleza.HECHO),
    2: ("SHILLER_D", "usd_anual_indice", SHILLER_EARNINGS_RULE, Naturaleza.ESTIMACION),
    3: ("SHILLER_E", "usd_anual_indice", SHILLER_EARNINGS_RULE, Naturaleza.ESTIMACION),
    4: ("SHILLER_CPI", "indice", SHILLER_CPI_RULE, Naturaleza.HECHO),
    6: ("SHILLER_GS10", "pct_media_mensual", SHILLER_PRICE_RULE, Naturaleza.HECHO),
}
SHILLER_ESTIMATE_NOTE = (
    "dividendo/beneficio mensual interpolado por Shiller a partir de datos trimestrales"
)
SHILLER_PRICE_NOTE = "media mensual de cierres diarios, no cierre de fin de mes"
JST_VARIABLES = {
    "eq_tr": "rent_anual",
    "bond_tr": "rent_anual",
    "bill_rate": "rent_anual",
    "cpi": "indice",
    "ltrate": "pct",
    "stir": "pct",
}
SCHEMA: dict[str, pl.DataType] = {
    "series_code": pl.String(),
    "valid_from": pl.Date(),
    "value": pl.Float64(),
    "frequency": pl.String(),
    "unit": pl.String(),
    "currency": pl.String(),
    "known_at": pl.Datetime("us", "UTC"),
    "naturaleza": pl.String(),
    "quality_flag": pl.String(),
    "quality_note": pl.String(),
    "source": pl.String(),
    "source_record_id": pl.String(),
}


class LongHistoryFormatError(ValueError):
    pass


def _row(
    *,
    series: str,
    start: date,
    value: float,
    frequency: str,
    unit: str,
    currency: str | None,
    known_at: datetime,
    source: str,
    naturaleza: Naturaleza = Naturaleza.HECHO,
    note: str | None = None,
) -> dict[str, object]:
    notes = "; ".join(n for n in (note, HISTORY_NOTE) if n)
    return {
        "series_code": series,
        "valid_from": start,
        "value": value,
        "frequency": frequency,
        "unit": unit,
        "currency": currency,
        "known_at": known_at,
        "naturaleza": naturaleza.value,
        "quality_flag": QualityFlag.PIT_APROXIMADO.value,
        "quality_note": notes,
        "source": source,
        "source_record_id": f"{series}:{start.isoformat()}",
    }


def _num(value: object) -> float | None:
    """Número de una celda de Excel o Stata; None si está vacía, no es numérica o es NaN."""
    if isinstance(value, np.float32):
        # Columna Stata en precisión simple: se recupera el número escrito con la representación
        # más corta de float32. (JST R6 guarda float64 que ya traen ese ruido, ~1e-9: se deja.)
        value = float(str(value))
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    out = float(value)
    return None if math.isnan(out) else out


def _frame(rows: list[dict[str, object]]) -> pl.DataFrame:
    return pl.DataFrame(rows, schema=SCHEMA)


# --- Kenneth French --------------------------------------------------------------------------

_FRENCH_ROW = re.compile(r"^\s*(\d{6})\s*,(.*)$")


def parse_french_csv(text: str) -> tuple[list[str], list[tuple[int, int, list[float | None]]]]:
    """Cabecera y filas mensuales (año, mes, valores) de la primera tabla del CSV de French."""
    header: list[str] | None = None
    rows: list[tuple[int, int, list[float | None]]] = []
    for line in text.splitlines():
        if header is None:
            if line.startswith(",") and "RF" in line:
                header = [c.strip() for c in line.split(",")[1:]]
            continue
        m = _FRENCH_ROW.match(line)
        if not m:
            if rows:
                break  # fin de la tabla mensual (después vienen los datos anuales)
            continue
        ym = m.group(1)
        values: list[float | None] = []
        for cell in m.group(2).split(","):
            v = float(cell)
            values.append(None if math.isclose(v, -99.99) else v)
        if len(values) != len(header):
            raise LongHistoryFormatError(f"fila de French con {len(values)} columnas: {line!r}")
        rows.append((int(ym[:4]), int(ym[4:]), values))
    if header is None or not rows:
        raise LongHistoryFormatError("CSV de French sin cabecera o sin filas mensuales")
    return header, rows


@dataclass(frozen=True)
class FrenchAdapter:
    prefix: str  # FF_US, FF_DEV...
    file: str
    base_url: str
    provider: str = "french"
    table: str = TABLE
    approximate_history: bool = True

    @property
    def dataset(self) -> str:
        return self.file

    def watermark_filter(self) -> dict[str, object]:
        return {"series_code": f"{self.prefix}_RF"}

    def request(self, since: date | None) -> Request:
        del since  # siempre el fichero completo (la historia se revisa)
        return Request(url=f"{self.base_url}/{self.file}_CSV.zip", ext="zip")

    def transform(self, content: bytes, ctx: RawContext) -> pl.DataFrame:
        del ctx
        try:
            with zipfile.ZipFile(io.BytesIO(content)) as zf:
                names = [n for n in zf.namelist() if n.lower().endswith(".csv")]
                if len(names) != 1:
                    raise LongHistoryFormatError(f"ZIP de French con {len(names)} CSV")
                text = zf.read(names[0]).decode("latin-1")
        except zipfile.BadZipFile as exc:
            raise LongHistoryFormatError("fichero de French no es un ZIP") from exc
        header, data = parse_french_csv(text)
        missing = {"Mkt-RF", "RF"} - set(header)
        if missing:
            raise LongHistoryFormatError(f"faltan columnas en French: {sorted(missing)}")
        rows = []
        for year, month, values in data:
            start, end = month_period(year, month)
            for col, value in zip(header, values, strict=True):
                if col not in FRENCH_COLUMNS or value is None:
                    continue
                rows.append(
                    _row(
                        series=f"{self.prefix}_{FRENCH_COLUMNS[col]}",
                        start=start,
                        value=value,
                        frequency="m",
                        unit="pct_mensual",
                        currency="USD",
                        known_at=FRENCH_RULE.known_at(end),
                        source=self.provider,
                    )
                )
        return _frame(rows)


def french_adapters(base_url: str) -> list[FrenchAdapter]:
    return [FrenchAdapter(prefix, file, base_url) for prefix, file in FRENCH_FILES.items()]


# --- AQR -------------------------------------------------------------------------------------


@dataclass(frozen=True)
class AqrTsmomAdapter:
    base_url: str
    provider: str = "aqr"
    table: str = TABLE
    dataset: str = "Time-Series-Momentum-Factors-Monthly"
    approximate_history: bool = True

    def watermark_filter(self) -> dict[str, object]:
        return {"series_code": "AQR_TSMOM"}

    def request(self, since: date | None) -> Request:
        del since
        return Request(url=f"{self.base_url}/{self.dataset}.xlsx", ext="xlsx")

    def transform(self, content: bytes, ctx: RawContext) -> pl.DataFrame:
        del ctx
        try:
            sheet = pd.read_excel(io.BytesIO(content), sheet_name="TSMOM Factors", header=None)
        except (ValueError, KeyError) as exc:
            raise LongHistoryFormatError("Excel de AQR sin la hoja 'TSMOM Factors'") from exc
        header_idx = next(
            (i for i in range(len(sheet)) if str(sheet.iat[i, 1]).strip() == "TSMOM"), None
        )
        if header_idx is None:
            raise LongHistoryFormatError("cabecera TSMOM no encontrada")
        cols = [str(c).strip() for c in sheet.iloc[header_idx, 1:]]
        if set(AQR_COLUMNS) - set(cols):
            raise LongHistoryFormatError(f"columnas de AQR no reconocidas: {cols}")
        rows = []
        for i in range(header_idx + 1, len(sheet)):
            stamp = sheet.iat[i, 0]
            if not isinstance(stamp, datetime):
                if not isinstance(stamp, str):  # celda vacía (NaN o None)
                    continue
                raise LongHistoryFormatError(f"fecha de AQR no reconocida: {stamp!r}")
            start, end = month_period(stamp.year, stamp.month)
            for col, value in zip(cols, sheet.iloc[i, 1:], strict=True):
                number = _num(value)
                if col not in AQR_COLUMNS or number is None:
                    continue
                rows.append(
                    _row(
                        series=AQR_COLUMNS[col],
                        start=start,
                        value=number,
                        frequency="m",
                        unit="rent_exceso_mensual",
                        currency="USD",
                        known_at=AQR_RULE.known_at(end),
                        source=self.provider,
                        # Resultado de un backtest de investigación, no un precio negociado.
                        naturaleza=Naturaleza.ESTIMACION,
                        note="cartera de investigación, bruta de costes y comisiones",
                    )
                )
        return _frame(rows)


# --- Shiller ---------------------------------------------------------------------------------


_MONTH_ABBR = {
    m: i
    for i, m in enumerate(
        ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"),
        start=1,
    )
}
# Palabra de la nota al pie de Shiller → serie a la que afecta.
_FOOTNOTE_SERIES = {"price": "SHILLER_P", "CPI": "SHILLER_CPI", "GS10": "SHILLER_GS10"}
FOOTNOTE_MONTHS = 3  # las notas solo se aplican a los últimos meses del fichero


def shiller_footnotes(texts: list[str]) -> dict[tuple[str, int], str]:
    """Notas al pie ("Nov price is Nov 12th close", "Oct/Nov CPI estimated") → {(serie, mes): nota}.

    Marcan datos provisionales del final del fichero: precio de un mes a medias, IPC estimado.
    """
    out: dict[tuple[str, int], str] = {}
    for text in texts:
        head = text.split(" is ")[0].split(" estimated")[0]
        words = head.replace("/", " ").split()
        months = [_MONTH_ABBR[w] for w in words if w in _MONTH_ABBR]
        for word, series in _FOOTNOTE_SERIES.items():
            if word in words:
                for month in months:
                    out[(series, month)] = text
    return out


def shiller_month(value: object) -> tuple[int, int] | None:
    """1871.01 → (1871, 1); 2026.1 → (2026, 10). None si no es una fecha."""
    if isinstance(value, str):
        try:
            value = float(value)
        except ValueError:
            return None
    if not isinstance(value, (int, float)) or isinstance(value, bool) or math.isnan(value):
        return None
    year = int(value)
    month = round((value - year) * 100)
    if not 1 <= month <= 12:
        raise LongHistoryFormatError(f"mes de Shiller no válido: {value!r}")
    return year, month


@dataclass(frozen=True)
class ShillerAdapter:
    url: str
    provider: str = "shiller"
    table: str = TABLE
    dataset: str = "ie_data"
    approximate_history: bool = True

    def watermark_filter(self) -> dict[str, object]:
        return {"series_code": "SHILLER_P"}

    def request(self, since: date | None) -> Request:
        del since
        return Request(url=self.url, ext="xls")

    def transform(self, content: bytes, ctx: RawContext) -> pl.DataFrame:
        del ctx
        try:
            sheet = pd.read_excel(io.BytesIO(content), sheet_name="Data", header=None)
        except (ValueError, KeyError) as exc:
            raise LongHistoryFormatError("Excel de Shiller sin la hoja 'Data'") from exc
        header = [str(v).strip() for v in sheet.iloc[:, 0].head(12)]
        if "Date" not in header or str(sheet.iat[header.index("Date"), 1]).strip() != "P":
            raise LongHistoryFormatError("cabecera de Shiller no reconocida (Date, P, D, E...)")
        first = header.index("Date") + 1
        months = [(i, shiller_month(sheet.iat[i, 0])) for i in range(first, len(sheet))]
        dated = [(i, ym) for i, ym in months if ym is not None]
        footnotes = shiller_footnotes(
            [
                str(v).strip()
                for i, ym in months
                if ym is None
                for v in sheet.iloc[i].tolist()
                if isinstance(v, str) and v.strip()
            ]
        )
        recent = {ym for _, ym in dated[-FOOTNOTE_MONTHS:]}
        rows = []
        for i, ym in dated:
            start, end = month_period(*ym)
            for col, (series, unit, rule, nat) in SHILLER_COLUMNS.items():
                number = _num(sheet.iat[i, col])
                if number is None:
                    continue
                note = SHILLER_ESTIMATE_NOTE if nat is Naturaleza.ESTIMACION else None
                if series == "SHILLER_P":
                    note = SHILLER_PRICE_NOTE
                provisional = footnotes.get((series, ym[1])) if ym in recent else None
                if provisional:
                    nat, note = Naturaleza.ESTIMACION, f"provisional según Shiller: {provisional}"
                rows.append(
                    _row(
                        series=series,
                        start=start,
                        value=number,
                        frequency="m",
                        unit=unit,
                        currency=None if series in {"SHILLER_CPI", "SHILLER_GS10"} else "USD",
                        known_at=rule.known_at(end),
                        source=self.provider,
                        naturaleza=nat,
                        note=note,
                    )
                )
        return _frame(rows)


# --- Macrohistory JST ------------------------------------------------------------------------


@dataclass(frozen=True)
class JstAdapter:
    url: str
    provider: str = "jst"
    table: str = TABLE
    dataset: str = "JSTdatasetR6"
    approximate_history: bool = True

    def watermark_filter(self) -> dict[str, object]:
        return {"series_code": "JST_ESP_eq_tr"}

    def request(self, since: date | None) -> Request:
        del since
        return Request(url=self.url, ext="dta")

    def transform(self, content: bytes, ctx: RawContext) -> pl.DataFrame:
        del ctx
        try:
            df = pd.read_stata(io.BytesIO(content), convert_categoricals=False)
        except ValueError as exc:
            raise LongHistoryFormatError("fichero de JST no es Stata legible") from exc
        missing = {"year", "iso", *JST_VARIABLES} - set(df.columns)
        if missing:
            raise LongHistoryFormatError(f"faltan columnas en JST: {sorted(missing)}")
        rows = []
        for rec in df[["year", "iso", *JST_VARIABLES]].itertuples(index=False):
            year, iso = int(rec[0]), str(rec[1])
            for var, value in zip(JST_VARIABLES, rec[2:], strict=True):
                number = _num(value)
                if number is None:
                    continue
                rows.append(
                    _row(
                        series=f"JST_{iso}_{var}",
                        start=date(year, 1, 1),
                        value=number,
                        frequency="a",
                        unit=JST_VARIABLES[var],
                        currency=None,  # moneda local de cada país
                        known_at=max(JST_RELEASE, _year_end(year)),
                        source=self.provider,
                        note=JST_NOTE,
                    )
                )
        return _frame(rows)


def _year_end(year: int) -> datetime:
    return datetime(year, 12, 31, tzinfo=UTC) + timedelta(days=1)
