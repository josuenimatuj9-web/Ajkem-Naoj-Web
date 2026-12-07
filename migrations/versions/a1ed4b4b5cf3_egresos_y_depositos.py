"""egresos y depositos (S3-01)

- Egresos: detalle de servicio, comprobante (foto o PDF), anulación y enlace al depósito devuelto.
- Depósitos: mes en que entra el dinero, método, quién registró, monto devuelto y anulación.

Revision ID: a1ed4b4b5cf3
Revises: 22fc3bbfe7f1
Create Date: 2026-12-07 13:13:37.425659

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'a1ed4b4b5cf3'
down_revision: Union[str, Sequence[str], None] = '22fc3bbfe7f1'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('depositos', schema=None) as batch_op:
        batch_op.add_column(sa.Column('mes', sa.String(length=7), nullable=False, server_default=''))
        batch_op.add_column(sa.Column('metodo', sa.String(length=20), nullable=True))
        batch_op.add_column(sa.Column('registrado_por_id', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('monto_devuelto', sa.Numeric(precision=12, scale=2), nullable=True))
        batch_op.add_column(sa.Column('anulado', sa.Boolean(), nullable=False, server_default=sa.false()))
        batch_op.add_column(sa.Column('motivo_anulacion', sa.Text(), nullable=True))
        batch_op.create_foreign_key(batch_op.f('fk_depositos_registrado_por_id_integrantes'), 'integrantes', ['registrado_por_id'], ['id'])
        batch_op.create_check_constraint(
            batch_op.f('ck_depositos_metodo_valido'), "metodo IS NULL OR metodo IN ('deposito', 'efectivo')"
        )

    with op.batch_alter_table('egresos', schema=None) as batch_op:
        batch_op.add_column(sa.Column('servicio', sa.String(length=30), nullable=True))
        batch_op.add_column(sa.Column('comprobante_id', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('deposito_id', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('anulado', sa.Boolean(), nullable=False, server_default=sa.false()))
        batch_op.add_column(sa.Column('motivo_anulacion', sa.Text(), nullable=True))
        batch_op.add_column(sa.Column('anulado_por_id', sa.Integer(), nullable=True))
        batch_op.create_foreign_key(batch_op.f('fk_egresos_comprobante_id_comprobantes'), 'comprobantes', ['comprobante_id'], ['id'])
        batch_op.create_foreign_key(batch_op.f('fk_egresos_deposito_id_depositos'), 'depositos', ['deposito_id'], ['id'])
        batch_op.create_foreign_key(batch_op.f('fk_egresos_anulado_por_id_integrantes'), 'integrantes', ['anulado_por_id'], ['id'])
        batch_op.create_check_constraint(
            batch_op.f('ck_egresos_servicio_valido'),
            "servicio IS NULL OR servicio IN ('energia', 'agua', 'basura', 'internet', 'tarjeta_debito')",
        )



def downgrade() -> None:
    with op.batch_alter_table('egresos', schema=None) as batch_op:
        batch_op.drop_constraint(batch_op.f('ck_egresos_servicio_valido'), type_='check')
        batch_op.drop_constraint(batch_op.f('fk_egresos_anulado_por_id_integrantes'), type_='foreignkey')
        batch_op.drop_constraint(batch_op.f('fk_egresos_deposito_id_depositos'), type_='foreignkey')
        batch_op.drop_constraint(batch_op.f('fk_egresos_comprobante_id_comprobantes'), type_='foreignkey')
        batch_op.drop_column('anulado_por_id')
        batch_op.drop_column('motivo_anulacion')
        batch_op.drop_column('anulado')
        batch_op.drop_column('deposito_id')
        batch_op.drop_column('comprobante_id')
        batch_op.drop_column('servicio')

    with op.batch_alter_table('depositos', schema=None) as batch_op:
        batch_op.drop_constraint(batch_op.f('ck_depositos_metodo_valido'), type_='check')
        batch_op.drop_constraint(batch_op.f('fk_depositos_registrado_por_id_integrantes'), type_='foreignkey')
        batch_op.drop_column('motivo_anulacion')
        batch_op.drop_column('anulado')
        batch_op.drop_column('monto_devuelto')
        batch_op.drop_column('registrado_por_id')
        batch_op.drop_column('metodo')
        batch_op.drop_column('mes')

