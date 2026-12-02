"""registro de ensayos solo con altas (hito 0.9)

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-02
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "trial_ledger",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column(
            "recorded_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column("familia", sa.String(64), nullable=False),
        sa.Column("configuracion", sa.String(256), nullable=False),
        sa.Column("variante", sa.String(128), nullable=True),
        sa.Column("borrador", sa.Boolean, nullable=False),
        sa.Column("git_sha", sa.String(64), nullable=False),
        sa.Column("git_diff_sha256", sa.String(64), nullable=False),
        sa.Column("mlflow_run_id", sa.String(64), nullable=True),
        sa.Column("datos", sa.String(128), nullable=False),
    )
    op.create_index("ix_trial_ledger_familia", "trial_ledger", ["familia"])
    op.execute(
        """
        CREATE FUNCTION trial_ledger_append_only() RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION 'trial_ledger solo admite altas (%)', TG_OP;
        END;
        $$ LANGUAGE plpgsql
        """
    )
    op.execute(
        "CREATE TRIGGER trial_ledger_no_update_delete BEFORE UPDATE OR DELETE ON trial_ledger"
        " FOR EACH ROW EXECUTE FUNCTION trial_ledger_append_only()"
    )
    op.execute(
        "CREATE TRIGGER trial_ledger_no_truncate BEFORE TRUNCATE ON trial_ledger"
        " FOR EACH STATEMENT EXECUTE FUNCTION trial_ledger_append_only()"
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trial_ledger_no_truncate ON trial_ledger")
    op.execute("DROP TRIGGER IF EXISTS trial_ledger_no_update_delete ON trial_ledger")
    op.execute("DROP FUNCTION IF EXISTS trial_ledger_append_only()")
    op.drop_index("ix_trial_ledger_familia", table_name="trial_ledger")
    op.drop_table("trial_ledger")
