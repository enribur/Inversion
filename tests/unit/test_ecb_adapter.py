from __future__ import annotations

from datetime import UTC, date, datetime

import polars as pl
import pytest

from inversion.core.config import REPO_ROOT
from inversion.providers.base import RawContext
from inversion.providers.ecb import (
    EcbAdapter,
    EcbFormatError,
    EcbSeries,
    ecb_adapters,
    load_ecb_series,
    tenor_months,
)

FIX = REPO_ROOT / "tests" / "fixtures" / "ecb"
BASE = "https://data-api.ecb.europa.eu/service/data"
CTX = RawContext(datetime(2026, 12, 2, 18, 0, tzinfo=UTC), raw_file_id=1)
USD = EcbSeries(code="EURUSD", key="EXR/D.USD.EUR.SP00.A", start=date(1999, 1, 4))


def _read(name: str) -> bytes:
    return (FIX / name).read_bytes()


def test_config_builds_all_adapters() -> None:
    adapters = ecb_adapters(BASE, load_ecb_series())
    datasets = {a.dataset for a in adapters}
    assert {"fx_EURUSD", "rate_ESTR", "rate_EONIA", "curve_EA_AAA"} <= datasets
    assert len(datasets) == len(adapters)


def test_request_incremental_and_full() -> None:
    a = EcbAdapter("fx", USD, BASE)
    full = a.request(None)
    assert full.url == f"{BASE}/EXR/D.USD.EUR.SP00.A"
    assert full.params == {"format": "csvdata", "startPeriod": "1999-01-04"}
    assert a.request(date(2024, 3, 1)).params["startPeriod"] == "2024-03-01"
    assert a.request(date(1990, 1, 1)).params["startPeriod"] == "1999-01-04"


def test_fx_transform_skips_missing_values_and_applies_rule() -> None:
    df = EcbAdapter("fx", USD, BASE).transform(_read("fx_usd.csv"), CTX)
    assert df["pair"].unique().to_list() == ["EURUSD"]
    assert df["valid_from"].to_list() == [date(2024, 3, 27), date(2024, 3, 28), date(2024, 4, 2)]
    assert df["rate"].to_list() == [1.1, 1.101, 1.102]
    # 16:00 CET + 1 h; 27-03-2024 aún en invierno (UTC+1).
    assert df["known_at"][0] == datetime(2024, 3, 27, 16, 0, tzinfo=UTC)
    assert set(df["naturaleza"]) == {"hecho"}
    assert df["source_record_id"][0] == "EXR.D.USD.EUR.SP00.A:2024-03-27"


def test_non_official_status_is_estimate() -> None:
    df = EcbAdapter("fx", USD, BASE).transform(_read("fx_usd_corrected.csv"), CTX)
    row = df.filter(pl.col("valid_from") == date(2024, 4, 4)).row(0, named=True)
    assert row["naturaleza"] == "estimacion"
    assert row["quality_note"] == "OBS_STATUS=P"


def test_rate_transform_next_business_day() -> None:
    estr = EcbSeries(code="ESTR", key="EST/B.EU000A2X2A25.WT", start=date(2019, 10, 1), rule="estr")
    df = EcbAdapter("rate", estr, BASE).transform(_read("estr.csv"), CTX)
    assert df["rate_code"][0] == "ESTR"
    assert df["known_at"][0] == datetime(2024, 4, 2, 7, 0, tzinfo=UTC)


def test_curve_transform_maps_tenors() -> None:
    curve = EcbSeries(code="EA_AAA", key="YC/B.U2.EUR.4F.G_N_A.SV_C_YM", start=date(2004, 9, 6))
    a = EcbAdapter("curve", curve, BASE, ("SR_3M", "SR_10Y"))
    assert a.request(None).url.endswith("YC/B.U2.EUR.4F.G_N_A.SV_C_YM.SR_3M+SR_10Y")
    df = a.transform(_read("curve_aaa.csv"), CTX)
    assert dict(zip(df["tenor_months"], df["yield_pct"], strict=True)) == {3: 3.8, 120: 2.4}
    assert set(df["naturaleza"]) == {"estimacion"}  # ajuste Svensson (hito 0.9)


def test_curve_rejects_unexpected_tenor() -> None:
    curve = EcbSeries(code="EA_AAA", key="YC/B.U2.EUR.4F.G_N_A.SV_C_YM", start=date(2004, 9, 6))
    with pytest.raises(EcbFormatError):
        EcbAdapter("curve", curve, BASE, ("SR_3M",)).transform(_read("curve_aaa.csv"), CTX)


def test_rejects_unexpected_series() -> None:
    with pytest.raises(EcbFormatError):
        EcbAdapter("fx", USD, BASE).transform(_read("wrong_series.csv"), CTX)


def test_empty_response_means_no_data() -> None:
    assert EcbAdapter("fx", USD, BASE).transform(b"", CTX).is_empty()


def test_end_date_is_enforced() -> None:
    s = EcbSeries(
        code="EURUSD", key="EXR/D.USD.EUR.SP00.A", start=date(1999, 1, 4), end=date(2024, 3, 28)
    )
    df = EcbAdapter("fx", s, BASE).transform(_read("fx_usd.csv"), CTX)
    assert df["valid_from"].max() == date(2024, 3, 28)
    assert EcbAdapter("fx", s, BASE).request(None).params["endPeriod"] == "2024-03-28"


def test_rate_requires_rule() -> None:
    with pytest.raises(ValueError):
        EcbAdapter("rate", EcbSeries(code="X", key="EST/B.X", start=date(2020, 1, 1)), BASE)


@pytest.mark.parametrize(("code", "months"), [("SR_3M", 3), ("SR_1Y", 12), ("SR_30Y", 360)])
def test_tenor_months(code: str, months: int) -> None:
    assert tenor_months(code) == months
