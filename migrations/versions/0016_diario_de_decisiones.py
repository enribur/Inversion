"""diario de decisiones (hito 3.1): entradas de cada decisión y decisiones humanas, solo altas

- decision_input: la foto de lo que vio el Risk Engine en cada decisión (configuración por fichero,
  versión del código, último precio de cada clase con su known_at, caída, tabla S, libro leído).
  Con ella la decisión se puede recalcular y comprobar (journal.reconstruct).
- human_decision: decisiones del titular con su motivo (cambios de configuración, puertas,
  descongelaciones, aprobaciones de plan).

Revision ID: 0016
Revises: 0015
Create Date: 2026-12-17
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0016"
down_revision: str | None = "0015"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = ("decision_input", "human_decision")
KINDS = ("config", "puerta", "descongelar", "plan", "operacion", "otro")


def upgrade() -> None:
    ts = sa.DateTime(timezone=True)
    op.create_table(
        "decision_input",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column(
            "risk_decision_id",
            sa.BigInteger,
            sa.ForeignKey("risk_decision.id"),
            nullable=False,
            unique=True,
        ),
        sa.Column("account", sa.String(32), nullable=False),
        sa.Column("day", sa.Date, nullable=False),
        sa.Column("known_by", ts, nullable=False),
        sa.Column("clock", ts, nullable=False),
        sa.Column("code_rev", sa.String(64), nullable=False),
        sa.Column("config", sa.JSON, nullable=False),
        sa.Column("data", sa.JSON, nullable=False),
        sa.Column("drawdown_prev", sa.Float, nullable=False),
        sa.Column("s_month", sa.String(7), nullable=False),
        sa.Column("s_table", sa.JSON, nullable=True),
        sa.Column("ledger", sa.JSON, nullable=False),
        sa.Column("recorded_at", ts, nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_decision_input_account_day", "decision_input", ["account", "day"])
    op.create_table(
        "human_decision",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("at", ts, nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("account", sa.String(32), nullable=True),
        sa.Column("summary", sa.Text, nullable=False),
        sa.Column("reason", sa.Text, nullable=False),
        sa.Column("ref", sa.String(128), nullable=True),
        sa.Column("recorded_by", sa.String(32), nullable=False),
        sa.Column("recorded_at", ts, nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint(f"kind IN {KINDS}", name="human_decision_kind"),
    )
    for t in TABLES:  # la función guard_append_only es de la migración 0012
        op.execute(
            f"CREATE TRIGGER {t}_no_update_delete BEFORE UPDATE OR DELETE ON {t}"
            " FOR EACH ROW EXECUTE FUNCTION guard_append_only()"
        )
        op.execute(
            f"CREATE TRIGGER {t}_no_truncate BEFORE TRUNCATE ON {t}"
            " FOR EACH STATEMENT EXECUTE FUNCTION guard_append_only()"
        )


def downgrade() -> None:
    for t in TABLES:
        op.execute(f"DROP TRIGGER IF EXISTS {t}_no_truncate ON {t}")
        op.execute(f"DROP TRIGGER IF EXISTS {t}_no_update_delete ON {t}")
    op.drop_table("human_decision")
    op.drop_index("ix_decision_input_account_day", table_name="decision_input")
    op.drop_table("decision_input")
