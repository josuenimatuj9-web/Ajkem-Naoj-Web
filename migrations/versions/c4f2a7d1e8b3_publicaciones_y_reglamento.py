"""publicaciones y reglamento (S4-02)

Las publicaciones ganan tipo (anuncio, proyecto, reporte o aviso), autor,
lugar, fecha prevista y la marca de archivada (no se borran). El reglamento
se guarda en PDF dentro de la base, con todas sus versiones.

Revision ID: c4f2a7d1e8b3
Revises: db49bf2673c9
Create Date: 2026-12-08 10:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c4f2a7d1e8b3'
down_revision: Union[str, Sequence[str], None] = 'db49bf2673c9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('publicaciones', schema=None) as batch_op:
        batch_op.add_column(sa.Column('tipo', sa.String(length=20), nullable=False, server_default='anuncio'))
        batch_op.add_column(sa.Column('lugar', sa.String(length=120), nullable=True))
        batch_op.add_column(sa.Column('fecha_meta', sa.Date(), nullable=True))
        batch_op.add_column(sa.Column('autor_id', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('actualizada', sa.DateTime(), nullable=True))
        batch_op.add_column(sa.Column('archivada', sa.Boolean(), nullable=False, server_default=sa.false()))
        batch_op.create_foreign_key(batch_op.f('fk_publicaciones_autor_id_integrantes'), 'integrantes', ['autor_id'], ['id'])
        batch_op.create_check_constraint(batch_op.f('ck_publicaciones_tipo_valido'), "tipo IN ('anuncio', 'proyecto', 'reporte', 'aviso')")

    op.create_table('reglamentos',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('pdf', sa.LargeBinary(), nullable=False),
    sa.Column('nota', sa.Text(), nullable=True),
    sa.Column('subido_por_id', sa.Integer(), nullable=True),
    sa.Column('fecha', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['subido_por_id'], ['integrantes.id'], name=op.f('fk_reglamentos_subido_por_id_integrantes')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_reglamentos'))
    )


def downgrade() -> None:
    op.drop_table('reglamentos')
    with op.batch_alter_table('publicaciones', schema=None) as batch_op:
        batch_op.drop_constraint(batch_op.f('ck_publicaciones_tipo_valido'), type_='check')
        batch_op.drop_constraint(batch_op.f('fk_publicaciones_autor_id_integrantes'), type_='foreignkey')
        batch_op.drop_column('archivada')
        batch_op.drop_column('actualizada')
        batch_op.drop_column('autor_id')
        batch_op.drop_column('fecha_meta')
        batch_op.drop_column('lugar')
        batch_op.drop_column('tipo')
