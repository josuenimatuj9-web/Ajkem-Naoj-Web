"""Tablas del núcleo: integrantes, comisiones, coordinación, tarifas y bitácora."""

from datetime import date, datetime

from sqlalchemy import CheckConstraint, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base
from app.modelos.tipos import Mes, Monto, ahora


class Integrante(Base):
    """Persona del colectivo. También es quien inicia sesión."""

    __tablename__ = "integrantes"

    id: Mapped[int] = mapped_column(primary_key=True)
    nombre: Mapped[str] = mapped_column(String(120))
    telefono: Mapped[str | None] = mapped_column(String(20))
    correo: Mapped[str | None] = mapped_column(String(120))
    carrera: Mapped[str | None] = mapped_column(String(120))
    fecha_ingreso: Mapped[date | None]
    activo: Mapped[bool] = mapped_column(default=True)
    usuario: Mapped[str] = mapped_column(String(50), unique=True)
    # Se llena en S1-04 (login); vacía = no puede entrar todavía
    contrasena_hash: Mapped[str | None] = mapped_column(String(255))
    # Rol técnico (superadmin) según el PRD
    es_tecnico: Mapped[bool] = mapped_column(default=False)

    membresias: Mapped[list["Membresia"]] = relationship(back_populates="integrante")


class Comision(Base):
    """Catálogo de las 4 comisiones."""

    __tablename__ = "comisiones"

    id: Mapped[int] = mapped_column(primary_key=True)
    nombre: Mapped[str] = mapped_column(String(50), unique=True)

    membresias: Mapped[list["Membresia"]] = relationship(back_populates="comision")


class Membresia(Base):
    """Quién está en qué comisión y desde cuándo."""

    __tablename__ = "membresias"
    __table_args__ = (
        CheckConstraint("rol IN ('miembro', 'coordinador')", name="rol_valido"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    integrante_id: Mapped[int] = mapped_column(ForeignKey("integrantes.id"))
    comision_id: Mapped[int] = mapped_column(ForeignKey("comisiones.id"))
    rol: Mapped[str] = mapped_column(String(20), default="miembro")
    desde: Mapped[date]
    hasta: Mapped[date | None]  # vacía = sigue vigente

    integrante: Mapped[Integrante] = relationship(back_populates="membresias")
    comision: Mapped[Comision] = relationship(back_populates="membresias")


class PeriodoCoordinacion(Base):
    """Coordinadores-administradores vigentes y su historial."""

    __tablename__ = "periodos_coordinacion"

    id: Mapped[int] = mapped_column(primary_key=True)
    integrante_id: Mapped[int] = mapped_column(ForeignKey("integrantes.id"))
    desde: Mapped[date]
    hasta: Mapped[date | None]  # vacía = coordinador actual

    integrante: Mapped[Integrante] = relationship()


class Tarifa(Base):
    """Cuota, huésped por noche, huésped por mes completo y mora, con el mes desde el que aplican."""

    __tablename__ = "tarifas"
    __table_args__ = (
        CheckConstraint(
            "tipo IN ('cuota', 'huesped', 'huesped_mes', 'mora')", name="tipo_valido"
        ),
        UniqueConstraint("tipo", "vigente_desde"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tipo: Mapped[str] = mapped_column(String(20))
    monto: Mapped[Monto]
    vigente_desde: Mapped[Mes]


class Bitacora(Base):
    """Quién cambió qué y cuándo."""

    __tablename__ = "bitacora"

    id: Mapped[int] = mapped_column(primary_key=True)
    integrante_id: Mapped[int | None] = mapped_column(ForeignKey("integrantes.id"))
    accion: Mapped[str] = mapped_column(String(50))
    tabla: Mapped[str] = mapped_column(String(50))
    registro_id: Mapped[int | None]
    detalle: Mapped[str | None] = mapped_column(Text)
    fecha: Mapped[datetime] = mapped_column(default=ahora)

    integrante: Mapped[Integrante | None] = relationship()
