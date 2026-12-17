"""Diario de decisiones en PostgreSQL (hito 3.1): sus tablas solo admiten altas."""

from __future__ import annotations

import os
from collections.abc import Iterator
from datetime import UTC, date, datetime

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config

from inversion.core.config import REPO_ROOT
from inversion.db.schema import decision_input, human_decision, risk_decision
from inversion.journal.record import record_human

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
    yield eng
    command.downgrade(cfg, "base")
    eng.dispose()


def test_journal_tables_reject_update_delete_and_truncate(engine: sa.Engine) -> None:
    now = datetime(2026, 12, 17, 7, tzinfo=UTC)
    with engine.begin() as conn:
        rid = conn.execute(risk_decision.insert().values(
            account="ibkr_paper", day=date(2026, 12, 16), step=0, targets={}, emergency=False,
            vetoes=[], changed=False, reason="r", config_sha="x").returning(risk_decision.c.id)
        ).scalar_one()  # fmt: skip
        conn.execute(decision_input.insert().values(
            risk_decision_id=rid, account="ibkr_paper", day=date(2026, 12, 16), known_by=now,
            clock=now, code_rev="abc", config={}, data={"precios": {}, "max_age_sessions": 0},
            drawdown_prev=0.0, s_month="2026-12", s_table=None, ledger={}))  # fmt: skip
        record_human(conn, at=now, kind="puerta", summary="cierre", reason="decisión del titular")
    for table, sql in [("decision_input", "UPDATE decision_input SET drawdown_prev = 0.5"),
                       ("decision_input", "DELETE FROM decision_input"),
                       ("human_decision", "UPDATE human_decision SET reason = 'otro'"),
                       ("human_decision", "TRUNCATE human_decision")]:  # fmt: skip
        with pytest.raises(sa.exc.DBAPIError, match="solo admite altas"), engine.begin() as conn:
            conn.execute(sa.text(sql))
        with engine.connect() as conn:
            assert conn.execute(sa.text(f"SELECT count(*) FROM {table}")).scalar() == 1


def test_human_decision_kind_is_checked_in_the_database(engine: sa.Engine) -> None:
    with pytest.raises(sa.exc.IntegrityError), engine.begin() as conn:
        conn.execute(human_decision.insert().values(
            at=datetime(2026, 12, 17, tzinfo=UTC), kind="capricho", summary="s", reason="r",
            recorded_by="claude"))  # fmt: skip


def test_panel_engine_cannot_write(engine: sa.Engine) -> None:
    """Hito 3.3: la conexión del panel abre transacciones de solo lectura."""
    from inversion.panel.data import read_only_engine

    assert URL
    ro = read_only_engine(URL)
    with ro.connect() as conn:
        assert conn.execute(sa.text("SELECT count(*) FROM human_decision")).scalar() is not None
    with pytest.raises(sa.exc.DBAPIError, match="read-only"), ro.begin() as conn:
        record_human(conn, at=datetime(2026, 12, 17, tzinfo=UTC), kind="otro", summary="s",
                     reason="r")  # fmt: skip
    ro.dispose()
