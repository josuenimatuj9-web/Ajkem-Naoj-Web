"""Páginas de cada comisión y de coordinación (se llenan en los sprints 2 a 4)."""

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse

from app.autenticacion import SinPermiso, Visitante, visitante_actual
from app.permisos import NOMBRE_POR_DIRECCION, PANTALLA_PROPIA
from app.plantillas import pagina

router = APIRouter()


@router.get("/comision/{direccion}")
def ver_comision(direccion: str, request: Request, visitante: Visitante = Depends(visitante_actual)):
    nombre = NOMBRE_POR_DIRECCION.get(direccion)
    if nombre is None:
        return pagina(request, "no_encontrada.html", visitante, codigo=404)
    # El permiso se revisa aquí aunque la opción no salga en el menú
    if not visitante.acceso.puede_ver_comision(nombre):
        raise SinPermiso
    if nombre in PANTALLA_PROPIA:
        return RedirectResponse(PANTALLA_PROPIA[nombre], status_code=303)
    return pagina(request, "comision.html", visitante, comision=nombre)


@router.get("/coordinacion")
def ver_coordinacion(request: Request, visitante: Visitante = Depends(visitante_actual)):
    if not visitante.acceso.ve_coordinacion:
        raise SinPermiso
    return pagina(request, "comision.html", visitante, comision="Coordinación")
