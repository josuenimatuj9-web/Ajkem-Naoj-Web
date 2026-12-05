"""Quién está usando el sistema en cada visita (sesión iniciada)."""

from dataclasses import dataclass

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.db import obtener_sesion
from app.modelos import Integrante
from app.permisos import Acceso, calcular_acceso

CLAVE_EN_SESION = "integrante_id"


class NoAutenticado(Exception):
    """No hay sesión iniciada: se manda a la página de entrar."""


class SinPermiso(Exception):
    """Hay sesión, pero la persona no puede ver esa página."""


@dataclass
class Visitante:
    integrante: Integrante
    acceso: Acceso


def iniciar_sesion(request: Request, integrante: Integrante) -> None:
    request.session.clear()
    request.session[CLAVE_EN_SESION] = integrante.id


def cerrar_sesion(request: Request) -> None:
    request.session.clear()


def visitante_actual(request: Request, sesion: Session = Depends(obtener_sesion)) -> Visitante:
    """Dependencia de FastAPI: exige sesión iniciada con un usuario activo."""
    integrante_id = request.session.get(CLAVE_EN_SESION)
    integrante = sesion.get(Integrante, integrante_id) if integrante_id else None
    # Si un coordinador lo desactivó, pierde el acceso de inmediato
    if integrante is None or not integrante.activo or not integrante.contrasena_hash:
        request.session.clear()
        raise NoAutenticado
    visitante = Visitante(integrante=integrante, acceso=calcular_acceso(sesion, integrante))
    # Queda guardado para la página de "No tienes permiso"
    request.state.visitante = visitante
    return visitante
