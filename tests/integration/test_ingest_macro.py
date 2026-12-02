"""Fuentes sin vintages: histórico `pit_aproximado` y, después, known_at = instante de descarga."""

from __future__ import annotations

import os
from collections.abc import Iterator
from datetime import UTC, date, datetime
from pathlib import Path

import httpx
import polars as pl
import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from polars.testing import assert_frame_equal

from inversion.core.config import REPO_ROOT
from inversion.db.schema import metadata
from inversion.ingest.load import LoadResult
from inversion.ingest.runner import ingest_dataset, replay_dataset
from inversion.providers.config import ProviderConfig
from inversion.providers.eurostat import EurostatAdapter, EurostatSeries
from inversion.providers.http import HttpClient
from inversion.raw.store import RawStore

URL = os.environ.get("INVERSION_TEST_DATABASE_URL")
pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not URL, reason="INVERSION_TEST_DATABASE_URL no definida"),
]
FIX = REPO_ROOT / "tests" / "fixtures" / "eurostat"
CFG = ProviderConfig(
    base_url="https://ec.europa.eu/eurostat/api/dissemination/sdmx/2.1/data",
    license="test",
    min_interval_s=0,
    timeout_s=5,
    max_retries=1,
    backoff_s=0,
    correction_window_days=800,
)
ADAPTER = EurostatAdapter(
    EurostatSeries(
        code="HICP_ES",
        dataset="prc_hicp_minr",
        key="M.I25.TOTAL.ES",
        start="1996-01",
        unit="indice_2025",
        rule="eurostat_hicp",
    ),
    CFG.base_url,
)
T1 = datetime(2026, 12, 2, 12, 0, tzinfo=UTC)
T2 = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)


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


def _ingest(engine: sa.Engine, store: RawStore, fixture: str, at: datetime) -> LoadResult:
    def handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=(FIX / fixture).read_bytes())

    with HttpClient(
        CFG,
        user_agent="t",
        transport=httpx.MockTransport(handler),
        sleep=lambda s: None,
        now=lambda: at,
    ) as client:
        return ingest_dataset(
            ADAPTER,
            engine=engine,
            store=store,
            client=client,
            correction_window_days=800,
            license="test",
        )


def _rows(engine: sa.Engine) -> pl.DataFrame:
    t = metadata.tables["macro_observation"]
    cols = [
        "series_code",
        "valid_from",
        "valid_to",
        "value",
        "unit",
        "known_at",
        "naturaleza",
        "quality_flag",
        "quality_note",
        "source_record_id",
        "raw_file_id",
    ]
    with engine.connect() as conn:
        rows = (
            conn.execute(sa.select(*[t.c[c] for c in cols]).order_by(t.c.valid_from, t.c.known_at))
            .mappings()
            .all()
        )
    return pl.DataFrame([dict(r) for r in rows])


def test_history_then_download_time(engine: sa.Engine, tmp_path: Path) -> None:
    store = RawStore(tmp_path / "raw")
    first = _ingest(engine, store, "hicp_es.csv", T1)
    assert (first.inserted_new, first.corrections) == (3, 0)
    df = _rows(engine)
    assert set(df["quality_flag"]) == {"pit_aproximado"}
    assert (df["known_at"] < T1).sum() == 2  # agosto y septiembre: regla conservadora pasada
    # El avance de noviembre ya se ve el 02-12: la regla (25-12) se recorta al instante de descarga.
    assert df.filter(pl.col("valid_from") == date(2026, 11, 1))["known_at"][0] == T1

    second = _ingest(engine, store, "hicp_es_next.csv", T2)
    assert (second.inserted_new, second.unchanged, second.corrections) == (1, 2, 1)
    df = _rows(engine)
    nov = df.filter(pl.col("valid_from") == date(2026, 11, 1)).sort("known_at")
    assert nov["value"].to_list() == [105.1, 105.2]
    assert nov["naturaleza"].to_list() == ["estimacion", "hecho"]  # avance → definitivo
    last = nov.row(1, named=True)
    assert last["known_at"] == T2 and last["quality_flag"] == "ok"
    assert last["quality_note"] is None
    dec = df.filter(pl.col("valid_from") == date(2026, 12, 1)).row(0, named=True)
    # Un dato nuevo en la ingesta diaria: conocido cuando se descargó, no antes.
    assert dec["known_at"] == T2 and dec["quality_flag"] == "ok"
    assert dec["quality_note"] == "OBS_FLAG=e"

    original = _rows(engine)
    with engine.begin() as conn:
        conn.execute(sa.text("DELETE FROM macro_observation"))
        conn.execute(sa.text("DELETE FROM quality_event"))
    replay_dataset(ADAPTER, engine=engine, store=store)
    assert_frame_equal(_rows(engine), original)
