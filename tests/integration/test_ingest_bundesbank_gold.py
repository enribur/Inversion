"""Oro de Fráncfort (hito 1.1): carga, idempotencia y recarga desde raw."""

from __future__ import annotations

import os
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config

from inversion.core.config import REPO_ROOT
from inversion.ingest.runner import ingest_dataset, replay_dataset
from inversion.providers.bundesbank import BundesbankIndexAdapter, BundesbankSeries
from inversion.providers.config import ProviderConfig
from inversion.providers.http import HttpClient
from inversion.raw.store import RawStore

URL = os.environ.get("INVERSION_TEST_DATABASE_URL")
pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not URL, reason="INVERSION_TEST_DATABASE_URL no definida"),
]
CFG = ProviderConfig(
    base_url="https://x",
    license="test",
    min_interval_s=0,
    timeout_s=5,
    max_retries=1,
    backoff_s=0,
    correction_window_days=0,
)
SPEC = BundesbankSeries(
    code="ORO_FRANKFURT_DEM", key="BBEX3/D.X", kind="index", currency="DEM", end="1998-12"
)
ADAPTER = BundesbankIndexAdapter(SPEC, CFG.base_url)
CSV = (
    b"DATAFLOW;BBK_STD_FREQ;TIME_PERIOD;OBS_VALUE\n"
    b"BBK:BBEX3(1.0);D;1971-08-02;4748\n"
    b"BBK:BBEX3(1.0);D;1971-08-03;.\n"
    b"BBK:BBEX3(1.0);D;1998-12-30;15707\n"
)
T1 = datetime(2026, 12, 2, 12, 0, tzinfo=UTC)


@pytest.fixture(scope="module")
def engine() -> Iterator[sa.Engine]:
    assert URL
    eng = sa.create_engine(URL)
    cfg = Config(str(REPO_ROOT / "alembic.ini"))
    cfg.attributes["url"] = URL
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")
    yield eng
    command.downgrade(cfg, "base")
    eng.dispose()


def _ingest(engine: sa.Engine, store: RawStore) -> tuple[int, int]:
    with HttpClient(
        CFG,
        user_agent="t",
        transport=httpx.MockTransport(lambda req: httpx.Response(200, content=CSV)),
        sleep=lambda s: None,
        now=lambda: T1,
    ) as client:
        r = ingest_dataset(
            ADAPTER,
            engine=engine,
            store=store,
            client=client,
            correction_window_days=0,
            license="t",
        )
    return r.inserted_new, r.corrections


def _rows(engine: sa.Engine) -> list[tuple[object, ...]]:
    with engine.connect() as conn:
        return list(
            conn.execute(
                sa.text(
                    "SELECT valid_from, level, currency, naturaleza, quality_flag, known_at"
                    " FROM index_level_daily WHERE index_code = 'ORO_FRANKFURT_DEM' ORDER BY 1"
                )
            ).all()
        )


def test_gold_load_idempotent_and_replay(engine: sa.Engine, tmp_path: Path) -> None:
    store = RawStore(tmp_path / "raw")
    assert _ingest(engine, store) == (2, 0)
    assert _ingest(engine, store) == (0, 0)
    rows = _rows(engine)
    assert [(r[1], r[2], r[3], r[4]) for r in rows] == [
        (4748.0, "DEM", "hecho", "pit_aproximado"),
        (15707.0, "DEM", "hecho", "pit_aproximado"),
    ]
    with engine.begin() as conn:
        conn.execute(sa.text("DELETE FROM index_level_daily"))
    replay_dataset(ADAPTER, engine=engine, store=store)
    assert _rows(engine) == rows
