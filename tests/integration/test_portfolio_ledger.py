"""El libro de movimientos de la cartera solo admite altas (migración 0008) y no duplica."""

from __future__ import annotations

import os
from collections.abc import Iterator
from datetime import UTC, date, datetime

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config

from inversion.backtest.config import load_tax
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
        assert append(conn, [EV], load_tax()) == 1
    yield eng
    command.downgrade(cfg, "base")
    eng.dispose()


def test_reload_is_idempotent_and_roundtrips(engine: sa.Engine) -> None:
    with engine.begin() as conn:
        assert append(conn, [EV], load_tax()) == 0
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


@pytest.mark.parametrize(
    "stmt", ["UPDATE risk_decision SET step = 3", "DELETE FROM risk_decision",
             "TRUNCATE risk_decision CASCADE"],  # sin CASCADE, ya lo impide la FK del diario
)  # fmt: skip
def test_risk_decisions_are_append_only_and_one_per_month(engine: sa.Engine, stmt: str) -> None:
    from inversion.risk.risk_engine import Decision, RiskEngine, save
    from inversion.risk.system import load_system

    system = load_system()
    d = Decision(date(2027, 1, 4), 2, system.weights(2), True, changed=True, reason="prueba",
                 config_sha=system.config_sha, month="2027-01")  # fmt: skip
    with engine.begin() as conn:
        conn.execute(sa.text("SELECT 1"))
        if not conn.execute(sa.text("SELECT count(*) FROM risk_decision")).scalar():
            save(conn, "paper", d)
    with engine.begin() as conn:
        eng = RiskEngine.restore(system, conn, "paper")
    assert eng.step == 2 and eng.decided_month == "2027-01"
    with pytest.raises(sa.exc.IntegrityError), engine.begin() as conn:
        save(conn, "paper", d)
    with pytest.raises(sa.exc.DBAPIError, match="solo admite altas"), engine.begin() as conn:
        conn.execute(sa.text(stmt))


def test_order_plans_are_append_only_with_one_success_per_month(engine: sa.Engine) -> None:
    from inversion.portfolio.orders import OrderPlan, plan_state, save_plan

    ok = OrderPlan(date(2027, 2, 1), (), None, (), (), 100.0, 100.0, 0.0, "sha")
    failed = OrderPlan(date(2027, 3, 1), (), "sin precio", (), (), 100.0, 100.0, 0.0, "sha")
    targets = {"rv": 1.0}
    with engine.begin() as conn:
        if plan_state(conn, "plan").month is None:
            save_plan(conn, "plan", "2027-02", ok, targets)
            save_plan(conn, "plan", "2027-03", failed, targets)
            save_plan(
                conn, "plan", "2027-03", failed, targets
            )  # los intentos abstenidos se repiten
    with engine.connect() as conn:
        assert plan_state(conn, "plan").month == "2027-02"
    with pytest.raises(sa.exc.IntegrityError), engine.begin() as conn:
        save_plan(conn, "plan", "2027-02", ok, targets)
    with pytest.raises(sa.exc.DBAPIError, match="solo admite altas"), engine.begin() as conn:
        conn.execute(sa.text("DELETE FROM order_plan"))


@pytest.mark.parametrize("table", ["order_submission", "guard_event", "alert"])
def test_guardrail_tables_are_append_only(engine: sa.Engine, table: str) -> None:
    from datetime import UTC, datetime

    from inversion.db.schema import alert, guard_event, order_submission

    at = datetime(2027, 1, 4, tzinfo=UTC)
    rows = {
        "order_submission": (order_submission, {"account": "g", "order_ref": "r",
                                                "day": date(2027, 1, 4), "status": "enviada"}),
        "guard_event": (guard_event, {"account": "g", "kind": "vida", "reason": "x",
                                      "by": "sistema", "at": at}),
        "alert": (alert, {"account": "g", "level": "info", "kind": "x", "message": "x", "at": at}),
    }  # fmt: skip
    t, row = rows[table]
    with engine.begin() as conn:
        conn.execute(t.insert().values(**row))
    for stmt in (f"UPDATE {table} SET account = 'h'", f"DELETE FROM {table}", f"TRUNCATE {table}"):
        with pytest.raises(sa.exc.DBAPIError, match="solo admite altas"), engine.begin() as conn:
            conn.execute(sa.text(stmt))


def test_an_extra_plan_month_fits_in_postgres(engine: sa.Engine) -> None:
    """Revisión del 2026-12-04 (crítico): el plan extra del 2.7c se guarda como «<mes>+replan»;
    con String(7) PostgreSQL abortaba el día. Uno por mes además del mensual."""
    from inversion.portfolio.orders import OrderPlan, plan_state, save_plan
    from inversion.runtime.daily import REPLAN

    ok = OrderPlan(date(2027, 5, 3), (), None, (), (), 100.0, 100.0, 0.0, "sha")
    with engine.begin() as conn:
        save_plan(conn, "extra", "2027-05", ok, {"rv": 1.0})
        save_plan(conn, "extra", "2027-05" + REPLAN, ok, {"rv": 1.0})
    with engine.connect() as conn:
        assert plan_state(conn, "extra").month == "2027-05" + REPLAN
    with pytest.raises(sa.exc.IntegrityError), engine.begin() as conn:
        save_plan(conn, "extra", "2027-05" + REPLAN, ok, {"rv": 1.0})
