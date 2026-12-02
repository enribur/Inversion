"""Ingesta de extremo a extremo con PostgreSQL: idempotencia, correcciones y reproceso desde raw."""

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
from inversion.ingest.runner import ingest_dataset, replay_dataset
from inversion.pit.api import SqlPitReader
from inversion.providers.config import ProviderConfig
from inversion.providers.ecb import EcbAdapter, EcbSeries
from inversion.providers.http import HttpClient
from inversion.raw.manifest import iter_raw_files, verify_raw
from inversion.raw.store import RawStore

URL = os.environ.get("INVERSION_TEST_DATABASE_URL")
pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not URL, reason="INVERSION_TEST_DATABASE_URL no definida"),
]
FIX = REPO_ROOT / "tests" / "fixtures" / "ecb"
CFG = ProviderConfig(
    base_url="https://data-api.ecb.europa.eu/service/data",
    license="test",
    min_interval_s=0,
    timeout_s=5,
    max_retries=1,
    backoff_s=0,
    correction_window_days=15,
)
ADAPTER = EcbAdapter(
    "fx",
    EcbSeries(code="EURUSD", key="EXR/D.USD.EUR.SP00.A", start=date(1999, 1, 4)),
    CFG.base_url,
)
T1 = datetime(2024, 4, 3, 9, 0, tzinfo=UTC)
T2 = datetime(2024, 4, 4, 9, 0, tzinfo=UTC)
T3 = datetime(2024, 4, 5, 9, 0, tzinfo=UTC)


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


def _client(fixture: str, fetched_at: datetime, requests: list[httpx.Request]) -> HttpClient:
    def handler(req: httpx.Request) -> httpx.Response:
        requests.append(req)
        return httpx.Response(
            200, content=(FIX / fixture).read_bytes(), headers={"content-type": "text/csv"}
        )

    return HttpClient(
        CFG,
        user_agent="test",
        transport=httpx.MockTransport(handler),
        sleep=lambda s: None,
        now=lambda: fetched_at,
    )


def _ingest(
    engine: sa.Engine, store: RawStore, fixture: str, at: datetime, requests: list[httpx.Request]
):  # type: ignore[no-untyped-def]
    with _client(fixture, at, requests) as client:
        return ingest_dataset(
            ADAPTER,
            engine=engine,
            store=store,
            client=client,
            correction_window_days=15,
            license="test",
        )


def _table(engine: sa.Engine) -> pl.DataFrame:
    t = metadata.tables["fx_rate_daily"]
    cols = [
        "pair",
        "valid_from",
        "rate",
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


def test_ingest_idempotent_corrections_and_replay(engine: sa.Engine, tmp_path: Path) -> None:
    store = RawStore(tmp_path / "raw")
    reqs: list[httpx.Request] = []

    first = _ingest(engine, store, "fx_usd.csv", T1, reqs)
    assert (first.inserted_new, first.unchanged, first.corrections) == (3, 0, 0)
    assert reqs[-1].url.params["startPeriod"] == "1999-01-04"

    # Misma respuesta otra vez: nada nuevo. Petición incremental con ventana de correcciones.
    again = _ingest(engine, store, "fx_usd.csv", T2, reqs)
    assert (again.inserted_new, again.unchanged, again.corrections) == (0, 3, 0)
    assert reqs[-1].url.params["startPeriod"] == "2024-03-18"  # 02-04 menos 15 días

    # La fuente corrige el 28-03 y publica el 04-04.
    fixed = _ingest(engine, store, "fx_usd_corrected.csv", T3, reqs)
    assert (fixed.inserted_new, fixed.unchanged, fixed.corrections) == (1, 2, 1)

    df = _table(engine)
    versions = df.filter(pl.col("valid_from") == date(2024, 3, 28)).sort("known_at")
    assert versions["rate"].to_list() == [1.101, 1.1015]
    assert versions["known_at"][1] == T3  # la corrección se conoce cuando se descarga

    with engine.connect() as conn:
        events = (
            conn.execute(sa.text("SELECT check_name, detail FROM quality_event")).mappings().all()
        )
        manifest = list(iter_raw_files(conn, provider="ecb", dataset="fx_EURUSD"))
    assert [e["check_name"] for e in events] == ["correccion_fuente"]
    assert events[0]["detail"]["anterior"] == {"rate": 1.101, "naturaleza": "hecho"}
    assert len(manifest) == 3  # una fila por descarga...
    assert len(list((tmp_path / "raw").rglob("*.zst"))) == 2  # ...pero ficheros por contenido

    # Lectura PIT: antes de la corrección se ve el valor original.
    reader = SqlPitReader(engine, metadata)
    before = reader.read("fx_rate_daily", T2, filters={"pair": "EURUSD"})
    after = reader.read("fx_rate_daily", T3, filters={"pair": "EURUSD"})
    assert before.filter(pl.col("valid_from") == date(2024, 3, 28))["rate"][0] == 1.101
    assert after.filter(pl.col("valid_from") == date(2024, 3, 28))["rate"][0] == 1.1015

    # Reproceso desde raw sobre la tabla vacía: mismas filas exactas.
    original = _table(engine)
    with engine.begin() as conn:
        conn.execute(sa.text("DELETE FROM fx_rate_daily"))
        conn.execute(sa.text("DELETE FROM quality_event"))
    replay_dataset(ADAPTER, engine=engine, store=store)
    assert_frame_equal(_table(engine), original)

    with engine.connect() as conn:
        assert verify_raw(conn, store).ok
