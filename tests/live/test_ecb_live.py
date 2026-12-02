"""Pruebas contra la API real del BCE (fuera de la CI): `uv run pytest -m live`.

Detectan cambios de formato. Hacen una petición pequeña por tipo de dataset.
"""

from __future__ import annotations

from datetime import UTC, date, datetime

import pytest

from inversion.providers.base import RawContext
from inversion.providers.config import load_providers_config
from inversion.providers.ecb import ecb_adapters
from inversion.providers.http import HttpClient

pytestmark = pytest.mark.live


def test_one_request_per_kind_parses() -> None:
    providers = load_providers_config()
    cfg = providers.get("ecb")
    seen: set[str] = set()
    with HttpClient(cfg, user_agent=providers.user_agent) as client:
        for adapter in ecb_adapters(cfg.base_url):
            if adapter.kind in seen or adapter.series.end is not None:
                continue
            seen.add(adapter.kind)
            req = adapter.request(date(2024, 3, 25))
            req.params["endPeriod"] = "2024-04-05"
            resp = client.get(req.url, req.params)
            df = adapter.transform(resp.content, RawContext(datetime.now(UTC), None))
            assert not df.is_empty(), adapter.dataset
    assert seen == {"fx", "rate", "curve"}
