"""Vintages reales (ALFRED): idempotencia, vintages diferidos, reescrituras y lectura PIT."""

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
from inversion.pit.api import SqlPitReader
from inversion.providers.config import ProviderConfig
from inversion.providers.fred import FredAdapter, FredSeries, vintage_known_at
from inversion.providers.http import HttpClient
from inversion.raw.store import RawStore

URL = os.environ.get("INVERSION_TEST_DATABASE_URL")
pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not URL, reason="INVERSION_TEST_DATABASE_URL no definida"),
]
FIX = REPO_ROOT / "tests" / "fixtures" / "fred"
CFG = ProviderConfig(
    base_url="https://api.stlouisfed.org/fred",
    license="test",
    api_key_env="X",
    secret_params=("api_key",),
    min_interval_s=0,
    timeout_s=5,
    max_retries=1,
    backoff_s=0,
    correction_window_days=730,
)
ADAPTER = FredAdapter(
    FredSeries(code="CPI_US", fred_id="CPIAUCSL", frequency="m", unit="indice_1982_84"),
    CFG.base_url,
    api_key="CLAVE-DE-PRUEBA",
)
T1 = datetime(2026, 12, 2, 12, 0, tzinfo=UTC)
T2 = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)  # el vintage del 11-12 aún no ha "llegado"
T3 = datetime(2026, 12, 12, 12, 0, tzinfo=UTC)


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


def _ingest(
    engine: sa.Engine, store: RawStore, fixture: str, at: datetime, seen: list[httpx.Request]
) -> LoadResult:
    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req)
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
            correction_window_days=730,
            license="test",
        )


def _rows(engine: sa.Engine) -> pl.DataFrame:
    t = metadata.tables["macro_observation"]
    cols = ["series_code", "valid_from", "value", "known_at", "quality_flag", "raw_file_id"]
    with engine.connect() as conn:
        rows = (
            conn.execute(sa.select(*[t.c[c] for c in cols]).order_by(t.c.valid_from, t.c.known_at))
            .mappings()
            .all()
        )
    return pl.DataFrame([dict(r) for r in rows])


def test_alfred_vintages(engine: sa.Engine, tmp_path: Path) -> None:
    store = RawStore(tmp_path / "raw")
    seen: list[httpx.Request] = []
    first = _ingest(engine, store, "cpi.json", T1, seen)
    assert first.inserted_new == 4
    assert seen[0].url.params["api_key"] == "CLAVE-DE-PRUEBA"
    with engine.connect() as conn:
        manifest = conn.execute(sa.text("SELECT endpoint, params::text FROM raw_file")).all()
    assert all("CLAVE-DE-PRUEBA" not in f"{e}{p}" for e, p in manifest)

    again = _ingest(engine, store, "cpi.json", T1, seen)
    assert (again.inserted_new, again.unchanged) == (0, 4)

    # Fuente que reescribe un vintage ya guardado y publica vintages del 11-12 (aún no conocidos).
    second = _ingest(engine, store, "cpi_next.json", T2, seen)
    assert second.inserted_new == 0
    with engine.connect() as conn:
        events = conn.execute(sa.text("SELECT check_name, severity FROM quality_event")).all()
    assert events == [("vintage_reescrito", "warning")]
    sep = _rows(engine).filter(pl.col("valid_from") == date(2026, 9, 1))
    assert sep["value"].to_list() == [301.0]  # lo guardado no se toca

    third = _ingest(engine, store, "cpi_next.json", T3, seen)
    assert third.inserted_new == 2  # vintages del 11-12 para septiembre y noviembre

    reader = SqlPitReader(engine, metadata)

    def value_at(as_of: datetime, period: date) -> float:
        df = reader.read("macro_observation", as_of, filters={"series_code": "CPI_US"})
        return float(df.filter(pl.col("valid_from") == period)["value"][0])

    assert value_at(datetime(2026, 10, 1, tzinfo=UTC), date(2026, 8, 1)) == 300.0
    assert value_at(datetime(2026, 11, 1, tzinfo=UTC), date(2026, 8, 1)) == 300.1
    assert value_at(vintage_known_at(date(2026, 12, 11)), date(2026, 9, 1)) == 301.2

    original = _rows(engine)
    with engine.begin() as conn:
        conn.execute(sa.text("DELETE FROM macro_observation"))
        conn.execute(sa.text("DELETE FROM quality_event"))
    replay_dataset(ADAPTER, engine=engine, store=store)
    assert_frame_equal(_rows(engine), original)


def test_daily_series_history_then_download_time(engine: sa.Engine, tmp_path: Path) -> None:
    daily = FredAdapter(
        FredSeries(code="UST10Y_US", fred_id="DGS10", frequency="d", unit="pct"),
        CFG.base_url,
        api_key="CLAVE-DE-PRUEBA",
    )
    store = RawStore(tmp_path / "raw")

    def ingest(fixture: str, at: datetime) -> LoadResult:
        transport = httpx.MockTransport(
            lambda req: httpx.Response(200, content=(FIX / fixture).read_bytes())
        )
        with HttpClient(
            CFG, user_agent="t", transport=transport, sleep=lambda s: None, now=lambda: at
        ) as client:
            return ingest_dataset(
                daily,
                engine=engine,
                store=store,
                client=client,
                correction_window_days=730,
                license="test",
            )

    t1 = datetime(2026, 12, 2, 12, 0, tzinfo=UTC)
    t2 = datetime(2026, 12, 4, 12, 0, tzinfo=UTC)
    assert ingest("dgs10.json", t1).inserted_new == 3
    assert ingest("dgs10.json", t1).inserted_new == 0
    rows = _rows(engine).filter(pl.col("series_code") == "UST10Y_US")
    assert set(rows["quality_flag"]) == {"pit_aproximado"}
    # known_at = min(regla, descarga): ningún dato se conoce después de haberse descargado.
    assert (rows["known_at"] <= t1).all()

    second = ingest("dgs10_next.json", t2)
    assert (second.inserted_new, second.corrections) == (1, 1)
    latest = _rows(engine).filter(
        (pl.col("series_code") == "UST10Y_US") & (pl.col("known_at") == t2)
    )
    assert sorted(latest["valid_from"].to_list()) == [date(2026, 11, 27), date(2026, 12, 1)]
    assert set(latest["quality_flag"]) == {"ok"}
