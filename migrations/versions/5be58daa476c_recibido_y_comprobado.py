"""recibido y comprobado (S2-02)

- Tabla comprobantes: imagen de la boleta guardada dentro de la base.
- Pagos: quién marcó "recibido" y cuándo, y la imagen de la boleta.
- Huéspedes sin anfitrión: método, boleta, imagen, quién validó y cuándo pagó.

Revision ID: 5be58daa476c
Revises: bb86e9868b75
Create Date: 2026-12-06 17:20:06.021826

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '5be58daa476c'
down_revision: Union[str, Sequence[str], None] = 'bb86e9868b75'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table('comprobantes',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('contenido', sa.LargeBinary(), nullable=False),
    sa.Column('tipo', sa.String(length=30), nullable=False),
    sa.Column('tamano', sa.Integer(), nullable=False),
    sa.Column('fecha', sa.DateTime(), nullable=False),
    sa.Column('subido_por_id', sa.Integer(), nullable=True),
    sa.ForeignKeyConstraint(['subido_por_id'], ['integrantes.id'], name=op.f('fk_comprobantes_subido_por_id_integrantes')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_comprobantes'))
    )
    with op.batch_alter_table('huespedes', schema=None) as batch_op:
        batch_op.add_column(sa.Column('metodo', sa.String(length=20), nullable=True))
        batch_op.add_column(sa.Column('boleta', sa.String(length=50), nullable=True))
        batch_op.add_column(sa.Column('comprobante_id', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('pagado_validado_por_id', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('fecha_pago', sa.DateTime(), nullable=True))
        batch_op.create_foreign_key(batch_op.f('fk_huespedes_comprobante_id_comprobantes'), 'comprobantes', ['comprobante_id'], ['id'])
        batch_op.create_foreign_key(batch_op.f('fk_huespedes_pagado_validado_por_id_integrantes'), 'integrantes', ['pagado_validado_por_id'], ['id'])
        batch_op.create_check_constraint(
            batch_op.f('ck_huespedes_metodo_valido'),
            "metodo IS NULL OR metodo IN ('deposito', 'efectivo')",
        )

    with op.batch_alter_table('pagos', schema=None) as batch_op:
        batch_op.add_column(sa.Column('comprobante_id', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('recibido_por_id', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('fecha_recibido', sa.DateTime(), nullable=True))
        batch_op.create_foreign_key(batch_op.f('fk_pagos_comprobante_id_comprobantes'), 'comprobantes', ['comprobante_id'], ['id'])
        batch_op.create_foreign_key(batch_op.f('fk_pagos_recibido_por_id_integrantes'), 'integrantes', ['recibido_por_id'], ['id'])



def downgrade() -> None:
    with op.batch_alter_table('pagos', schema=None) as batch_op:
        batch_op.drop_constraint(batch_op.f('fk_pagos_recibido_por_id_integrantes'), type_='foreignkey')
        batch_op.drop_constraint(batch_op.f('fk_pagos_comprobante_id_comprobantes'), type_='foreignkey')
        batch_op.drop_column('fecha_recibido')
        batch_op.drop_column('recibido_por_id')
        batch_op.drop_column('comprobante_id')

    with op.batch_alter_table('huespedes', schema=None) as batch_op:
        batch_op.drop_constraint(batch_op.f('ck_huespedes_metodo_valido'), type_='check')
        batch_op.drop_constraint(batch_op.f('fk_huespedes_pagado_validado_por_id_integrantes'), type_='foreignkey')
        batch_op.drop_constraint(batch_op.f('fk_huespedes_comprobante_id_comprobantes'), type_='foreignkey')
        batch_op.drop_column('fecha_pago')
        batch_op.drop_column('pagado_validado_por_id')
        batch_op.drop_column('comprobante_id')
        batch_op.drop_column('boleta')
        batch_op.drop_column('metodo')

    op.drop_table('comprobantes')
