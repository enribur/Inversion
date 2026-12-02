"""incidencias de calidad (hito 0.5)

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-02
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "quality_issue",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("check_name", sa.String(64), nullable=False),
        sa.Column("table_name", sa.String(64), nullable=False),
        sa.Column("entity", sa.String(128), nullable=False),
        sa.Column("valid_from", sa.Date, nullable=False),
        sa.Column("severity", sa.String(16), nullable=False),
        sa.Column("detail", sa.JSON, nullable=True),
        sa.Column(
            "detected_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.CheckConstraint("severity IN ('aviso', 'bloqueo')", name="ck_quality_issue_severity"),
        sa.UniqueConstraint(
            "check_name", "table_name", "entity", "valid_from", name="uq_quality_issue"
        ),
    )
    op.create_index("ix_quality_issue_entity", "quality_issue", ["table_name", "entity"])


def downgrade() -> None:
    op.drop_index("ix_quality_issue_entity", table_name="quality_issue")
    op.drop_table("quality_issue")
