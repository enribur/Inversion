"""libro de movimientos de la cartera, solo altas (hito 2.1)

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-03
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "portfolio_event",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("account", sa.String(32), nullable=False),
        sa.Column("ref", sa.String(128), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("valid_from", sa.Date, nullable=False),
        sa.Column("known_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "recorded_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "instrument_id",
            sa.BigInteger,
            sa.ForeignKey("instrument.instrument_id"),
            nullable=True,
        ),
        sa.Column("qty", sa.Float, nullable=False, server_default="0"),
        sa.Column("cash_eur", sa.Float, nullable=False),
        sa.Column("fee_eur", sa.Float, nullable=False, server_default="0"),
        sa.Column("withheld_eur", sa.Float, nullable=False, server_default="0"),
        sa.Column("domestic", sa.Boolean, nullable=True),
        sa.Column("note", sa.Text, nullable=True),
        sa.UniqueConstraint("account", "ref", name="uq_portfolio_event_ref"),
        sa.CheckConstraint(
            "kind IN ('aportacion', 'compra', 'venta', 'dividendo', 'comision', 'impuesto', "
            "'split')",
            name="portfolio_event_kind",
        ),
    )
    op.create_index(
        "ix_portfolio_event_account_valid", "portfolio_event", ["account", "valid_from"]
    )
    op.execute(
        """
        CREATE FUNCTION portfolio_event_append_only() RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION 'portfolio_event solo admite altas (%)', TG_OP;
        END;
        $$ LANGUAGE plpgsql
        """
    )
    op.execute(
        "CREATE TRIGGER portfolio_event_no_update_delete BEFORE UPDATE OR DELETE ON "
        "portfolio_event FOR EACH ROW EXECUTE FUNCTION portfolio_event_append_only()"
    )
    op.execute(
        "CREATE TRIGGER portfolio_event_no_truncate BEFORE TRUNCATE ON portfolio_event"
        " FOR EACH STATEMENT EXECUTE FUNCTION portfolio_event_append_only()"
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS portfolio_event_no_truncate ON portfolio_event")
    op.execute("DROP TRIGGER IF EXISTS portfolio_event_no_update_delete ON portfolio_event")
    op.execute("DROP FUNCTION IF EXISTS portfolio_event_append_only()")
    op.drop_index("ix_portfolio_event_account_valid", table_name="portfolio_event")
    op.drop_table("portfolio_event")
