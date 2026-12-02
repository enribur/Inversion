"""listados de EODHD: estado de cotización y búsqueda por símbolo del proveedor

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-02
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # activo | deslistado, según la lista de símbolos del proveedor en la que aparece.
    op.add_column(
        "instrument_attribute_history",
        sa.Column("listing_status", sa.String(length=16), nullable=True),
    )
    op.create_index(
        "ix_instrument_identifier_map_provider_symbol",
        "instrument_identifier_map",
        ["provider", "provider_symbol"],
    )
    op.create_index(
        "ix_instrument_attribute_history_instrument_id",
        "instrument_attribute_history",
        ["instrument_id", "known_at"],
    )
    op.create_index("ix_distribution_pit", "distribution", ["instrument_id", "ex_date", "known_at"])
    op.create_index(
        "ix_corporate_action_pit",
        "corporate_action",
        ["instrument_id", "action_type", "ex_date", "known_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_corporate_action_pit", table_name="corporate_action")
    op.drop_index("ix_distribution_pit", table_name="distribution")
    op.drop_index(
        "ix_instrument_attribute_history_instrument_id", table_name="instrument_attribute_history"
    )
    op.drop_index(
        "ix_instrument_identifier_map_provider_symbol", table_name="instrument_identifier_map"
    )
    op.drop_column("instrument_attribute_history", "listing_status")
