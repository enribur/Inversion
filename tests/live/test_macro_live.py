"""Pruebas contra las APIs reales de Eurostat e INE (fuera de la CI): `uv run pytest -m live`."""

from __future__ import annotations

from datetime import UTC, date, datetime

import pytest

from inversion.providers.base import RawContext
from inversion.providers.config import load_providers_config
from inversion.providers.http import HttpClient
from inversion.providers.registry import adapters_for

pytestmark = pytest.mark.live


@pytest.mark.parametrize("source", ["eurostat", "ine"])
def test_every_series_returns_recent_data(source: str) -> None:
    providers = load_providers_config()
    with HttpClient(providers.get(source), user_agent=providers.user_agent) as client:
        for adapter in adapters_for(source, providers):
            req = adapter.request(date(2025, 1, 1))
            resp = client.get(req.url, req.params)
            df = adapter.transform(resp.content, RawContext(datetime.now(UTC), None))
            assert not df.is_empty(), adapter.dataset
            assert df["valid_from"].max() >= date(2026, 1, 1), adapter.dataset
