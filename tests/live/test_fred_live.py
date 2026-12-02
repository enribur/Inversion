"""Prueba contra la API real de FRED/ALFRED (fuera de la CI): `uv run pytest -m live`.

Se salta si no hay FRED_API_KEY. Comprueba el formato real y que la respuesta no venga truncada.
"""

from __future__ import annotations

from datetime import UTC, date, datetime

import pytest

from inversion.providers.base import RawContext
from inversion.providers.config import load_providers_config
from inversion.providers.http import HttpClient
from inversion.providers.registry import adapters_for, missing_key

pytestmark = pytest.mark.live
DISCONTINUED = {"DEMUSD"}


@pytest.mark.skipif(bool(missing_key("fred")), reason="FRED_API_KEY no definida")
def test_every_series_parses_with_vintages() -> None:
    providers = load_providers_config()
    with HttpClient(providers.get("fred"), user_agent=providers.user_agent) as client:
        for adapter in adapters_for("fred", providers):
            # Series cerradas (DEMUSD: el marco desaparece en 2002) se piden desde su época.
            since = date(1995, 1, 1) if adapter.dataset in DISCONTINUED else date(2024, 1, 1)
            req = adapter.request(since)
            resp = client.get(req.url, req.params)
            df = adapter.transform(resp.content, RawContext(datetime.now(UTC), None))
            assert not df.is_empty(), adapter.dataset
