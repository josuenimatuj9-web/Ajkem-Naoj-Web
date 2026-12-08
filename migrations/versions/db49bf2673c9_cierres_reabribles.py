"""cierres reabribles (S3-03)

Un mes reabierto conserva su cierre viejo (marcado como reabierto) y al
cerrarlo otra vez se crea otro; por eso el mes ya no es único. El PDF del acta
se guarda dentro de la base.

Revision ID: db49bf2673c9
Revises: a1ed4b4b5cf3
Create Date: 2026-12-07 19:14:28.805270

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'db49bf2673c9'
down_revision: Union[str, Sequence[str], None] = 'a1ed4b4b5cf3'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('cierres_mes', schema=None) as batch_op:
        batch_op.add_column(sa.Column('saldo_anterior_manual', sa.Boolean(), nullable=False, server_default=sa.false()))
        batch_op.add_column(sa.Column('pdf', sa.LargeBinary(), nullable=True))
        batch_op.add_column(sa.Column('reabierto', sa.Boolean(), nullable=False, server_default=sa.false()))
        batch_op.add_column(sa.Column('motivo_reapertura', sa.Text(), nullable=True))
        batch_op.add_column(sa.Column('reabierto_por_id', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('fecha_reapertura', sa.DateTime(), nullable=True))
        batch_op.drop_constraint(batch_op.f('uq_cierres_mes_mes'), type_='unique')
        batch_op.create_index(batch_op.f('ix_cierres_mes_mes'), ['mes'], unique=False)
        batch_op.create_foreign_key(batch_op.f('fk_cierres_mes_reabierto_por_id_integrantes'), 'integrantes', ['reabierto_por_id'], ['id'])



def downgrade() -> None:
    with op.batch_alter_table('cierres_mes', schema=None) as batch_op:
        batch_op.drop_constraint(batch_op.f('fk_cierres_mes_reabierto_por_id_integrantes'), type_='foreignkey')
        batch_op.drop_index(batch_op.f('ix_cierres_mes_mes'))
        batch_op.create_unique_constraint(batch_op.f('uq_cierres_mes_mes'), ['mes'])
        batch_op.drop_column('fecha_reapertura')
        batch_op.drop_column('reabierto_por_id')
        batch_op.drop_column('motivo_reapertura')
        batch_op.drop_column('reabierto')
        batch_op.drop_column('pdf')
        batch_op.drop_column('saldo_anterior_manual')

