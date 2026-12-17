"""estado «anulada» en order_submission (simulacro de repaso, condición 1 de la primera orden)

Una orden que el sistema anula en IBKR no es un rechazo del bróker: contarla como «rechazada»
alimentaría el kill switch de rechazos.

Revision ID: 0018
Revises: 0017
Create Date: 2026-12-17
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0018"
down_revision: str | None = "0017"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NAME = "ck_order_submission_order_submission_status"
OLD = "status IN ('enviando', 'enviada', 'rechazada', 'no_enviada', 'vetada')"
NEW = "status IN ('enviando', 'enviada', 'rechazada', 'no_enviada', 'vetada', 'anulada')"


def upgrade() -> None:
    op.drop_constraint(op.f(NAME), "order_submission", type_="check")
    op.create_check_constraint("order_submission_status", "order_submission", NEW)


def downgrade() -> None:
    # Solo altas: no se borra nada. Con órdenes anuladas apuntadas, la restricción vieja falla.
    op.drop_constraint(op.f(NAME), "order_submission", type_="check")
    op.create_check_constraint("order_submission_status", "order_submission", OLD)
