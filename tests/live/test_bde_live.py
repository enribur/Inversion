"""Prueba contra el CSV real del Banco de España (fuera de la CI): `uv run pytest -m live`."""

from __future__ import annotations

from datetime import UTC, date, datetime

import pytest

from inversion.providers.base import RawContext
from inversion.providers.config import load_providers_config
from inversion.providers.http import HttpClient
from inversion.providers.registry import adapters_for

pytestmark = pytest.mark.live


def test_letras_file_parses_with_recent_data() -> None:
    providers = load_providers_config()
    with HttpClient(providers.get("bde"), user_agent=providers.user_agent) as client:
        for adapter in adapters_for("bde", providers):
            req = adapter.request(None)
            df = adapter.transform(
                client.get(req.url, req.params).content, RawContext(datetime.now(UTC), None)
            )
            assert df["valid_from"].max() >= date(2026, 1, 1)
