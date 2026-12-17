"""incidencias de calidad que caducan (hito 3.0): resolved_at

Una incidencia que el control ya no devuelve (el proveedor corrigió el dato, llegó el split que
explicaba el salto) se marca resuelta en lugar de borrarse: se conserva cuándo se vio y cuándo
dejó de verse, y los lectores (backtester, empalmes, referencia) solo usan las abiertas.

Revision ID: 0015
Revises: 0014
Create Date: 2026-12-17
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0015"
down_revision: str | None = "0014"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "quality_issue", sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True)
    )


def downgrade() -> None:
    op.drop_column("quality_issue", "resolved_at")
