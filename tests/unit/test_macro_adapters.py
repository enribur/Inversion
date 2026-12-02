from __future__ import annotations

from datetime import UTC, date, datetime

import polars as pl
import pytest

from inversion.core.config import REPO_ROOT
from inversion.ingest.periods import HISTORY_NOTE, PeriodFormatError, parse_period
from inversion.providers.base import RawContext
from inversion.providers.eurostat import (
    EurostatAdapter,
    EurostatFormatError,
    EurostatSeries,
    load_eurostat_series,
)
from inversion.providers.ine import IneAdapter, IneFormatError, IneSeries, load_ine_series

FIX = REPO_ROOT / "tests" / "fixtures"
CTX = RawContext(datetime(2026, 12, 2, 12, 0, tzinfo=UTC), raw_file_id=7)
ES_BASE = "https://ec.europa.eu/eurostat/api/dissemination/sdmx/2.1/data"
HICP_ES = EurostatSeries(
    code="HICP_ES",
    dataset="prc_hicp_minr",
    key="M.I25.TOTAL.ES",
    start="1996-01",
    unit="indice_2025",
    rule="eurostat_hicp",
)
GDP_EA = EurostatSeries(
    code="GDP_QOQ_EA",
    dataset="namq_10_gdp",
    key="Q.CLV_PCH_PRE.SCA.B1GQ.EA21",
    start="1995-Q1",
    unit="pct_trimestral",
    rule="eurostat_gdp",
)
CPI_YOY = IneSeries(
    code="CPI_YOY_ES", ine_code="IPC290750", start="1962-01", unit="pct_anual", rule="ine_cpi"
)


def _read(path: str) -> bytes:
    return (FIX / path).read_bytes()


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("2026-09", (date(2026, 9, 1), date(2026, 9, 30))),
        ("2024-02", (date(2024, 2, 1), date(2024, 2, 29))),
        ("2026-Q3", (date(2026, 7, 1), date(2026, 9, 30))),
        ("2026-Q1", (date(2026, 1, 1), date(2026, 3, 31))),
    ],
)
def test_parse_period(text: str, expected: tuple[date, date]) -> None:
    assert parse_period(text) == expected


@pytest.mark.parametrize("bad", ["2026", "2026-13", "2026-Q5", "2026-W01"])
def test_parse_period_rejects(bad: str) -> None:
    with pytest.raises(PeriodFormatError):
        parse_period(bad)


def test_config_series_load() -> None:
    assert {s.code for s in load_eurostat_series()} >= {"HICP_EA", "HICP_ES", "GDP_QOQ_ES"}
    assert {s.code for s in load_ine_series()} == {"CPI_ES", "CPI_YOY_ES"}


def test_eurostat_request() -> None:
    a = EurostatAdapter(HICP_ES, ES_BASE)
    assert a.request(None).url == f"{ES_BASE}/prc_hicp_minr/M.I25.TOTAL.ES"
    assert a.request(None).params == {"format": "SDMX-CSV", "startPeriod": "1996-01"}
    assert a.request(date(2024, 10, 17)).params["startPeriod"] == "2024-10"
    assert (
        EurostatAdapter(GDP_EA, ES_BASE).request(date(2024, 8, 1)).params["startPeriod"]
        == "2024-Q3"
    )


def test_eurostat_transform_history() -> None:
    df = EurostatAdapter(HICP_ES, ES_BASE).transform(_read("eurostat/hicp_es.csv"), CTX)
    assert df["valid_from"].to_list() == [date(2026, 8, 1), date(2026, 9, 1), date(2026, 11, 1)]
    assert df["valid_to"][0] == date(2026, 8, 31)
    assert set(df["quality_flag"]) == {"pit_aproximado"}
    # Fin de agosto + 25 días = 25-09-2026 a las 23:00 de Fráncfort (CEST) = 21:00 UTC.
    assert df["known_at"][0] == datetime(2026, 9, 25, 21, 0, tzinfo=UTC)
    nov = df.filter(pl.col("valid_from") == date(2026, 11, 1)).row(0, named=True)
    assert nov["naturaleza"] == "estimacion"
    assert nov["quality_note"].startswith("OBS_FLAG=e")
    assert HISTORY_NOTE in nov["quality_note"]


def test_eurostat_quarterly_and_provisional() -> None:
    df = EurostatAdapter(GDP_EA, ES_BASE).transform(_read("eurostat/gdp_ea.csv"), CTX)
    assert df["valid_from"].to_list() == [date(2026, 4, 1), date(2026, 7, 1)]
    assert df["naturaleza"].to_list() == ["hecho", "estimacion"]


def test_eurostat_rejects_mixed_series() -> None:
    with pytest.raises(EurostatFormatError):
        EurostatAdapter(HICP_ES, ES_BASE).transform(_read("eurostat/mixed.csv"), CTX)


def test_eurostat_empty() -> None:
    assert EurostatAdapter(HICP_ES, ES_BASE).transform(b"", CTX).is_empty()


def test_ine_request() -> None:
    a = IneAdapter(CPI_YOY, "https://servicios.ine.es/wstempus/js/ES")
    assert a.request(None).params == {"date": "19620101:20991231", "tip": "A"}
    assert a.request(date(2024, 5, 3)).params["date"] == "20240503:20991231"


def test_ine_transform() -> None:
    df = IneAdapter(CPI_YOY, "x").transform(_read("ine/cpi_yoy.json"), CTX)
    assert df["valid_from"].to_list() == [date(2026, 9, 1), date(2026, 10, 1), date(2026, 11, 1)]
    assert df["naturaleza"].to_list() == ["hecho", "hecho", "estimacion"]
    assert "T3_TipoDato=Avance" in df["quality_note"][2]
    # Fin de septiembre + 17 días = 17-10-2026 a las 23:00 de Madrid (CEST) = 21:00 UTC.
    assert df["known_at"][0] == datetime(2026, 10, 17, 21, 0, tzinfo=UTC)


def test_ine_rejects_other_series_and_non_monthly() -> None:
    with pytest.raises(IneFormatError):
        IneAdapter(CPI_YOY, "x").transform(_read("ine/other_series.json"), CTX)
    with pytest.raises(IneFormatError):
        IneAdapter(CPI_YOY, "x").transform(_read("ine/quarterly.json"), CTX)
    with pytest.raises(IneFormatError):
        IneAdapter(CPI_YOY, "x").transform(b"<html>error</html>", CTX)
