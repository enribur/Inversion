"""guardarraíles del 2.4: envíos de órdenes, sucesos de guardia y alertas (solo altas)

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-03
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0012"
down_revision: str | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = ("order_submission", "guard_event", "alert")


def _ts() -> sa.DateTime:
    return sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "order_submission",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("account", sa.String(32), nullable=False),
        sa.Column("order_ref", sa.String(64), nullable=False),
        sa.Column("day", sa.Date, nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("detail", sa.Text),
        sa.Column("broker_id", sa.String(64)),
        sa.Column("order", sa.JSON),
        sa.Column("recorded_at", _ts(), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint(
            "status IN ('enviando', 'enviada', 'rechazada', 'no_enviada', 'vetada')",
            name=op.f("ck_order_submission_order_submission_status"),
        ),
    )
    op.create_index("ix_order_submission_ref", "order_submission", ["account", "order_ref"])
    op.create_table(
        "guard_event",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("account", sa.String(32), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("reason", sa.Text, nullable=False),
        sa.Column("by", sa.String(32), nullable=False),
        sa.Column("at", _ts(), nullable=False),
        sa.CheckConstraint(
            "kind IN ('congelar', 'congelar_riesgo', 'descongelar', 'vida')",
            name=op.f("ck_guard_event_guard_event_kind"),
        ),
    )
    op.create_index("ix_guard_event_account_at", "guard_event", ["account", "at"])
    op.create_table(
        "alert",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("account", sa.String(32), nullable=False),
        sa.Column("level", sa.String(12), nullable=False),
        sa.Column("kind", sa.String(48), nullable=False),
        sa.Column("message", sa.Text, nullable=False),
        sa.Column("at", _ts(), nullable=False),
        sa.CheckConstraint(
            "level IN ('info', 'aviso', 'urgente')", name=op.f("ck_alert_alert_level")
        ),
    )
    op.execute(
        """
        CREATE FUNCTION guard_append_only() RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION '% solo admite altas (%)', TG_TABLE_NAME, TG_OP;
        END;
        $$ LANGUAGE plpgsql
        """
    )
    for t in TABLES:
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
    op.execute("DROP FUNCTION IF EXISTS guard_append_only()")
    op.drop_table("alert")
    op.drop_index("ix_guard_event_account_at", table_name="guard_event")
    op.drop_table("guard_event")
    op.drop_index("ix_order_submission_ref", table_name="order_submission")
    op.drop_table("order_submission")
