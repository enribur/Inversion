"""libro de la cartera con importes exactos (Numeric) en lugar de Float (revisión del hito 2.1)

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-03
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

COLS = {"qty": (24, 8), "cash_eur": (18, 2), "fee_eur": (18, 2), "withheld_eur": (18, 2)}


def upgrade() -> None:
    for col, (p, s) in COLS.items():
        op.alter_column("portfolio_event", col, type_=sa.Numeric(p, s), existing_nullable=False,
                        postgresql_using=f"round({col}::numeric, {s})")  # fmt: skip


def downgrade() -> None:
    for col in COLS:
        op.alter_column("portfolio_event", col, type_=sa.Float, existing_nullable=False)
