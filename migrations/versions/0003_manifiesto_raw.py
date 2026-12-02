"""manifiesto raw: una fila por descarga, dataset y metadatos del fichero

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-02
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # La tabla está vacía en este punto del proyecto (antes del hito 0.3 no se descargaba nada);
    # aun así, los valores por defecto permiten migrar filas existentes.
    op.drop_constraint("uq_raw_file_sha256", "raw_file", type_="unique")
    op.add_column(
        "raw_file",
        sa.Column("dataset", sa.String(length=256), nullable=False, server_default=""),
    )
    op.add_column(
        "raw_file", sa.Column("size_bytes", sa.BigInteger(), nullable=False, server_default="0")
    )
    op.add_column("raw_file", sa.Column("content_type", sa.String(length=128), nullable=True))
    op.add_column("raw_file", sa.Column("http_status", sa.Integer(), nullable=True))
    op.add_column(
        "raw_file",
        sa.Column("compression", sa.String(length=16), nullable=False, server_default="zstd"),
    )
    for col in ("dataset", "size_bytes", "compression"):
        op.alter_column("raw_file", col, server_default=None)
    op.create_index(
        "ix_raw_file_provider_dataset", "raw_file", ["provider", "dataset", "downloaded_at"]
    )
    op.create_index("ix_raw_file_sha256", "raw_file", ["sha256"])


def downgrade() -> None:
    # El esquema anterior solo admitía una fila por hash: las referencias se reasignan a la primera
    # descarga de cada contenido y se borran las demás filas del manifiesto (ficheros intactos).
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    keep = "SELECT sha256, MIN(id) AS keep_id FROM raw_file GROUP BY sha256"
    for table in inspector.get_table_names():
        if table == "raw_file":
            continue
        if any(c["name"] == "raw_file_id" for c in inspector.get_columns(table)):
            op.execute(
                f"UPDATE {table} t SET raw_file_id = k.keep_id "
                f"FROM raw_file r JOIN ({keep}) k ON k.sha256 = r.sha256 "
                f"WHERE t.raw_file_id = r.id AND r.id <> k.keep_id"
            )
    op.execute(
        f"DELETE FROM raw_file r USING ({keep}) k WHERE r.sha256 = k.sha256 AND r.id <> k.keep_id"
    )
    op.drop_index("ix_raw_file_sha256", table_name="raw_file")
    op.drop_index("ix_raw_file_provider_dataset", table_name="raw_file")
    for col in ("compression", "http_status", "content_type", "size_bytes", "dataset"):
        op.drop_column("raw_file", col)
    op.create_unique_constraint("uq_raw_file_sha256", "raw_file", ["sha256"])
