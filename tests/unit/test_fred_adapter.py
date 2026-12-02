from __future__ import annotations

from datetime import UTC, date, datetime

import polars as pl
import pytest

from inversion.core.config import REPO_ROOT
from inversion.providers.base import RawContext
from inversion.providers.fred import (
    FredAdapter,
    FredFormatError,
    FredSeries,
    daily_known_at,
    load_fred_series,
    period_bounds,
    vintage_known_at,
)

FIX = REPO_ROOT / "tests" / "fixtures" / "fred"
BASE = "https://api.stlouisfed.org/fred"
CTX = RawContext(datetime(2026, 12, 2, 12, 0, tzinfo=UTC), raw_file_id=3)
CPI = FredSeries(code="CPI_US", fred_id="CPIAUCSL", frequency="m", unit="indice_1982_84")


def _read(name: str) -> bytes:
    return (FIX / name).read_bytes()


def test_config_loads() -> None:
    codes = {s.code for s in load_fred_series()}
    assert {"CPI_US", "GDP_REAL_US", "UST10Y_US"} <= codes


def test_request_full_and_incremental_and_key_not_in_repr() -> None:
    a = FredAdapter(CPI, BASE, api_key="CLAVE-SECRETA")
    full = a.request(None)
    assert full.url == f"{BASE}/series/observations"
    assert full.params["realtime_start"] == "1776-07-04"
    assert full.params["realtime_end"] == "9999-12-31"
    assert "observation_start" not in full.params
    assert full.params["api_key"] == "CLAVE-SECRETA"
    assert a.request(date(2024, 10, 1)).params["observation_start"] == "2024-10-01"
    assert "CLAVE-SECRETA" not in repr(a)
    assert "api_key" not in FredAdapter(CPI, BASE).request(None).params


def test_vintage_known_at_end_of_day_st_louis() -> None:
    # 23:59 CDT (UTC-5) del 11-09-2026 = 04:59 UTC del día 12.
    assert vintage_known_at(date(2026, 9, 11)) == datetime(2026, 9, 12, 4, 59, tzinfo=UTC)


def test_transform_versions_and_approximate_history() -> None:
    df = FredAdapter(CPI, BASE).transform(_read("cpi.json"), CTX)
    assert df.height == 4  # el "." no se carga
    aug = df.filter(pl.col("valid_from") == date(2026, 8, 1)).sort("known_at")
    assert aug["value"].to_list() == [300.0, 300.1]
    assert set(aug["quality_flag"]) == {"ok"}
    assert aug["known_at"][0] == vintage_known_at(date(2026, 9, 11))
    old = df.filter(pl.col("valid_from") == date(1950, 1, 1)).row(0, named=True)
    # Primera versión en ALFRED (1996) muy posterior a 1950: fin de mes + 45 días, aproximado.
    assert old["quality_flag"] == "pit_aproximado"
    assert old["known_at"].date() == date(1950, 3, 18)
    assert old["valid_to"] == date(1950, 1, 31)


def test_truncated_response_is_rejected() -> None:
    with pytest.raises(FredFormatError, match="paginar"):
        FredAdapter(CPI, BASE).transform(_read("truncated.json"), CTX)


def test_error_payload_is_rejected() -> None:
    with pytest.raises(FredFormatError):
        FredAdapter(CPI, BASE).transform(b'{"error_code":400,"error_message":"Bad"}', CTX)


def test_period_bounds() -> None:
    assert period_bounds(date(2026, 7, 1), "q") == (date(2026, 7, 1), date(2026, 9, 30))
    assert period_bounds(date(2026, 7, 3), "d") == (date(2026, 7, 3), date(2026, 7, 3))
    with pytest.raises(FredFormatError):
        period_bounds(date(2026, 8, 1), "q")


DGS10 = FredSeries(code="UST10Y_US", fred_id="DGS10", frequency="d", unit="pct")


def test_daily_series_request_without_vintages() -> None:
    a = FredAdapter(DGS10, BASE)
    assert (a.vintages, a.approximate_history) == (False, True)
    req = a.request(None)
    assert "realtime_start" not in req.params and "realtime_end" not in req.params
    assert a.request(date(2024, 1, 1)).params["observation_start"] == "2024-01-01"
    assert FredAdapter(CPI, BASE).vintages


def test_daily_known_at_four_weekdays() -> None:
    # Viernes 27-11-2026 + 4 días hábiles = jueves 03-12, 23:59 CST (UTC-6) = 05:59 UTC del 04-12.
    assert daily_known_at(date(2026, 11, 27)) == datetime(2026, 12, 4, 5, 59, tzinfo=UTC)


def test_daily_transform_is_approximate_history() -> None:
    df = FredAdapter(DGS10, BASE).transform(_read("dgs10.json"), CTX)
    assert df["valid_from"].to_list() == [
        date(2026, 11, 25),
        date(2026, 11, 27),
        date(2026, 11, 30),
    ]
    assert set(df["quality_flag"]) == {"pit_aproximado"}
    assert df["known_at"].to_list() == [daily_known_at(d) for d in df["valid_from"]]
    assert (df["valid_from"] == df["valid_to"]).all()


def test_daily_transform_rejects_duplicate_dates() -> None:
    doc = (
        b'{"count":2,"observations":[{"date":"2026-11-25","value":"1","realtime_start":"x"},'
        b'{"date":"2026-11-25","value":"2","realtime_start":"x"}]}'
    )
    with pytest.raises(FredFormatError, match="varias versiones"):
        FredAdapter(DGS10, BASE).transform(doc, CTX)
