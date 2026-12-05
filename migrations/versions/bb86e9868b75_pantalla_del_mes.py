"""pantalla del mes (S2-01)

- Huéspedes: se pueden anular (no se borran) y se guarda quién los registró.
- Pagos: nota para explicar una cuota distinta (permiso especial, ingreso a mitad de mes).
- Tarifas: nuevo tipo "huesped_mes" (huésped por mes completo).
- Tarifas vigentes desde julio 2026: cuota Q200, huésped Q30 por noche,
  huésped mes completo Q350 y mora Q50.

Revision ID: bb86e9868b75
Revises: b7a1c3e9d201
Create Date: 2026-12-04 19:21:42.801939

"""
from decimal import Decimal
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'bb86e9868b75'
down_revision: Union[str, Sequence[str], None] = 'b7a1c3e9d201'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

MES_INICIAL = "2026-07"
TARIFAS_INICIALES = {
    "cuota": Decimal("200.00"),
    "huesped": Decimal("30.00"),
    "huesped_mes": Decimal("350.00"),
    "mora": Decimal("50.00"),
}

tabla_tarifas = sa.table(
    "tarifas",
    sa.column("tipo", sa.String),
    sa.column("monto", sa.Numeric(12, 2)),
    sa.column("vigente_desde", sa.String),
)


def upgrade() -> None:
    with op.batch_alter_table('huespedes', schema=None) as batch_op:
        batch_op.add_column(
            sa.Column('anulado', sa.Boolean(), nullable=False, server_default=sa.false())
        )
        batch_op.add_column(sa.Column('motivo_anulacion', sa.Text(), nullable=True))
        batch_op.add_column(sa.Column('registrado_por_id', sa.Integer(), nullable=True))
        batch_op.create_foreign_key(batch_op.f('fk_huespedes_registrado_por_id_integrantes'), 'integrantes', ['registrado_por_id'], ['id'])

    with op.batch_alter_table('pagos', schema=None) as batch_op:
        batch_op.add_column(sa.Column('nota', sa.Text(), nullable=True))

    with op.batch_alter_table('tarifas', schema=None) as batch_op:
        batch_op.drop_constraint(batch_op.f('ck_tarifas_tipo_valido'), type_='check')
        batch_op.create_check_constraint(
            batch_op.f('ck_tarifas_tipo_valido'),
            "tipo IN ('cuota', 'huesped', 'huesped_mes', 'mora')",
        )

    op.bulk_insert(
        tabla_tarifas,
        [
            {"tipo": tipo, "monto": monto, "vigente_desde": MES_INICIAL}
            for tipo, monto in TARIFAS_INICIALES.items()
        ],
    )


def downgrade() -> None:
    op.execute(
        tabla_tarifas.delete().where(tabla_tarifas.c.vigente_desde == MES_INICIAL)
    )

    with op.batch_alter_table('tarifas', schema=None) as batch_op:
        batch_op.drop_constraint(batch_op.f('ck_tarifas_tipo_valido'), type_='check')
        batch_op.create_check_constraint(
            batch_op.f('ck_tarifas_tipo_valido'), "tipo IN ('cuota', 'huesped', 'mora')"
        )

    with op.batch_alter_table('pagos', schema=None) as batch_op:
        batch_op.drop_column('nota')

    with op.batch_alter_table('huespedes', schema=None) as batch_op:
        batch_op.drop_constraint(batch_op.f('fk_huespedes_registrado_por_id_integrantes'), type_='foreignkey')
        batch_op.drop_column('registrado_por_id')
        batch_op.drop_column('motivo_anulacion')
        batch_op.drop_column('anulado')
