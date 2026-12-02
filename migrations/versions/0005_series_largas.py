"""series largas: unidad y moneda de cada observación

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-02
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # La tabla está vacía hasta el hito 0.4: la columna obligatoria no necesita valor por defecto.
    op.add_column("long_history_series", sa.Column("unit", sa.String(length=32), nullable=False))
    op.add_column("long_history_series", sa.Column("currency", sa.String(length=3), nullable=True))


def downgrade() -> None:
    op.drop_column("long_history_series", "currency")
    op.drop_column("long_history_series", "unit")
