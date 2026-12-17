"""Banco del agente en PostgreSQL (hito 3.4): registro solo de altas y tope de gasto que para el
banco."""

from __future__ import annotations

import json
import os
from collections.abc import Iterator
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config

from inversion.agent.budget import Budget, BudgetExceeded, spent_eur
from inversion.agent.cases import load_battery
from inversion.agent.providers import ClaudeAgent
from inversion.agent.runner import run_battery
from inversion.core.config import REPO_ROOT
from inversion.db.schema import agent_call, agent_result, agent_run
from inversion.risk.system import load_system

URL = os.environ.get("INVERSION_TEST_DATABASE_URL")
pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not URL, reason="INVERSION_TEST_DATABASE_URL no definida"),
]
NOW = datetime(2026, 12, 17, 9, tzinfo=UTC)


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


class _Messages:
    def __init__(self) -> None:
        self.calls = 0

    def create(self, **kwargs: Any) -> Any:
        self.calls += 1
        body = json.dumps({"accion": "continuar", "causa_probable": "ninguna", "diagnostico": "d",
                           "cambios_propuestos": [], "confianza": 0.5})  # fmt: skip
        if kwargs["output_config"]["format"]["schema"]["properties"].get("avisar_titular"):
            body = json.dumps({"accion": "aprobar", "ordenes": [], "avisar_titular": False,
                               "motivo": "m", "evidencia": [], "datos_sospechosos": [],
                               "confianza": 0.5})  # fmt: skip
        return SimpleNamespace(
            content=[SimpleNamespace(type="text", text=body)], model="claude-opus-5-5",
            stop_reason="end_turn", usage=SimpleNamespace(input_tokens=2000, output_tokens=800),
        )  # fmt: skip


def test_budget_stops_the_bench_before_the_cap(engine: sa.Engine) -> None:
    battery = load_battery()
    msgs = _Messages()
    agent = ClaudeAgent(client=SimpleNamespace(messages=msgs))
    # Una llamada cuesta 0,0252 € como mucho (2000 de entrada, 800 de salida); el máximo previo
    # con max_tokens = 6000 es ~0,128 €: con 0,30 € de tope caben pocas antes de parar.
    out = run_battery(
        engine, agent, battery, battery.cases, load_system(), mode="desarrollo",
        variants=1, reps=1, budget=Budget(engine, 0.30), clock=lambda: NOW,
    )  # fmt: skip
    assert out.status == "sin_presupuesto"
    assert out.summary["supera_A0"] is False
    with engine.connect() as conn:
        spent = spent_eur(conn, NOW)
        n = conn.execute(sa.select(sa.func.count()).select_from(agent_call)).scalar_one()
        q = sa.select(agent_run).where(agent_run.c.id == out.run_id)
        run = conn.execute(q).mappings().one()
    assert spent <= 0.30 and n == msgs.calls > 0
    assert run["status"] == "sin_presupuesto" and run["finished_at"] is not None
    with pytest.raises(BudgetExceeded):
        Budget(engine, 0.30).check("claude-opus-5-5", 1000, 6000, NOW)
    # El mes siguiente empieza de cero.
    Budget(engine, 0.30).check("claude-opus-5-5", 1000, 6000, datetime(2027, 1, 1, 9, tzinfo=UTC))


def test_calls_and_results_are_append_only(engine: sa.Engine) -> None:
    with engine.connect() as conn:
        assert conn.execute(sa.select(sa.func.count()).select_from(agent_result)).scalar_one() > 0
    for table in (agent_call, agent_result):
        for stmt in (
            sa.update(table).values(case_id="otro"),
            sa.delete(table),
            sa.text(f"TRUNCATE {table.name} CASCADE"),
        ):
            with pytest.raises(sa.exc.DBAPIError, match="solo admite altas"), engine.begin() as c:
                c.execute(stmt)


def test_only_one_bench_run_at_a_time(engine: sa.Engine) -> None:
    """Revisión 3.5: dos ejecuciones a la vez podrían pasarse juntas del tope."""
    from inversion.agent.runner import LOCK_KEY, _exclusive

    with engine.connect() as other:
        assert other.execute(sa.text("SELECT pg_try_advisory_lock(:k)"), {"k": LOCK_KEY}).scalar()
        try:
            with pytest.raises(RuntimeError, match="otra ejecución"), _exclusive(engine):
                pass
        finally:
            other.execute(sa.text("SELECT pg_advisory_unlock(:k)"), {"k": LOCK_KEY})
    with _exclusive(engine):
        pass
