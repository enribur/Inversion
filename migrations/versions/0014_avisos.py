"""avisos enviados del 2.6 (email): solo altas, una fila por aviso enviado

Revision ID: 0014
Revises: 0013
Create Date: 2026-12-04
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0014"
down_revision: str | None = "0013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "notification",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("key", sa.String(64), nullable=False),
        sa.Column("channel", sa.String(16), nullable=False),
        sa.Column("detail", sa.Text),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("key", name=op.f("uq_notification_key")),
    )
    op.execute(
        "CREATE TRIGGER notification_no_update_delete BEFORE UPDATE OR DELETE ON notification"
        " FOR EACH ROW EXECUTE FUNCTION guard_append_only()"
    )
    op.execute(
        "CREATE TRIGGER notification_no_truncate BEFORE TRUNCATE ON notification"
        " FOR EACH STATEMENT EXECUTE FUNCTION guard_append_only()"
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS notification_no_truncate ON notification")
    op.execute("DROP TRIGGER IF EXISTS notification_no_update_delete ON notification")
    op.drop_table("notification")
