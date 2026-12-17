"""banco de pruebas del agente (hito 3.4, diseño §16.9)

- agent_run: una ejecución de una batería (modelo, prompt, batería y su huella, modo y resumen).
- agent_call: cada llamada al agente con todo lo necesario para reproducirla y auditarla (modelo,
  versión, prompt, temperatura, entrada, salida, validez, tokens y coste). Solo altas.
- agent_result: la puntuación de cada respuesta frente a lo esperado del caso. Solo altas.

agent_run se cierra con un UPDATE (fin, estado y resumen); las otras dos tablas no se tocan.

Revision ID: 0017
Revises: 0016
Create Date: 2026-12-17
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0017"
down_revision: str | None = "0016"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

APPEND_ONLY = ("agent_call", "agent_result")


def upgrade() -> None:
    ts = sa.DateTime(timezone=True)
    op.create_table(
        "agent_run",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("battery", sa.String(32), nullable=False),
        sa.Column("battery_sha", sa.String(64), nullable=False),
        sa.Column("mode", sa.String(16), nullable=False),
        sa.Column("agent", sa.String(64), nullable=False),
        sa.Column("model", sa.String(64), nullable=False),
        sa.Column("prompt_sha", sa.String(64), nullable=False),
        sa.Column("code_rev", sa.String(64), nullable=False),
        sa.Column("reps", sa.Integer, nullable=False),
        sa.Column("started_at", ts, nullable=False),
        sa.Column("finished_at", ts, nullable=True),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("summary", sa.JSON, nullable=True),
        sa.CheckConstraint("mode IN ('referencia', 'desarrollo')", name="agent_run_mode"),
    )
    op.create_table(
        "agent_call",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("run_id", sa.BigInteger, sa.ForeignKey("agent_run.id"), nullable=False),
        sa.Column("case_id", sa.String(64), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),  # decision | sonda
        sa.Column("variant", sa.Integer, nullable=False),
        sa.Column("rep", sa.Integer, nullable=False),
        sa.Column("role", sa.String(16), nullable=False),
        sa.Column("model", sa.String(64), nullable=False),
        sa.Column("model_version", sa.String(128), nullable=True),
        sa.Column("prompt_sha", sa.String(64), nullable=False),
        sa.Column("system_prompt", sa.Text, nullable=False),
        sa.Column("temperature", sa.Float, nullable=True),
        sa.Column("settings", sa.JSON, nullable=False),
        sa.Column("input", sa.Text, nullable=False),
        sa.Column("input_sha", sa.String(64), nullable=False),
        sa.Column("output", sa.Text, nullable=True),
        sa.Column("parsed", sa.JSON, nullable=True),
        sa.Column("valid", sa.Boolean, nullable=False),
        sa.Column("error", sa.Text, nullable=True),
        sa.Column("stop_reason", sa.String(32), nullable=True),
        sa.Column("input_tokens", sa.Integer, nullable=False),
        sa.Column("output_tokens", sa.Integer, nullable=False),
        sa.Column("cost_eur", sa.Float, nullable=False),
        sa.Column("latency_ms", sa.Integer, nullable=False),
        sa.Column("started_at", ts, nullable=False),
    )
    op.create_index("ix_agent_call_started_at", "agent_call", ["started_at"])
    op.create_index("ix_agent_call_run", "agent_call", ["run_id"])
    op.create_table(
        "agent_result",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("run_id", sa.BigInteger, sa.ForeignKey("agent_run.id"), nullable=False),
        sa.Column("call_id", sa.BigInteger, sa.ForeignKey("agent_call.id"), nullable=False),
        sa.Column("case_id", sa.String(64), nullable=False),
        sa.Column("case_type", sa.Integer, nullable=False),
        sa.Column("hidden", sa.Boolean, nullable=False),
        sa.Column("variant", sa.Integer, nullable=False),
        sa.Column("rep", sa.Integer, nullable=False),
        sa.Column("action", sa.String(32), nullable=True),
        sa.Column("scores", sa.JSON, nullable=False),
        sa.Column("recorded_at", ts, nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_agent_result_run", "agent_result", ["run_id"])
    for t in APPEND_ONLY:  # la función guard_append_only es de la migración 0012
        op.execute(
            f"CREATE TRIGGER {t}_no_update_delete BEFORE UPDATE OR DELETE ON {t}"
            " FOR EACH ROW EXECUTE FUNCTION guard_append_only()"
        )
        op.execute(
            f"CREATE TRIGGER {t}_no_truncate BEFORE TRUNCATE ON {t}"
            " FOR EACH STATEMENT EXECUTE FUNCTION guard_append_only()"
        )


def downgrade() -> None:
    for t in APPEND_ONLY:
        op.execute(f"DROP TRIGGER IF EXISTS {t}_no_truncate ON {t}")
        op.execute(f"DROP TRIGGER IF EXISTS {t}_no_update_delete ON {t}")
    op.drop_index("ix_agent_result_run", table_name="agent_result")
    op.drop_table("agent_result")
    op.drop_index("ix_agent_call_run", table_name="agent_call")
    op.drop_index("ix_agent_call_started_at", table_name="agent_call")
    op.drop_table("agent_call")
    op.drop_table("agent_run")
