"""Tablas de Proyectos y de las páginas básicas de las comisiones."""

from datetime import date, datetime

from sqlalchemy import CheckConstraint, ForeignKey, LargeBinary, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base
from app.modelos.nucleo import Comision, Integrante
from app.modelos.tipos import ahora


class Publicacion(Base):
    """Anuncios y proyectos (Proyectos), reportes (Infraestructura) y avisos (Asuntos internos).

    No se borran: lo viejo se archiva y se puede volver a mostrar.
    """

    __tablename__ = "publicaciones"
    __table_args__ = (
        CheckConstraint("tipo IN ('anuncio', 'proyecto', 'reporte', 'aviso')", name="tipo_valido"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    comision_id: Mapped[int] = mapped_column(ForeignKey("comisiones.id"))
    tipo: Mapped[str] = mapped_column(String(20))
    titulo: Mapped[str] = mapped_column(String(200))
    texto: Mapped[str | None] = mapped_column(Text)
    estado: Mapped[str | None] = mapped_column(String(30))
    responsable_id: Mapped[int | None] = mapped_column(ForeignKey("integrantes.id"))
    # Lugar del daño (reportes de Infraestructura)
    lugar: Mapped[str | None] = mapped_column(String(120))
    # Fecha prevista de un proyecto (opcional)
    fecha_meta: Mapped[date | None]
    autor_id: Mapped[int | None] = mapped_column(ForeignKey("integrantes.id"))
    fecha: Mapped[datetime] = mapped_column(default=ahora)
    actualizada: Mapped[datetime | None]
    archivada: Mapped[bool] = mapped_column(default=False)

    comision: Mapped[Comision] = relationship()
    responsable: Mapped[Integrante | None] = relationship(foreign_keys=[responsable_id])
    autor: Mapped[Integrante | None] = relationship(foreign_keys=[autor_id])


class Reglamento(Base):
    """Cada versión del reglamento en PDF. La más reciente es la vigente; las anteriores se guardan."""

    __tablename__ = "reglamentos"

    id: Mapped[int] = mapped_column(primary_key=True)
    pdf: Mapped[bytes] = mapped_column(LargeBinary)
    nota: Mapped[str | None] = mapped_column(Text)
    subido_por_id: Mapped[int | None] = mapped_column(ForeignKey("integrantes.id"))
    fecha: Mapped[datetime] = mapped_column(default=ahora)

    subido_por: Mapped[Integrante | None] = relationship()
