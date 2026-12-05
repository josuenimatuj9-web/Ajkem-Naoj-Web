"""Páginas de Finanzas: pantalla del mes con cuotas y huéspedes (S2-01)."""

from typing import Annotated

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.autenticacion import SinPermiso, Visitante, visitante_actual
from app.db import obtener_sesion
from app.finanzas_mes import (
    ErrorFinanzas,
    abrir_mes,
    agregar_huesped,
    ajustar_cuota,
    anular_huesped,
    es_mes_valido,
    mes_actual,
    mover_mes,
    nombre_mes,
    resumen_mes,
)
from app.modelos import Huesped, Pago
from app.plantillas import pagina

router = APIRouter(prefix="/finanzas")

# Mensajes de éxito por código (no se pone texto libre en la dirección)
AVISOS = {
    "abierto": "Mes abierto: se agregaron las cuotas de los integrantes activos.",
    "ya_abierto": "El mes ya estaba abierto; no había cuotas nuevas que agregar.",
    "huesped": "Huésped agregado.",
    "anulado": "Huésped anulado.",
    "cuota": "Cuota actualizada.",
}


def visitante_de_finanzas(visitante: Visitante = Depends(visitante_actual)) -> Visitante:
    """Solo Finanzas, la coordinación y el técnico."""
    if not visitante.acceso.puede_ver_comision("Finanzas"):
        raise SinPermiso
    return visitante


def _mostrar_mes(request: Request, sesion: Session, visitante: Visitante, mes: str, error=None, aviso=None):
    resumen = resumen_mes(sesion, mes)
    # Con HTMX el error se muestra dentro de la página (HTMX no cambia nada con 4xx)
    codigo = 400 if error and not request.headers.get("HX-Request") else 200
    return pagina(
        request,
        "finanzas_mes.html",
        visitante,
        codigo=codigo,
        resumen=resumen,
        titulo_mes=nombre_mes(mes),
        mes_anterior=mover_mes(mes, -1),
        mes_siguiente=mover_mes(mes, 1),
        error=error,
        aviso=aviso,
    )


def _volver(mes: str, aviso: str) -> RedirectResponse:
    return RedirectResponse(f"/finanzas/mes/{mes}?aviso={aviso}", status_code=303)


def _entero_o_nada(texto: str | None) -> int | None:
    texto = (texto or "").strip()
    if not texto:
        return None
    if not texto.isdigit():
        raise ErrorFinanzas("Las noches deben ser un número entero.")
    return int(texto)


@router.get("")
def inicio_finanzas(_visitante: Visitante = Depends(visitante_de_finanzas)):
    return RedirectResponse(f"/finanzas/mes/{mes_actual()}", status_code=303)


@router.get("/mes/{mes}")
def ver_mes(
    mes: str,
    request: Request,
    aviso: str | None = None,
    visitante: Visitante = Depends(visitante_de_finanzas),
    sesion: Session = Depends(obtener_sesion),
):
    if not es_mes_valido(mes):
        return pagina(request, "no_encontrada.html", visitante, codigo=404)
    return _mostrar_mes(request, sesion, visitante, mes, aviso=AVISOS.get(aviso or ""))


@router.post("/mes/{mes}/abrir")
def abrir(
    mes: str,
    request: Request,
    visitante: Visitante = Depends(visitante_de_finanzas),
    sesion: Session = Depends(obtener_sesion),
):
    if not es_mes_valido(mes):
        return pagina(request, "no_encontrada.html", visitante, codigo=404)
    try:
        nuevos = abrir_mes(sesion, mes, visitante.integrante)
    except ErrorFinanzas as error:
        return _mostrar_mes(request, sesion, visitante, mes, error=str(error))
    return _volver(mes, "abierto" if nuevos else "ya_abierto")


@router.post("/mes/{mes}/huespedes")
def nuevo_huesped(
    mes: str,
    request: Request,
    nombre: Annotated[str, Form()] = "",
    anfitrion_id: Annotated[str, Form()] = "",
    noches: Annotated[str, Form()] = "",
    mes_completo: Annotated[bool, Form()] = False,
    visitante: Visitante = Depends(visitante_de_finanzas),
    sesion: Session = Depends(obtener_sesion),
):
    if not es_mes_valido(mes):
        return pagina(request, "no_encontrada.html", visitante, codigo=404)
    try:
        agregar_huesped(
            sesion,
            mes,
            nombre,
            anfitrion_id=_entero_o_nada(anfitrion_id),
            noches=_entero_o_nada(noches),
            mes_completo=mes_completo,
            quien=visitante.integrante,
        )
    except ErrorFinanzas as error:
        sesion.rollback()
        return _mostrar_mes(request, sesion, visitante, mes, error=str(error))
    return _volver(mes, "huesped")


@router.post("/huespedes/{huesped_id}/anular")
def anular(
    huesped_id: int,
    request: Request,
    motivo: Annotated[str, Form()] = "",
    visitante: Visitante = Depends(visitante_de_finanzas),
    sesion: Session = Depends(obtener_sesion),
):
    huesped = sesion.get(Huesped, huesped_id)
    if huesped is None:
        return pagina(request, "no_encontrada.html", visitante, codigo=404)
    try:
        anular_huesped(sesion, huesped_id, motivo, visitante.integrante)
    except ErrorFinanzas as error:
        sesion.rollback()
        return _mostrar_mes(request, sesion, visitante, huesped.mes, error=str(error))
    return _volver(huesped.mes, "anulado")


@router.post("/pagos/{pago_id}/cuota")
def cambiar_cuota(
    pago_id: int,
    request: Request,
    monto: Annotated[str, Form()] = "",
    motivo: Annotated[str, Form()] = "",
    visitante: Visitante = Depends(visitante_de_finanzas),
    sesion: Session = Depends(obtener_sesion),
):
    pago = sesion.get(Pago, pago_id)
    if pago is None:
        return pagina(request, "no_encontrada.html", visitante, codigo=404)
    try:
        ajustar_cuota(sesion, pago_id, monto, motivo, visitante.integrante)
    except ErrorFinanzas as error:
        sesion.rollback()
        return _mostrar_mes(request, sesion, visitante, pago.mes, error=str(error))
    return _volver(pago.mes, "cuota")
