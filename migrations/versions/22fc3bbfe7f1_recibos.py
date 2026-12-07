"""recibos (S2-03)

- Un recibo es de un pago de integrante o de un huésped sin anfitrión.
- Guarda copia de lo que dice (nombre, monto, conceptos) y quién lo emitió o anuló.

Revision ID: 22fc3bbfe7f1
Revises: 5be58daa476c
Create Date: 2026-12-06 19:42:29.934480

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '22fc3bbfe7f1'
down_revision: Union[str, Sequence[str], None] = '5be58daa476c'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('recibos', schema=None) as batch_op:
        batch_op.add_column(sa.Column('huesped_id', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('recibido_de', sa.String(length=120), nullable=False, server_default=''))
        batch_op.add_column(sa.Column('monto', sa.Numeric(precision=12, scale=2), nullable=False, server_default='0'))
        batch_op.add_column(sa.Column('conceptos', sa.Text(), nullable=False, server_default='[]'))
        batch_op.add_column(sa.Column('emitido_por_id', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('anulado_por_id', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('fecha_anulacion', sa.DateTime(), nullable=True))
        batch_op.alter_column('pago_id',
               existing_type=sa.INTEGER(),
               nullable=True)
        batch_op.create_foreign_key(batch_op.f('fk_recibos_anulado_por_id_integrantes'), 'integrantes', ['anulado_por_id'], ['id'])
        batch_op.create_foreign_key(batch_op.f('fk_recibos_emitido_por_id_integrantes'), 'integrantes', ['emitido_por_id'], ['id'])
        batch_op.create_foreign_key(batch_op.f('fk_recibos_huesped_id_huespedes'), 'huespedes', ['huesped_id'], ['id'])
        batch_op.create_check_constraint(
            batch_op.f('ck_recibos_de_pago_o_de_huesped'),
            "(pago_id IS NULL) <> (huesped_id IS NULL)",
        )



def downgrade() -> None:
    with op.batch_alter_table('recibos', schema=None) as batch_op:
        batch_op.drop_constraint(batch_op.f('ck_recibos_de_pago_o_de_huesped'), type_='check')
        batch_op.drop_constraint(batch_op.f('fk_recibos_huesped_id_huespedes'), type_='foreignkey')
        batch_op.drop_constraint(batch_op.f('fk_recibos_emitido_por_id_integrantes'), type_='foreignkey')
        batch_op.drop_constraint(batch_op.f('fk_recibos_anulado_por_id_integrantes'), type_='foreignkey')
        batch_op.alter_column('pago_id',
               existing_type=sa.INTEGER(),
               nullable=False)
        batch_op.drop_column('fecha_anulacion')
        batch_op.drop_column('anulado_por_id')
        batch_op.drop_column('emitido_por_id')
        batch_op.drop_column('conceptos')
        batch_op.drop_column('monto')
        batch_op.drop_column('recibido_de')
        batch_op.drop_column('huesped_id')

