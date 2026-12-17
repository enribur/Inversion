"""noticias para el panel (petición del titular, 2026-12-17)

news_item: titular, enlace, temas y sentimiento del proveedor. Solo las lee el titular en el panel;
ningún módulo de decisión las usa.

Revision ID: 0019
Revises: 0018
Create Date: 2026-12-17
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0019"
down_revision: str | None = "0018"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    ts = sa.DateTime(timezone=True)
    op.create_table(
        "news_item",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("source", sa.String(16), nullable=False),
        sa.Column("external_id", sa.String(512), nullable=False),
        sa.Column("published_at", ts, nullable=False),
        sa.Column("known_at", ts, nullable=False),
        sa.Column("title", sa.Text, nullable=False),
        sa.Column("url", sa.Text, nullable=False),
        sa.Column("topic", sa.String(48), nullable=False),
        sa.Column("symbols", sa.JSON, nullable=True),
        sa.Column("sentiment", sa.Float, nullable=True),
        sa.UniqueConstraint("source", "external_id", name="news_item_source_external"),
    )
    op.create_index("ix_news_item_published", "news_item", ["published_at"])


def downgrade() -> None:
    op.drop_index("ix_news_item_published", "news_item")
    op.drop_table("news_item")
