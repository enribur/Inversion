"""planes de órdenes: solo altas, uno con éxito por mes y cuenta (revisión del 2.3)

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-03
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0011"
down_revision: str | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "order_plan",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("account", sa.String(32), nullable=False),
        sa.Column("day", sa.Date, nullable=False),
        sa.Column("month", sa.String(7), nullable=False),
        sa.Column("abstain", sa.Text),
        sa.Column("targets", sa.JSON, nullable=False),
        sa.Column("orders", sa.JSON, nullable=False),
        sa.Column("vetoes", sa.JSON, nullable=False),
        sa.Column("notes", sa.JSON, nullable=False),
        sa.Column("cash", sa.Numeric(18, 2), nullable=False),
        sa.Column("nav", sa.Numeric(18, 2), nullable=False),
        sa.Column("reserve", sa.Numeric(18, 2), nullable=False),
        sa.Column("config_sha", sa.String(64), nullable=False),
        sa.Column(
            "recorded_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )
    op.create_index(
        "uq_order_plan_month_ok",
        "order_plan",
        ["account", "month"],
        unique=True,
        postgresql_where=sa.text("abstain IS NULL"),
    )
    op.execute(
        """
        CREATE FUNCTION order_plan_append_only() RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION 'order_plan solo admite altas (%)', TG_OP;
        END;
        $$ LANGUAGE plpgsql
        """
    )
    op.execute(
        "CREATE TRIGGER order_plan_no_update_delete BEFORE UPDATE OR DELETE ON order_plan"
        " FOR EACH ROW EXECUTE FUNCTION order_plan_append_only()"
    )
    op.execute(
        "CREATE TRIGGER order_plan_no_truncate BEFORE TRUNCATE ON order_plan"
        " FOR EACH STATEMENT EXECUTE FUNCTION order_plan_append_only()"
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS order_plan_no_truncate ON order_plan")
    op.execute("DROP TRIGGER IF EXISTS order_plan_no_update_delete ON order_plan")
    op.execute("DROP FUNCTION IF EXISTS order_plan_append_only()")
    op.drop_index("uq_order_plan_month_ok", table_name="order_plan")
    op.drop_table("order_plan")
