"""order_plan.month admite el plan extra del 2.7c («2027-12+replan»): String(7) → String(16)

Revisión del 2026-12-04 (crítico): en PostgreSQL el primer plan extra abortaba `run_day`.

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-04
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0013"
down_revision: str | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column("order_plan", "month", type_=sa.String(16), existing_type=sa.String(7),
                    existing_nullable=False)  # fmt: skip


def downgrade() -> None:
    """Sin efecto: estrechar la columna fallaría con planes extra guardados (la tabla solo admite
    altas, no se pueden recortar), y String(16) es compatible con el esquema anterior."""
