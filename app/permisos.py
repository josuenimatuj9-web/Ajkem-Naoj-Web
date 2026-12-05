"""Quién puede ver qué. Todas las reglas de acceso viven aquí.

- Técnico: todo.
- Coordinador vigente: las 4 comisiones y el panel de coordinación.
- Integrante: sus comisiones vigentes y Proyectos (Proyectos lo ven todos).
"""

from dataclasses import dataclass
from datetime import date

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.modelos import Integrante, Membresia, PeriodoCoordinacion

# Comisiones en el orden del menú: (nombre en la base, dirección en la web)
COMISIONES = [
    ("Finanzas", "finanzas"),
    ("Infraestructura", "infraestructura"),
    ("Asuntos internos", "asuntos-internos"),
    ("Proyectos", "proyectos"),
]
NOMBRE_POR_DIRECCION = {direccion: nombre for nombre, direccion in COMISIONES}

# Comisiones que ya tienen su propia pantalla (las demás usan /comision/...)
PANTALLA_PROPIA = {"Finanzas": "/finanzas"}

# Comisión que ve cualquier integrante activo
COMISION_DE_TODOS = "Proyectos"


@dataclass
class Acceso:
    """Lo que una persona puede ver, calculado una vez por visita."""

    es_tecnico: bool
    es_coordinador: bool
    mis_comisiones: list[str]  # en las que es miembro hoy
    comisiones_visibles: list[str]  # las que aparecen en su menú

    @property
    def ve_coordinacion(self) -> bool:
        return self.es_tecnico or self.es_coordinador

    def puede_ver_comision(self, nombre: str) -> bool:
        return nombre in self.comisiones_visibles

    def menu(self) -> list[tuple[str, str]]:
        """Opciones del menú: (texto, dirección)."""
        opciones = [
            (nombre, PANTALLA_PROPIA.get(nombre, f"/comision/{direccion}"))
            for nombre, direccion in COMISIONES
            if nombre in self.comisiones_visibles
        ]
        if self.ve_coordinacion:
            opciones.append(("Coordinación", "/coordinacion"))
        return opciones


def _vigente(desde, hasta, hoy: date):
    """Condición: el periodo ya empezó y no ha terminado."""
    return (desde <= hoy) & or_(hasta.is_(None), hasta >= hoy)


def es_coordinador(sesion: Session, integrante: Integrante, hoy: date | None = None) -> bool:
    hoy = hoy or date.today()
    consulta = select(PeriodoCoordinacion.id).where(
        PeriodoCoordinacion.integrante_id == integrante.id,
        _vigente(PeriodoCoordinacion.desde, PeriodoCoordinacion.hasta, hoy),
    )
    return sesion.scalars(consulta).first() is not None


def comisiones_del_integrante(sesion: Session, integrante: Integrante, hoy: date | None = None) -> list[str]:
    hoy = hoy or date.today()
    consulta = select(Membresia).where(
        Membresia.integrante_id == integrante.id,
        _vigente(Membresia.desde, Membresia.hasta, hoy),
    )
    nombres = {m.comision.nombre for m in sesion.scalars(consulta)}
    return [nombre for nombre, _ in COMISIONES if nombre in nombres]


def calcular_acceso(sesion: Session, integrante: Integrante, hoy: date | None = None) -> Acceso:
    coordinador = es_coordinador(sesion, integrante, hoy)
    mias = comisiones_del_integrante(sesion, integrante, hoy)

    if integrante.es_tecnico or coordinador:
        visibles = [nombre for nombre, _ in COMISIONES]
    else:
        visibles = [nombre for nombre, _ in COMISIONES if nombre in mias or nombre == COMISION_DE_TODOS]

    return Acceso(
        es_tecnico=integrante.es_tecnico,
        es_coordinador=coordinador,
        mis_comisiones=mias,
        comisiones_visibles=visibles,
    )
