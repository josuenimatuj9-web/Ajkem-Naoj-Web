"""comisiones iniciales

Las 4 comisiones del reglamento son un catálogo fijo (no son datos
personales), así que viven en una migración y existen en toda base nueva.

Revision ID: b7a1c3e9d201
Revises: ed4b0c21d80c
Create Date: 2026-12-04 12:30:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'b7a1c3e9d201'
down_revision: Union[str, Sequence[str], None] = 'ed4b0c21d80c'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

COMISIONES = ["Finanzas", "Infraestructura", "Asuntos internos", "Proyectos"]

tabla_comisiones = sa.table("comisiones", sa.column("nombre", sa.String))


def upgrade() -> None:
    """Agrega las 4 comisiones del colectivo."""
    op.bulk_insert(tabla_comisiones, [{"nombre": nombre} for nombre in COMISIONES])


def downgrade() -> None:
    """Quita las 4 comisiones (solo si nadie las usa todavía)."""
    op.execute(
        tabla_comisiones.delete().where(tabla_comisiones.c.nombre.in_(COMISIONES))
    )
