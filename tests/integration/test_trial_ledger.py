"""El registro de ensayos solo admite altas (migración 0007): el contador no puede bajar."""

from __future__ import annotations

import os
from collections.abc import Iterator

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config

from inversion.core.config import REPO_ROOT
from inversion.db.schema import trial_ledger
from inversion.validation.tracking import count_trials

URL = os.environ.get("INVERSION_TEST_DATABASE_URL")
pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not URL, reason="INVERSION_TEST_DATABASE_URL no definida"),
]


@pytest.fixture(scope="module")
def engine() -> Iterator[sa.Engine]:
    assert URL
    eng = sa.create_engine(URL)
    cfg = Config(str(REPO_ROOT / "alembic.ini"))
    cfg.attributes["url"] = URL
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")
    with eng.begin() as conn:
        for conf in ("a", "a", "b"):
            conn.execute(
                trial_ledger.insert().values(
                    familia="f", configuracion=conf, borrador=False, git_sha="x",
                    git_diff_sha256="y", datos="z",
                )
            )  # fmt: skip
    yield eng
    command.downgrade(cfg, "base")
    eng.dispose()


def test_counts_distinct_configurations(engine: sa.Engine) -> None:
    assert count_trials(engine, "f") == 2


@pytest.mark.parametrize(
    "stmt",
    [
        "UPDATE trial_ledger SET borrador = true",
        "DELETE FROM trial_ledger WHERE configuracion = 'b'",
        "TRUNCATE trial_ledger",
    ],
)
def test_ledger_rejects_changes(engine: sa.Engine, stmt: str) -> None:
    with pytest.raises(sa.exc.DBAPIError, match="solo admite altas"), engine.begin() as conn:
        conn.execute(sa.text(stmt))
    assert count_trials(engine, "f") == 2
