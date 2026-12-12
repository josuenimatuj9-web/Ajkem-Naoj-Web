"""Modelos de la base de datos, un archivo por módulo.

Importar este paquete registra todas las tablas en Base.metadata
(Alembic lo necesita para generar las migraciones).
"""

from app.modelos.finanzas import (
    CierreMes,
    Comprobante,
    Deposito,
    Egreso,
    Huesped,
    Pago,
    Recibo,
)
from app.modelos.nucleo import (
    Bitacora,
    Comision,
    Integrante,
    Membresia,
    PeriodoCoordinacion,
    Tarifa,
)
from app.modelos.proyectos import Publicacion, Reglamento

__all__ = [
    "Bitacora",
    "CierreMes",
    "Comision",
    "Comprobante",
    "Deposito",
    "Egreso",
    "Huesped",
    "Integrante",
    "Membresia",
    "Pago",
    "PeriodoCoordinacion",
    "Publicacion",
    "Recibo",
    "Reglamento",
    "Tarifa",
]
