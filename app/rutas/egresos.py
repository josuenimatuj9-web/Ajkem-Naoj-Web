"""Páginas de egresos y depósitos de Finanzas (S3-01)."""

from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.autenticacion import Visitante
from app.db import obtener_sesion
from app.egresos import (
    CATEGORIAS,
    SERVICIOS,
    TIPOS_DEPOSITO,
    agregar_egreso,
    anular_deposito,
    anular_egreso,
    devolver_deposito,
    hoy,
    registrar_deposito,
    resumen_depositos,
    resumen_egresos,
)
from app.finanzas_mes import ErrorFinanzas, es_mes_valido, mes_actual, mover_mes, nombre_mes
from app.modelos import Deposito, Egreso, Integrante
from app.plantillas import pagina, plantillas
from app.rutas.finanzas import _leer_imagen, visitante_de_finanzas

router = APIRouter(prefix="/finanzas")
plantillas.env.globals["nombre_mes"] = nombre_mes

AVISOS_EGRESOS = {
    "egreso": "Egreso agregado.",
    "egreso_anulado": "Egreso anulado.",
}
AVISOS_DEPOSITOS = {
    "deposito": "Depósito registrado. Cuenta como ingreso del mes en que se pagó.",
    "devuelto": "Depósito devuelto. Se agregó el egreso «Devolución de depósito» en el mes de la devolución.",
    "deposito_anulado": "Depósito anulado.",
}


def _con_htmx(request: Request, error) -> int:
    # Con HTMX el error se muestra dentro de la página (HTMX no cambia nada con 4xx)
    return 400 if error and not request.headers.get("HX-Request") else 200


# --- Egresos ---


def _mostrar_egresos(request, sesion, visitante, mes, error=None, aviso=None):
    return pagina(
        request,
        "egresos.html",
        visitante,
        codigo=_con_htmx(request, error),
        resumen=resumen_egresos(sesion, mes),
        titulo_mes=nombre_mes(mes),
        mes_anterior=mover_mes(mes, -1),
        mes_siguiente=mover_mes(mes, 1),
        categorias=CATEGORIAS,
        servicios=SERVICIOS,
        hoy=hoy(),
        error=error,
        aviso=aviso,
    )


@router.get("/egresos")
def egresos_inicio(_visitante: Visitante = Depends(visitante_de_finanzas)):
    return RedirectResponse(f"/finanzas/egresos/{mes_actual()}", status_code=303)


@router.get("/egresos/{mes}")
def ver_egresos(
    mes: str,
    request: Request,
    aviso: str | None = None,
    visitante: Visitante = Depends(visitante_de_finanzas),
    sesion: Session = Depends(obtener_sesion),
):
    if not es_mes_valido(mes):
        return pagina(request, "no_encontrada.html", visitante, codigo=404)
    return _mostrar_egresos(request, sesion, visitante, mes, aviso=AVISOS_EGRESOS.get(aviso or ""))


@router.post("/egresos/{mes}/nuevo")
async def nuevo_egreso(
    mes: str,
    request: Request,
    categoria: Annotated[str, Form()] = "",
    servicio: Annotated[str, Form()] = "",
    concepto: Annotated[str, Form()] = "",
    monto: Annotated[str, Form()] = "",
    fecha: Annotated[str, Form()] = "",
    imagen: Annotated[UploadFile | None, File()] = None,
    visitante: Visitante = Depends(visitante_de_finanzas),
    sesion: Session = Depends(obtener_sesion),
):
    if not es_mes_valido(mes):
        return pagina(request, "no_encontrada.html", visitante, codigo=404)
    try:
        archivo = await _leer_imagen(imagen)
        agregar_egreso(sesion, mes, categoria, servicio, concepto, monto, fecha, archivo, visitante.integrante)
    except ErrorFinanzas as error:
        sesion.rollback()
        return _mostrar_egresos(request, sesion, visitante, mes, error=str(error))
    return RedirectResponse(f"/finanzas/egresos/{mes}?aviso=egreso", status_code=303)


@router.post("/egresos/{egreso_id}/anular")
def quitar_egreso(
    egreso_id: int,
    request: Request,
    motivo: Annotated[str, Form()] = "",
    visitante: Visitante = Depends(visitante_de_finanzas),
    sesion: Session = Depends(obtener_sesion),
):
    egreso = sesion.get(Egreso, egreso_id)
    if egreso is None:
        return pagina(request, "no_encontrada.html", visitante, codigo=404)
    mes = egreso.mes
    try:
        anular_egreso(sesion, egreso_id, motivo, visitante.integrante)
    except ErrorFinanzas as error:
        sesion.rollback()
        return _mostrar_egresos(request, sesion, visitante, mes, error=str(error))
    return RedirectResponse(f"/finanzas/egresos/{mes}?aviso=egreso_anulado", status_code=303)


# --- Depósitos ---


def _mostrar_depositos(request, sesion, visitante, error=None, aviso=None):
    activos = sesion.scalars(
        select(Integrante).where(Integrante.activo.is_(True)).order_by(Integrante.nombre)
    ).all()
    return pagina(
        request,
        "depositos.html",
        visitante,
        codigo=_con_htmx(request, error),
        resumen=resumen_depositos(sesion),
        integrantes=activos,
        tipos=TIPOS_DEPOSITO,
        hoy=hoy(),
        error=error,
        aviso=aviso,
    )


@router.get("/depositos")
def ver_depositos(
    request: Request,
    aviso: str | None = None,
    visitante: Visitante = Depends(visitante_de_finanzas),
    sesion: Session = Depends(obtener_sesion),
):
    return _mostrar_depositos(request, sesion, visitante, aviso=AVISOS_DEPOSITOS.get(aviso or ""))


@router.post("/depositos/nuevo")
def nuevo_deposito(
    request: Request,
    integrante_id: Annotated[str, Form()] = "",
    concepto: Annotated[str, Form()] = "",
    monto: Annotated[str, Form()] = "",
    fecha: Annotated[str, Form()] = "",
    metodo: Annotated[str, Form()] = "",
    visitante: Visitante = Depends(visitante_de_finanzas),
    sesion: Session = Depends(obtener_sesion),
):
    try:
        registrar_deposito(
            sesion,
            int(integrante_id) if integrante_id.isdigit() else 0,
            concepto,
            monto,
            fecha,
            metodo,
            visitante.integrante,
        )
    except ErrorFinanzas as error:
        sesion.rollback()
        return _mostrar_depositos(request, sesion, visitante, error=str(error))
    return RedirectResponse("/finanzas/depositos?aviso=deposito", status_code=303)


@router.post("/depositos/{deposito_id}/devolver")
def devolver(
    deposito_id: int,
    request: Request,
    monto: Annotated[str, Form()] = "",
    fecha: Annotated[str, Form()] = "",
    visitante: Visitante = Depends(visitante_de_finanzas),
    sesion: Session = Depends(obtener_sesion),
):
    if sesion.get(Deposito, deposito_id) is None:
        return pagina(request, "no_encontrada.html", visitante, codigo=404)
    try:
        devolver_deposito(sesion, deposito_id, monto, fecha, visitante.integrante)
    except ErrorFinanzas as error:
        sesion.rollback()
        return _mostrar_depositos(request, sesion, visitante, error=str(error))
    return RedirectResponse("/finanzas/depositos?aviso=devuelto", status_code=303)


@router.post("/depositos/{deposito_id}/anular")
def quitar_deposito(
    deposito_id: int,
    request: Request,
    motivo: Annotated[str, Form()] = "",
    visitante: Visitante = Depends(visitante_de_finanzas),
    sesion: Session = Depends(obtener_sesion),
):
    if sesion.get(Deposito, deposito_id) is None:
        return pagina(request, "no_encontrada.html", visitante, codigo=404)
    try:
        anular_deposito(sesion, deposito_id, motivo, visitante.integrante)
    except ErrorFinanzas as error:
        sesion.rollback()
        return _mostrar_depositos(request, sesion, visitante, error=str(error))
    return RedirectResponse("/finanzas/depositos?aviso=deposito_anulado", status_code=303)
