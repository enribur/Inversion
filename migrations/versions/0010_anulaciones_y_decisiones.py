"""libro: hora de ejecución y anulaciones; registro de decisiones del Risk Engine (revisión 2.1-2.2)

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-03
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

KINDS_OLD = "'aportacion', 'compra', 'venta', 'dividendo', 'comision', 'impuesto', 'split'"


def upgrade() -> None:
    op.add_column("portfolio_event", sa.Column("executed_at", sa.DateTime(timezone=True)))
    op.add_column("portfolio_event", sa.Column("reverses", sa.String(128)))
    op.drop_constraint(
        op.f("ck_portfolio_event_portfolio_event_kind"), "portfolio_event", type_="check"
    )
    op.create_check_constraint("portfolio_event_kind", "portfolio_event",
                               f"kind IN ({KINDS_OLD}, 'anulacion')")  # fmt: skip
    op.create_table(
        "risk_decision",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("account", sa.String(32), nullable=False),
        sa.Column("day", sa.Date, nullable=False),
        sa.Column("month", sa.String(7), nullable=True),
        sa.Column("step", sa.Integer, nullable=False),
        sa.Column("targets", sa.JSON, nullable=False),
        sa.Column("emergency", sa.Boolean, nullable=False),
        sa.Column("abstain", sa.Text, nullable=True),
        sa.Column("vetoes", sa.JSON, nullable=False),
        sa.Column("changed", sa.Boolean, nullable=False),
        sa.Column("reason", sa.Text, nullable=False),
        sa.Column("config_sha", sa.String(64), nullable=False),
        sa.Column(
            "recorded_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.UniqueConstraint("account", "month", name="uq_risk_decision_month"),
    )
    op.create_index("ix_risk_decision_account_day", "risk_decision", ["account", "day"])
    op.execute(
        """
        CREATE FUNCTION risk_decision_append_only() RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION 'risk_decision solo admite altas (%)', TG_OP;
        END;
        $$ LANGUAGE plpgsql
        """
    )
    op.execute(
        "CREATE TRIGGER risk_decision_no_update_delete BEFORE UPDATE OR DELETE ON risk_decision"
        " FOR EACH ROW EXECUTE FUNCTION risk_decision_append_only()"
    )
    op.execute(
        "CREATE TRIGGER risk_decision_no_truncate BEFORE TRUNCATE ON risk_decision"
        " FOR EACH STATEMENT EXECUTE FUNCTION risk_decision_append_only()"
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS risk_decision_no_truncate ON risk_decision")
    op.execute("DROP TRIGGER IF EXISTS risk_decision_no_update_delete ON risk_decision")
    op.execute("DROP FUNCTION IF EXISTS risk_decision_append_only()")
    op.drop_index("ix_risk_decision_account_day", table_name="risk_decision")
    op.drop_table("risk_decision")
    op.drop_constraint(
        op.f("ck_portfolio_event_portfolio_event_kind"), "portfolio_event", type_="check"
    )
    op.create_check_constraint("portfolio_event_kind", "portfolio_event", f"kind IN ({KINDS_OLD})")
    op.drop_column("portfolio_event", "reverses")
    op.drop_column("portfolio_event", "executed_at")
