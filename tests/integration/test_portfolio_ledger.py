"""El libro de movimientos de la cartera solo admite altas (migración 0008) y no duplica."""

from __future__ import annotations

import os
from collections.abc import Iterator
from datetime import UTC, date, datetime

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config

from inversion.core.config import REPO_ROOT
from inversion.portfolio.ledger import Event, Kind, append, load

URL = os.environ.get("INVERSION_TEST_DATABASE_URL")
pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not URL, reason="INVERSION_TEST_DATABASE_URL no definida"),
]
KNOWN = datetime(2027, 1, 4, 18, 0, tzinfo=UTC)
EV = Event("paper", "exec-1", Kind.APORTACION, date(2027, 1, 4), KNOWN, 250.0)


@pytest.fixture(scope="module")
def engine() -> Iterator[sa.Engine]:
    assert URL
    eng = sa.create_engine(URL)
    cfg = Config(str(REPO_ROOT / "alembic.ini"))
    cfg.attributes["url"] = URL
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")
    with eng.begin() as conn:
        assert append(conn, [EV]) == 1
    yield eng
    command.downgrade(cfg, "base")
    eng.dispose()


def test_reload_is_idempotent_and_roundtrips(engine: sa.Engine) -> None:
    with engine.begin() as conn:
        assert append(conn, [EV]) == 0
        assert load(conn, "paper", KNOWN) == [EV]


@pytest.mark.parametrize(
    "stmt",
    [
        "UPDATE portfolio_event SET cash_eur = 1",
        "DELETE FROM portfolio_event",
        "TRUNCATE portfolio_event",
    ],
)
def test_ledger_rejects_changes(engine: sa.Engine, stmt: str) -> None:
    with pytest.raises(sa.exc.DBAPIError, match="solo admite altas"), engine.begin() as conn:
        conn.execute(sa.text(stmt))
