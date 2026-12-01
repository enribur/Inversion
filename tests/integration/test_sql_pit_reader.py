"""El lector SQL (PostgreSQL) debe devolver exactamente lo mismo que el lector en memoria."""

from __future__ import annotations

import os
from collections.abc import Iterator
from datetime import UTC, datetime

import polars as pl
import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from hypothesis import given, settings
from hypothesis import strategies as st
from polars.testing import assert_frame_equal

from inversion.core.config import REPO_ROOT
from inversion.db.schema import metadata
from inversion.features import registry
from inversion.pit.api import FramePitReader, SqlPitReader, make_view
from inversion.testing.synthetic import entities_for, make_tables

URL = os.environ.get("INVERSION_TEST_DATABASE_URL")
pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not URL, reason="INVERSION_TEST_DATABASE_URL no definida"),
]
TABLES = make_tables()
COMPARE = {"price_daily": None, "macro_observation": None, "corporate_action": ["detail"]}


@pytest.fixture(scope="module")
def engine() -> Iterator[sa.Engine]:
    assert URL
    eng = sa.create_engine(URL)
    cfg = Config(str(REPO_ROOT / "alembic.ini"))
    cfg.attributes["url"] = URL
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")
    with eng.begin() as conn:
        conn.execute(
            metadata.tables["instrument"].insert(),
            [
                {
                    "instrument_id": i,
                    "instrument_type": "etf",
                    "asset_class": "renta_variable",
                    "first_known_at": datetime(2019, 1, 1, tzinfo=UTC),
                }
                for i in (1, 2)
            ],
        )
        for name, df in TABLES.items():
            records = df.drop([c for c in df.columns if df[c].dtype == pl.Object]).to_dicts()
            conn.execute(metadata.tables[name].insert(), records)
    yield eng
    command.downgrade(cfg, "base")
    eng.dispose()


def _normalize(df: pl.DataFrame, drop: list[str] | None) -> pl.DataFrame:
    df = df.drop([c for c in (drop or []) if c in df.columns])
    return df.with_columns(pl.col("known_at").dt.convert_time_zone("UTC"))


AS_OF = st.datetimes(min_value=datetime(2020, 3, 1), max_value=datetime(2022, 8, 1)).map(  # noqa: DTZ001
    lambda d: d.replace(tzinfo=UTC)
)


@settings(max_examples=15, deadline=None)
@given(as_of=AS_OF)
def test_sql_reader_matches_frame_reader(engine: sa.Engine, as_of: datetime) -> None:
    sql, frame = SqlPitReader(engine, metadata), FramePitReader(TABLES)
    for table, drop in COMPARE.items():
        a, b = sql.read(table, as_of), frame.read(table, as_of)
        if a.is_empty() or b.is_empty():
            assert a.is_empty() and b.is_empty()
            continue
        assert_frame_equal(_normalize(a, drop), _normalize(b, drop), check_dtypes=False)


def test_features_identical_with_sql_reader(engine: sa.Engine) -> None:
    sql, frame = SqlPitReader(engine, metadata), FramePitReader(TABLES)
    as_of = datetime(2021, 10, 1, tzinfo=UTC)
    for defn in registry().values():
        for entity in entities_for(defn.entity_kind):
            via_sql = defn.fn(make_view(sql, as_of, defn.inputs), entity)
            via_frame = defn.fn(make_view(frame, as_of, defn.inputs), entity)
            assert via_sql == pytest.approx(via_frame), defn.name
