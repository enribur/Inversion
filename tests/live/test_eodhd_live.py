"""Prueba contra la API real de EODHD (fuera de la CI): `uv run pytest -m live`.

Se salta sin EODHD_API_KEY. Gasta unas 5 llamadas del límite diario.
"""

from __future__ import annotations

from datetime import UTC, date, datetime

import polars as pl
import pytest

from inversion.ingest.known_at import EXCHANGES
from inversion.providers.base import RawContext
from inversion.providers.config import load_providers_config
from inversion.providers.eodhd import (
    EodhdPriceAdapter,
    EodhdSplitAdapter,
    EodhdSymbolListAdapter,
    index_adapters,
)
from inversion.providers.http import HttpClient
from inversion.providers.registry import missing_key

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(bool(missing_key("eodhd")), reason="EODHD_API_KEY no definida"),
]
CTX = RawContext(datetime.now(UTC), None)


def _get(adapter, since: date | None = None) -> pl.DataFrame:  # type: ignore[no-untyped-def]
    providers = load_providers_config()
    with HttpClient(providers.get("eodhd"), user_agent=providers.user_agent) as client:
        req = adapter.request(since)
        return adapter.transform(client.get(req.url, req.params).content, CTX)


def _key() -> str:
    return load_providers_config().get("eodhd").api_key()


def test_close_is_unadjusted_across_apple_split() -> None:
    base = load_providers_config().get("eodhd").base_url
    df = _get(
        EodhdPriceAdapter("AAPL.US", 1, EXCHANGES["US"], "USD", base, _key()), date(2020, 8, 26)
    )
    close = dict(zip(df["valid_from"].to_list(), df["close"].to_list(), strict=False))
    assert close[date(2020, 8, 28)] > 3 * close[date(2020, 8, 31)]  # split 4:1 visible


def test_santander_scrip_dividends_as_small_splits() -> None:
    base = load_providers_config().get("eodhd").base_url
    df = _get(EodhdSplitAdapter("SAN.MC", 1, EXCHANGES["MC"], base, _key()))
    assert "scrip" in set(df["action_type"])


def test_ibex_close_matches_official_level() -> None:
    base = load_providers_config().get("eodhd").base_url
    ibex = next(a for a in index_adapters(base, _key()) if a.spec.code == "IBEX35")
    df = _get(ibex, date(2020, 3, 10))
    level = df.filter(pl.col("valid_from") == date(2020, 3, 16))["level"][0]
    assert level == pytest.approx(6107.2, rel=0.005)  # cierre oficial de BME del 16-03-2020


def test_xetra_list_has_core_ucits_etf() -> None:
    base = load_providers_config().get("eodhd").base_url
    adapter = EodhdSymbolListAdapter(EXCHANGES["XETRA"], ("ETF",), False, base, _key())
    df = _get(adapter)
    row = df.filter(pl.col("provider_symbol") == "EUNL.XETRA").row(0, named=True)
    assert row["isin"] == "IE00B4L5Y983"
