"""Tablas de Proyectos y de las páginas básicas de las comisiones."""

from datetime import datetime

from sqlalchemy import ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base
from app.modelos.nucleo import Comision, Integrante
from app.modelos.tipos import ahora


class Publicacion(Base):
    """Anuncios, proyectos y avisos de cada comisión."""

    __tablename__ = "publicaciones"

    id: Mapped[int] = mapped_column(primary_key=True)
    comision_id: Mapped[int] = mapped_column(ForeignKey("comisiones.id"))
    titulo: Mapped[str] = mapped_column(String(200))
    texto: Mapped[str | None] = mapped_column(Text)
    estado: Mapped[str | None] = mapped_column(String(30))
    responsable_id: Mapped[int | None] = mapped_column(ForeignKey("integrantes.id"))
    fecha: Mapped[datetime] = mapped_column(default=ahora)

    comision: Mapped[Comision] = relationship()
    responsable: Mapped[Integrante | None] = relationship()
