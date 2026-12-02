"""Adaptadores de EODHD (de pago, plan EOD Historical All-World). Docs: docs/fuentes/eodhd.md.

Datasets:
- **Listas de símbolos** por bolsa, activos y deslistados (`exchange-symbol-list`): alta de
  instrumentos (`inversion.ingest.listings`).
- **Precios diarios** (`eod`): `close` **sin ajustar** (comprobado: Apple 499,23 → 129,04 en su
  split 4:1 de 2020). El `adjusted_close` de EODHD no se guarda: se recalcula con splits y
  dividendos.
- **Dividendos** (`div`): importe sin ajustar (`unadjustedValue`).
- **Splits** (`splits`): ratio = acciones nuevas por antigua; < 1,25 se guarda como `scrip`.
- **Niveles de índices** (`eod/<código>.INDX`).

Reglas de `known_at` en `inversion.ingest.known_at` (cierre de la bolsa + 3 h; eventos: anuncio o
inicio del día ex). Filas sin negociación (volumen 0 y O = H = L = C): `cuarentena`. Una sesión que
no había terminado (cierre + margen) al descargar se descarta: su "cierre" es provisional.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any, Literal
from urllib.parse import quote

import polars as pl
from pydantic import Field

from inversion.core.config import FrozenModel, _load_yaml, config_dir
from inversion.core.enums import CorporateActionType, InstrumentType, Naturaleza, QualityFlag
from inversion.ingest.known_at import (
    EXCHANGES,
    Exchange,
    corporate_action_known_at,
    price_known_at,
)
from inversion.providers.base import RawContext, Request

PROVIDER = "eodhd"
NO_TRADE_NOTE = "sin negociación: volumen 0 y O = H = L = C (relleno del proveedor)"
SCRIP_MAX_RATIO = 1.25
_UNSAFE = re.compile(r"[^A-Za-z0-9._-]")

# Tipos de la lista de símbolos de EODHD → tipo de instrumento propio.
TYPE_MAP: dict[str, InstrumentType] = {
    "ETF": InstrumentType.ETF,
    "ETC": InstrumentType.ETC,
    "Common Stock": InstrumentType.ACCION,
}


class EodhdFormatError(ValueError):
    pass


class EodhdExchangeSpec(FrozenModel):
    code: str = Field(pattern=r"^[A-Z]+$")
    types: tuple[str, ...]


class EodhdIndexSpec(FrozenModel):
    code: str = Field(pattern=r"^[A-Z0-9_]+$")
    symbol: str
    exchange: str
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    return_type: Literal["precio", "bruto", "neto"]


class EodhdConfig(FrozenModel):
    exchanges: tuple[EodhdExchangeSpec, ...]
    indices: tuple[EodhdIndexSpec, ...]


def load_eodhd_config(path: Path | None = None) -> EodhdConfig:
    raw = _load_yaml(path or config_dir() / "series.yaml")
    if not isinstance(raw, dict) or "eodhd" not in raw:
        raise ValueError("series.yaml sin sección eodhd")
    return EodhdConfig.model_validate(raw["eodhd"])


def safe_dataset(prefix: str, symbol: str) -> str:
    return f"{prefix}_{_UNSAFE.sub('_', symbol)}"


def _json_list(content: bytes, what: str) -> list[dict[str, Any]]:
    try:
        doc = json.loads(content)
    except json.JSONDecodeError as exc:
        raise EodhdFormatError(f"{what}: respuesta no es JSON") from exc
    if not isinstance(doc, list):
        raise EodhdFormatError(f"{what}: se esperaba una lista: {str(doc)[:200]}")
    if any(isinstance(r, dict) and "warning" in r for r in doc):
        # El plan gratuito recorta el histórico y lo avisa en cada fila: no se carga nada.
        raise EodhdFormatError(f"{what}: respuesta con aviso del proveedor: {doc[-1]['warning']}")
    return doc


def _params(api_key: str | None, **extra: str) -> dict[str, str]:
    params = {"fmt": "json", **extra}
    if api_key:
        params["api_token"] = api_key
    return params


# --- Listas de símbolos ---------------------------------------------------------------------------

LISTING_SCHEMA: dict[str, pl.DataType] = {
    "provider_symbol": pl.String(),
    "exchange": pl.String(),
    "instrument_type": pl.String(),
    "isin": pl.String(),
    "name": pl.String(),
    "currency": pl.String(),
    "listing_status": pl.String(),
}


@dataclass(frozen=True)
class EodhdSymbolListAdapter:
    exchange: Exchange
    types: tuple[str, ...]
    delisted: bool
    base_url: str
    api_key: str | None = field(default=None, repr=False)
    provider: str = PROVIDER
    table: str = "instrument"
    incremental: bool = False  # siempre la lista completa

    @property
    def dataset(self) -> str:
        return f"simbolos_{self.exchange.code}" + ("_deslistados" if self.delisted else "")

    def watermark_filter(self) -> dict[str, object]:
        return {}

    def request(self, since: date | None) -> Request:
        del since
        extra = {"delisted": "1"} if self.delisted else {}
        return Request(
            url=f"{self.base_url}/exchange-symbol-list/{self.exchange.code}",
            params=_params(self.api_key, **extra),
        )

    def transform(self, content: bytes, ctx: RawContext) -> pl.DataFrame:
        del ctx
        rows = []
        seen: set[str] = set()
        for r in _json_list(content, self.dataset):
            if r.get("Type") not in self.types:
                continue
            code = str(r.get("Code") or "").strip()
            if not code:
                raise EodhdFormatError(f"{self.dataset}: símbolo vacío")
            symbol = f"{code}.{self.exchange.code}"
            if symbol in seen:
                continue  # la lista a veces repite un símbolo: basta una vez
            seen.add(symbol)
            isin = str(r.get("Isin") or "").strip() or None
            rows.append(
                {
                    "provider_symbol": symbol,
                    "exchange": self.exchange.code,
                    "instrument_type": TYPE_MAP[r["Type"]].value,
                    "isin": isin if isin and len(isin) == 12 else None,
                    "name": (str(r.get("Name") or "").strip() or None),
                    "currency": (str(r.get("Currency") or "").strip().upper() or None),
                    "listing_status": "deslistado" if self.delisted else "activo",
                }
            )
        return pl.DataFrame(rows, schema=LISTING_SCHEMA)

    def load(self, conn: Any, df: pl.DataFrame, *, fetched_at: Any, raw_file_id: int | None) -> Any:
        from inversion.ingest.listings import register_listings

        return register_listings(
            conn,
            df,
            provider=PROVIDER,
            exchange_code=self.exchange.code,
            status="deslistado" if self.delisted else "activo",
            fetched_at=fetched_at,
            raw_file_id=raw_file_id,
        )


# --- Precios, dividendos y splits de un instrumento ----------------------------------------------

PRICE_SCHEMA: dict[str, pl.DataType] = {
    "instrument_id": pl.Int64(),
    "valid_from": pl.Date(),
    "valid_to": pl.Date(),
    "open": pl.Float64(),
    "high": pl.Float64(),
    "low": pl.Float64(),
    "close": pl.Float64(),
    "volume": pl.Float64(),
    "currency": pl.String(),
    "known_at": pl.Datetime("us", "UTC"),
    "naturaleza": pl.String(),
    "quality_flag": pl.String(),
    "quality_note": pl.String(),
    "source": pl.String(),
    "source_record_id": pl.String(),
}


def _num(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError) as exc:
        raise EodhdFormatError(f"valor no numérico: {value!r}") from exc


EPOCH_DATES = frozenset({date(1969, 12, 31), date(1970, 1, 1)})
EPOCH_GAP_DAYS = 365


def _isolated_first(dates: list[date], day: date) -> bool:
    """¿Es `day` la primera fecha de la serie y está a más de un año de la siguiente?

    EODHD pone a veces una fila suelta fechada en la "fecha cero" de Unix (1969-12-31) delante de
    la historia real de un instrumento. No se filtra toda fecha de 1969-1970: hay índices con
    historia real de esos años.
    """
    later = [d for d in dates if d > day]
    return bool(dates) and dates[0] == day and (not later or (later[0] - day).days > EPOCH_GAP_DAYS)


def session_closed(day: date, exchange: Exchange, ctx: RawContext) -> bool:
    """¿Había terminado la sesión (cierre + margen) cuando se descargó el fichero?

    EODHD devuelve la sesión en curso con un "cierre" provisional. Esa fila se descarta y llega en
    la descarga siguiente; recortar su `known_at` a la descarga daría por cierre un valor parcial.
    """
    return price_known_at(day, exchange) <= ctx.downloaded_at


def is_no_trade(
    o: float | None, h: float | None, low: float | None, c: float, v: float | None
) -> bool:
    return (v is None or v == 0) and o == h == low == c


@dataclass(frozen=True)
class EodhdPriceAdapter:
    symbol: str
    instrument_id: int
    exchange: Exchange
    currency: str
    base_url: str
    api_key: str | None = field(default=None, repr=False)
    provider: str = PROVIDER
    table: str = "price_daily"

    @property
    def dataset(self) -> str:
        return safe_dataset("eod", self.symbol)

    def watermark_filter(self) -> dict[str, object]:
        return {"instrument_id": self.instrument_id}

    def request(self, since: date | None) -> Request:
        extra = {"period": "d"} | ({"from": since.isoformat()} if since else {})
        return Request(
            url=f"{self.base_url}/eod/{quote(self.symbol, safe='')}",
            params=_params(self.api_key, **extra),
        )

    def transform(self, content: bytes, ctx: RawContext) -> pl.DataFrame:
        rows = []
        records = _json_list(content, self.dataset)
        content_dates = sorted(date.fromisoformat(r["date"]) for r in records)
        for r in records:
            close = _num(r.get("close"))
            if close is None or close <= 0:
                continue  # sin cierre válido no hay dato (no se inventa)
            day = date.fromisoformat(r["date"])
            if not session_closed(day, self.exchange, ctx):
                continue  # sesión en curso: el "cierre" aún es provisional
            o, h, low, v = (_num(r.get(k)) for k in ("open", "high", "low", "volume"))
            no_trade = is_no_trade(o, h, low, close, v)
            if day in EPOCH_DATES and _isolated_first(content_dates, day):
                continue  # fecha "cero" de Unix: error del proveedor, no un precio
            rows.append(
                {
                    "instrument_id": self.instrument_id,
                    "valid_from": day,
                    "valid_to": day,
                    "open": o,
                    "high": h,
                    "low": low,
                    "close": close,
                    "volume": v,
                    "currency": self.currency,
                    "known_at": price_known_at(day, self.exchange),
                    "naturaleza": Naturaleza.HECHO.value,
                    "quality_flag": (QualityFlag.CUARENTENA if no_trade else QualityFlag.OK).value,
                    "quality_note": NO_TRADE_NOTE if no_trade else None,
                    "source": PROVIDER,
                    "source_record_id": f"{self.symbol}:{day}",
                }
            )
        return pl.DataFrame(rows, schema=PRICE_SCHEMA)


DIVIDEND_SCHEMA: dict[str, pl.DataType] = {
    "instrument_id": pl.Int64(),
    "valid_from": pl.Date(),
    "ex_date": pl.Date(),
    "announce_date": pl.Date(),
    "pay_date": pl.Date(),
    "amount": pl.Float64(),
    "currency": pl.String(),
    "withholding_rate": pl.Float64(),
    "known_at": pl.Datetime("us", "UTC"),
    "naturaleza": pl.String(),
    "quality_flag": pl.String(),
    "quality_note": pl.String(),
    "source": pl.String(),
    "source_record_id": pl.String(),
}


def _opt_date(value: Any) -> date | None:
    if not value or value == "0000-00-00":
        return None
    return date.fromisoformat(str(value))


@dataclass(frozen=True)
class EodhdDividendAdapter:
    symbol: str
    instrument_id: int
    exchange: Exchange
    currency: str
    base_url: str
    api_key: str | None = field(default=None, repr=False)
    provider: str = PROVIDER
    table: str = "distribution"

    @property
    def dataset(self) -> str:
        return safe_dataset("div", self.symbol)

    def watermark_filter(self) -> dict[str, object]:
        return {"instrument_id": self.instrument_id}

    def request(self, since: date | None) -> Request:
        extra = {"from": since.isoformat()} if since else {}
        return Request(
            url=f"{self.base_url}/div/{quote(self.symbol, safe='')}",
            params=_params(self.api_key, **extra),
        )

    def transform(self, content: bytes, ctx: RawContext) -> pl.DataFrame:
        del ctx
        by_ex: dict[tuple[date, str], dict[str, Any]] = {}
        for r in _json_list(content, self.dataset):
            ex = date.fromisoformat(r["date"])
            amount = _num(r.get("unadjustedValue"))
            if amount is None:
                amount = _num(r.get("value"))
            if amount is None or amount <= 0:
                continue
            currency = str(r.get("currency") or self.currency).upper()
            announce = _opt_date(r.get("declarationDate"))
            key = (ex, currency)
            if key in by_ex:
                # Dos pagos con el mismo día ex (ordinario + extraordinario): se suman.
                prev = by_ex[key]
                prev["amount"] += amount
                prev["quality_note"] = "varios pagos con el mismo día ex, sumados"
                continue
            by_ex[key] = {
                "instrument_id": self.instrument_id,
                "valid_from": ex,
                "ex_date": ex,
                "announce_date": announce,
                "pay_date": _opt_date(r.get("paymentDate")),
                "amount": amount,
                "currency": currency,
                "withholding_rate": None,
                "known_at": corporate_action_known_at(ex, self.exchange, announce),
                "naturaleza": Naturaleza.HECHO.value,
                "quality_flag": QualityFlag.OK.value,
                "quality_note": None,
                "source": PROVIDER,
                "source_record_id": f"{self.symbol}:div:{ex}",
            }
        if len({ex for ex, _ in by_ex}) < len(by_ex):
            raise EodhdFormatError(f"{self.dataset}: el mismo día ex en dos monedas")
        return pl.DataFrame(list(by_ex.values()), schema=DIVIDEND_SCHEMA)


SPLIT_SCHEMA: dict[str, pl.DataType] = {
    "instrument_id": pl.Int64(),
    "action_type": pl.String(),
    "valid_from": pl.Date(),
    "ex_date": pl.Date(),
    "ratio": pl.Float64(),
    "detail": pl.Object(),
    "known_at": pl.Datetime("us", "UTC"),
    "naturaleza": pl.String(),
    "quality_flag": pl.String(),
    "quality_note": pl.String(),
    "source": pl.String(),
    "source_record_id": pl.String(),
}


def parse_split(text: str) -> float:
    m = re.fullmatch(r"\s*([0-9.]+)\s*/\s*([0-9.]+)\s*", text)
    if not m or float(m.group(2)) == 0 or float(m.group(1)) == 0:
        raise EodhdFormatError(f"split no reconocido: {text!r}")
    return float(m.group(1)) / float(m.group(2))


def split_type(ratio: float) -> CorporateActionType:
    if ratio < 1:
        return CorporateActionType.CONTRASPLIT
    if ratio < SCRIP_MAX_RATIO:
        return CorporateActionType.SCRIP
    return CorporateActionType.SPLIT


@dataclass(frozen=True)
class EodhdSplitAdapter:
    symbol: str
    instrument_id: int
    exchange: Exchange
    base_url: str
    api_key: str | None = field(default=None, repr=False)
    provider: str = PROVIDER
    table: str = "corporate_action"
    incremental: bool = False  # pocos registros: siempre la historia completa

    @property
    def dataset(self) -> str:
        return safe_dataset("splits", self.symbol)

    def watermark_filter(self) -> dict[str, object]:
        return {"instrument_id": self.instrument_id}

    def request(self, since: date | None) -> Request:
        del since
        return Request(
            url=f"{self.base_url}/splits/{quote(self.symbol, safe='')}",
            params=_params(self.api_key),
        )

    def transform(self, content: bytes, ctx: RawContext) -> pl.DataFrame:
        del ctx
        rows = []
        for r in _json_list(content, self.dataset):
            ex = date.fromisoformat(r["date"])
            text = str(r.get("split", ""))
            ratio = parse_split(text)
            if ratio == 1:
                continue
            rows.append(
                {
                    "instrument_id": self.instrument_id,
                    "action_type": split_type(ratio).value,
                    "valid_from": ex,
                    "ex_date": ex,
                    "ratio": ratio,
                    "detail": {"split": text},
                    "known_at": corporate_action_known_at(ex, self.exchange),
                    "naturaleza": Naturaleza.HECHO.value,
                    "quality_flag": QualityFlag.OK.value,
                    "quality_note": None,
                    "source": PROVIDER,
                    "source_record_id": f"{self.symbol}:split:{ex}",
                }
            )
        return pl.DataFrame(rows, schema=SPLIT_SCHEMA)


# --- Índices ------------------------------------------------------------------------------------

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


@dataclass(frozen=True)
class EodhdIndexAdapter:
    spec: EodhdIndexSpec
    base_url: str
    api_key: str | None = field(default=None, repr=False)
    provider: str = PROVIDER
    table: str = "index_level_daily"

    @property
    def dataset(self) -> str:
        return f"indice_{self.spec.code}"

    def watermark_filter(self) -> dict[str, object]:
        return {"index_code": self.spec.code}

    def request(self, since: date | None) -> Request:
        extra = {"period": "d"} | ({"from": since.isoformat()} if since else {})
        return Request(
            url=f"{self.base_url}/eod/{quote(self.spec.symbol, safe='')}",
            params=_params(self.api_key, **extra),
        )

    def transform(self, content: bytes, ctx: RawContext) -> pl.DataFrame:
        exchange = EXCHANGES[self.spec.exchange]
        rows = []
        for r in _json_list(content, self.dataset):
            level = _num(r.get("close"))
            if level is None or level <= 0:
                continue
            day = date.fromisoformat(r["date"])
            if not session_closed(day, exchange, ctx):
                continue  # sesión en curso: el nivel aún es provisional
            rows.append(
                {
                    "index_code": self.spec.code,
                    "valid_from": day,
                    "valid_to": day,
                    "level": level,
                    "return_type": self.spec.return_type,
                    "currency": self.spec.currency,
                    "known_at": price_known_at(day, exchange),
                    "naturaleza": Naturaleza.HECHO.value,
                    "quality_flag": QualityFlag.OK.value,
                    "quality_note": None,
                    "source": PROVIDER,
                    "source_record_id": f"{self.spec.symbol}:{day}",
                }
            )
        return pl.DataFrame(rows, schema=INDEX_SCHEMA)


def listing_adapters(
    base_url: str, api_key: str | None, config: EodhdConfig | None = None
) -> list[EodhdSymbolListAdapter]:
    config = config or load_eodhd_config()
    return [
        EodhdSymbolListAdapter(EXCHANGES[e.code], e.types, delisted, base_url, api_key)
        for e in config.exchanges
        for delisted in (False, True)
    ]


def index_adapters(
    base_url: str, api_key: str | None, config: EodhdConfig | None = None
) -> list[EodhdIndexAdapter]:
    config = config or load_eodhd_config()
    return [EodhdIndexAdapter(s, base_url, api_key) for s in config.indices]
