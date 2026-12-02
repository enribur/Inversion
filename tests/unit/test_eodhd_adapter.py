from __future__ import annotations

from datetime import UTC, date, datetime

import polars as pl
import pytest

from inversion.core.config import REPO_ROOT
from inversion.ingest.known_at import EXCHANGES
from inversion.providers.base import RawContext
from inversion.providers.eodhd import (
    EodhdDividendAdapter,
    EodhdFormatError,
    EodhdIndexAdapter,
    EodhdIndexSpec,
    EodhdPriceAdapter,
    EodhdSplitAdapter,
    EodhdSymbolListAdapter,
    index_adapters,
    listing_adapters,
    load_eodhd_config,
    parse_split,
    safe_dataset,
)

FIX = REPO_ROOT / "tests" / "fixtures" / "eodhd"
BASE = "https://eodhd.com/api"
CTX = RawContext(datetime(2026, 12, 2, 22, 0, tzinfo=UTC), raw_file_id=7)
XETRA = EXCHANGES["XETRA"]
MC = EXCHANGES["MC"]


def _read(name: str) -> bytes:
    return (FIX / name).read_bytes()


def test_config_and_adapter_lists() -> None:
    cfg = load_eodhd_config()
    assert {e.code for e in cfg.exchanges} >= {"XETRA", "LSE", "MC"}
    listings = listing_adapters(BASE, "K", cfg)
    assert len(listings) == 2 * len(cfg.exchanges)
    assert {a.dataset for a in listings} >= {"simbolos_MC", "simbolos_MC_deslistados"}
    assert {a.spec.code for a in index_adapters(BASE, "K", cfg)} >= {"IBEX35"}


def test_symbol_list_request_and_transform() -> None:
    a = EodhdSymbolListAdapter(
        XETRA, ("ETF", "ETC"), delisted=False, base_url=BASE, api_key="CLAVE-XYZ"
    )
    req = a.request(None)
    assert req.url == f"{BASE}/exchange-symbol-list/XETRA"
    assert req.params == {"fmt": "json", "api_token": "CLAVE-XYZ"}
    assert "CLAVE-XYZ" not in repr(a)
    d = EodhdSymbolListAdapter(XETRA, ("ETF",), delisted=True, base_url=BASE)
    assert d.request(None).params == {"fmt": "json", "delisted": "1"}
    df = a.transform(_read("symbols_xetra.json"), CTX)
    assert df["provider_symbol"].to_list() == ["AAAA.XETRA", "BBBB.XETRA", "DDDD.XETRA"]
    assert df["instrument_type"].to_list() == ["etf", "etc", "etf"]
    assert df["isin"].to_list() == ["IE0000000001", "DE0000000002", None]  # "XX" no es un ISIN
    assert df["currency"].to_list() == ["EUR", "EUR", "EUR"]
    assert set(df["listing_status"]) == {"activo"}
    assert set(d.transform(_read("symbols_xetra.json"), CTX)["listing_status"]) == {"deslistado"}


def test_price_transform_unadjusted_with_no_trade_rows() -> None:
    a = EodhdPriceAdapter("AAAA.XETRA", 11, XETRA, "EUR", BASE, api_key="S")
    assert a.request(date(2026, 11, 1)).params["from"] == "2026-11-01"
    assert a.request(None).url == f"{BASE}/eod/AAAA.XETRA"
    df = a.transform(_read("eod_split.json"), CTX)
    assert df.height == 4  # la fila sin cierre no se carga
    assert df["close"].to_list()[:2] == [499.2, 129.0]  # sin ajustar: el salto del split se ve
    flags = dict(zip(df["valid_from"].to_list(), df["quality_flag"].to_list(), strict=True))
    assert flags[date(2026, 6, 30)] == "cuarentena"
    assert flags[date(2026, 6, 29)] == "ok"
    # Verano: 17:30 CEST = 15:30 UTC, + 3 h. Invierno: 17:30 CET = 16:30 UTC, + 3 h.
    known = dict(zip(df["valid_from"].to_list(), df["known_at"].to_list(), strict=True))
    assert known[date(2026, 6, 26)] == datetime(2026, 6, 26, 18, 30, tzinfo=UTC)
    assert known[date(2026, 12, 1)] == datetime(2026, 12, 1, 19, 30, tzinfo=UTC)
    assert set(df["instrument_id"]) == {11} and set(df["currency"]) == {"EUR"}


def test_free_plan_warning_is_rejected() -> None:
    a = EodhdPriceAdapter("SAN.MC", 1, MC, "EUR", BASE)
    with pytest.raises(EodhdFormatError, match="aviso"):
        a.transform(_read("warning.json"), CTX)
    with pytest.raises(EodhdFormatError):
        a.transform(b'{"error": "x"}', CTX)


def test_dividends_known_at_and_same_ex_date() -> None:
    a = EodhdDividendAdapter("SAN.MC", 5, MC, "EUR", BASE)
    df = a.transform(_read("div.json"), CTX).sort("ex_date")
    assert df["ex_date"].to_list() == [date(2026, 4, 28), date(2026, 10, 30), date(2026, 11, 20)]
    assert df["amount"].to_list() == pytest.approx([0.0515, 0.06, 0.15])  # sin ajustar; suma
    first, second, third = df.iter_rows(named=True)
    # Con anuncio: fin del día de anuncio (23:59 CET = 22:59 UTC).
    assert first["known_at"] == datetime(2026, 2, 24, 22, 59, tzinfo=UTC)
    # Sin anuncio: inicio del día ex en Madrid (00:00 CET = 23:00 UTC del día anterior).
    assert second["known_at"] == datetime(2026, 10, 29, 23, 0, tzinfo=UTC)
    assert third["quality_note"] == "varios pagos con el mismo día ex, sumados"
    assert (df["valid_from"] == df["ex_date"]).all()


def test_splits_parse_and_types() -> None:
    a = EodhdSplitAdapter("SAN.MC", 5, MC, BASE)
    df = a.transform(_read("splits.json"), CTX)
    assert df["action_type"].to_list() == ["scrip", "split", "contrasplit"]
    assert df["ratio"].to_list() == pytest.approx([66 / 65, 7.0, 0.1])
    assert a.incremental is False
    assert parse_split("4.000000/1.000000") == 4.0
    with pytest.raises(EodhdFormatError):
        parse_split("4:1")
    with pytest.raises(EodhdFormatError):
        parse_split("1/0")


def test_index_transform() -> None:
    spec = EodhdIndexSpec(
        code="IBEX35", symbol="IBEX.INDX", exchange="MC", currency="EUR", return_type="precio"
    )
    df = EodhdIndexAdapter(spec, BASE).transform(_read("eod_split.json"), CTX)
    assert df.height == 4
    assert set(df["index_code"]) == {"IBEX35"} and set(df["return_type"]) == {"precio"}
    assert df.schema["known_at"] == pl.Datetime("us", "UTC")


def test_safe_dataset_names() -> None:
    assert safe_dataset("eod", "BRK-B.US") == "eod_BRK-B.US"
    assert safe_dataset("eod", "A&B/C.LSE") == "eod_A_B_C.LSE"


def test_open_session_is_not_loaded() -> None:
    # Descarga a las 14:00 UTC del 01-12: la sesión de Xetra cierra a las 16:30 UTC (+ 3 h de
    # margen). La fila del día es provisional y no se carga; la del 30-06 sí.
    midday = RawContext(datetime(2026, 12, 1, 14, 0, tzinfo=UTC), raw_file_id=1)
    df = EodhdPriceAdapter("AAAA.XETRA", 11, XETRA, "EUR", BASE).transform(
        _read("eod_split.json"), midday
    )
    assert date(2026, 12, 1) not in df["valid_from"].to_list()
    assert df.height == 3
    spec = EodhdIndexSpec(
        code="IBEX35", symbol="IBEX.INDX", exchange="MC", currency="EUR", return_type="precio"
    )
    idx = EodhdIndexAdapter(spec, BASE).transform(_read("eod_split.json"), midday)
    assert date(2026, 12, 1) not in idx["valid_from"].to_list()


def test_unix_epoch_row_is_dropped_but_real_1969_history_is_kept() -> None:
    a = EodhdPriceAdapter("X.SW", 3, EXCHANGES["SW"], "CHF", BASE)
    df = a.transform(_read("eod_epoch.json"), CTX)
    assert df["valid_from"].to_list() == [date(2003, 12, 1), date(2003, 12, 2)]
    real = (
        b'[{"date":"1969-12-30","close":92.0,"volume":1},{"date":"1969-12-31","close":92.1,'
        b'"volume":1},{"date":"1970-01-02","close":93.0,"volume":1}]'
    )
    assert a.transform(real, CTX).height == 3  # historia continua: no es un error
