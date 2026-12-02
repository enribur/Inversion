"""Series largas: histórico `pit_aproximado`, revisión de la historia por la fuente (French y AQR
rehacen toda la serie), idempotencia y reproceso desde raw."""

from __future__ import annotations

import io
import os
import zipfile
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
from inversion.providers.http import HttpClient
from inversion.providers.longhist import FrenchAdapter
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
ADAPTER = FrenchAdapter("FF_US", "F-F_Research_Data_Factors", CFG.base_url)
T1 = datetime(2026, 12, 2, 12, 0, tzinfo=UTC)
T2 = datetime(2027, 1, 5, 12, 0, tzinfo=UTC)


def _csv(rows: list[str]) -> bytes:
    text = "Notas\n\n,Mkt-RF,SMB,HML,RF\n" + "\n".join(rows) + "\n\n Annual Factors\n"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("F-F_Research_Data_Factors.csv", text)
    return buf.getvalue()


V1 = _csv(["192607, 2.89, -2.42, -2.75, 0.22", "202609, 1.00, 0.10, 0.20, 0.35"])
# Un mes después: julio de 1926 revisado (nueva base de CRSP) y octubre de 2026 nuevo.
V2 = _csv(
    [
        "192607, 2.96, -2.42, -2.75, 0.22",
        "202609, 1.00, 0.10, 0.20, 0.35",
        "202610, -0.50, 0.00, 0.10, 0.34",
    ]
)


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


def _ingest(engine: sa.Engine, store: RawStore, content: bytes, at: datetime) -> LoadResult:
    with HttpClient(
        CFG,
        user_agent="t",
        transport=httpx.MockTransport(lambda req: httpx.Response(200, content=content)),
        sleep=lambda s: None,
        now=lambda: at,
    ) as client:
        return ingest_dataset(
            ADAPTER,
            engine=engine,
            store=store,
            client=client,
            correction_window_days=0,
            license="t",
        )


def _rows(engine: sa.Engine) -> pl.DataFrame:
    t = metadata.tables["long_history_series"]
    skip = {"id", "ingested_at"}
    with engine.connect() as conn:
        rows = (
            conn.execute(
                sa.select(*[c for c in t.c if c.name not in skip]).order_by(
                    t.c.series_code, t.c.valid_from, t.c.known_at
                )
            )
            .mappings()
            .all()
        )
    return pl.DataFrame([dict(r) for r in rows], infer_schema_length=None)


def test_french_history_revision_and_replay(engine: sa.Engine, tmp_path: Path) -> None:
    store = RawStore(tmp_path / "raw")
    first = _ingest(engine, store, V1, T1)
    assert (first.inserted_new, first.corrections) == (8, 0)
    df = _rows(engine)
    assert set(df["quality_flag"]) == {"pit_aproximado"}
    assert set(df["unit"]) == {"pct_mensual"} and set(df["currency"]) == {"USD"}

    again = _ingest(engine, store, V1, T1)
    assert (again.inserted_new, again.corrections) == (0, 0)

    second = _ingest(engine, store, V2, T2)
    assert (second.inserted_new, second.corrections) == (4, 1)
    reader = SqlPitReader(engine, metadata)

    def mkt_1926(as_of: datetime) -> float:
        df = reader.read("long_history_series", as_of, filters={"series_code": "FF_US_MKTRF"})
        return float(df.filter(pl.col("valid_from") == date(1926, 7, 1))["value"].item())

    # Antes de descargar la revisión se ve el valor antiguo; después, el nuevo.
    assert mkt_1926(T2.replace(day=4)) == pytest.approx(2.89)
    assert mkt_1926(T2) == pytest.approx(2.96)
    october = reader.read("long_history_series", T2, filters={"series_code": "FF_US_RF"})
    new = october.filter(pl.col("valid_from") == date(2026, 10, 1)).row(0, named=True)
    assert new["known_at"] == T2 and new["quality_flag"] == "ok"

    original = _rows(engine).drop("raw_file_id")
    with engine.begin() as conn:
        conn.execute(sa.text("DELETE FROM long_history_series"))
        conn.execute(sa.text("DELETE FROM quality_event"))
    replay_dataset(ADAPTER, engine=engine, store=store)
    assert_frame_equal(_rows(engine).drop("raw_file_id"), original)


def test_reclassify_naturaleza_keeps_history_and_loader_detects_changes(
    engine: sa.Engine, tmp_path: Path
) -> None:
    """Hito 0.9: la reclasificación escribe versiones nuevas fechadas hoy (sin UPDATE), es
    idempotente, y el cargador trata un cambio de naturaleza como corrección."""
    from inversion.core.enums import Naturaleza
    from inversion.ingest.load import reclassify_naturaleza

    with engine.begin() as conn:
        conn.execute(sa.text("DELETE FROM long_history_series"))
    store = RawStore(tmp_path / "raw")
    _ingest(engine, store, V1, T1)
    before = _rows(engine).height
    t_re = datetime(2027, 3, 1, 12, 0, tzinfo=UTC)
    flt = {"series_code": "FF_US_MKTRF"}

    def reclassify() -> int:
        with engine.begin() as conn:
            return reclassify_naturaleza(
                conn, "long_history_series", flt, Naturaleza.ESTIMACION, as_of=t_re, reason="t"
            )

    assert reclassify() == 2
    assert reclassify() == 0  # idempotente
    assert _rows(engine).height == before + 2  # versiones nuevas, ninguna borrada
    reader = SqlPitReader(engine, metadata)

    def nat(as_of: datetime) -> set[str]:
        return set(reader.read("long_history_series", as_of, filters=flt)["naturaleza"])

    assert nat(datetime(2027, 2, 1, tzinfo=UTC)) == {"hecho"}  # antes no se sabía
    assert nat(t_re) == {"estimacion"}
    old = reader.read("long_history_series", datetime(2027, 2, 1, tzinfo=UTC), filters=flt)
    new = reader.read("long_history_series", t_re, filters=flt)
    cols = ["valid_from", "value", "quality_flag"]
    assert_frame_equal(old.select(cols).sort("valid_from"), new.select(cols).sort("valid_from"))

    # El adaptador de French sigue diciendo `hecho`: el cargador lo ve como corrección.
    later = datetime(2027, 4, 1, 12, 0, tzinfo=UTC)
    res = _ingest(engine, store, V1, later)
    assert res.corrections == 2
    assert nat(later) == {"hecho"}
