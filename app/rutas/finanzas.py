"""Páginas de Finanzas: pantalla del mes (S2-01) y recibido/comprobado (S2-02)."""

from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from fastapi.responses import RedirectResponse, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.atrasados import comprobar_atrasado, deshacer_atrasado, deudas_anteriores, registrar_atrasado
from app.autenticacion import SinPermiso, Visitante, visitante_actual
from app.db import obtener_sesion
from app.finanzas_mes import (
    ErrorFinanzas,
    abrir_mes,
    agregar_huesped,
    ajustar_cuota,
    anular_huesped,
    comprobar_pago,
    deshacer_recibido,
    es_mes_valido,
    marcar_huesped_pagado,
    marcar_recibido,
    mes_actual,
    mover_mes,
    nombre_mes,
    resumen_mes,
)
from app.comprobantes import TAMANO_MAXIMO
from app.modelos import Comprobante, Huesped, Integrante, Pago, Recibo
from app.plantillas import plantillas
from app.recibos import (
    ErrorRecibo,
    _mes_del_recibo,
    anular_recibo,
    enlace_whatsapp,
    marcar_enviado,
    mensaje_whatsapp,
    numero_con_ceros,
    pdf_del_recibo,
    telefono_whatsapp,
)
from app.plantillas import pagina

router = APIRouter(prefix="/finanzas")

# Para armar los botones de WhatsApp en la pantalla del mes
plantillas.env.globals["enlace_whatsapp"] = enlace_whatsapp
plantillas.env.globals["mensaje_whatsapp"] = mensaje_whatsapp
plantillas.env.globals["telefono_valido"] = lambda telefono: telefono_whatsapp(telefono) is not None
plantillas.env.globals["nombre_mes"] = nombre_mes

# Mensajes de éxito por código (no se pone texto libre en la dirección)
AVISOS = {
    "abierto": "Mes abierto: se agregaron las cuotas de los integrantes activos.",
    "ya_abierto": "El mes ya estaba abierto; no había cuotas nuevas que agregar.",
    "huesped": "Huésped agregado.",
    "anulado": "Huésped anulado.",
    "cuota": "Cuota actualizada.",
    "recibido": "Pago marcado como recibido.",
    "deshecho": "Se deshizo el recibido; el pago volvió a pendiente.",
    "comprobado": "Pago comprobado y recibo emitido.",
    "huesped_pagado": "Huésped marcado como pagado y recibo emitido.",
    "atrasado": "Pago atrasado registrado como recibido. Compruébalo para emitir su recibo.",
    "recibo_anulado": "Recibo anulado. El pago volvió a «recibido»: corrígelo y compruébalo otra vez para emitir un recibo nuevo.",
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
        deudas=deudas_anteriores(sesion, mes),
        # Todos, también los que ya salieron: pueden pagar una deuda vieja
        integrantes=sesion.scalars(select(Integrante).order_by(Integrante.nombre)).all(),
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


async def _leer_imagen(imagen: UploadFile | None) -> bytes | None:
    """Lee la imagen subida (o pegada). Sin archivo devuelve None."""
    if imagen is None or not imagen.filename:
        return None
    # Se lee un byte de más para saber si se pasó del límite sin cargarlo todo
    datos = await imagen.read(TAMANO_MAXIMO + 1)
    return datos or None


@router.post("/pagos/{pago_id}/recibido")
async def recibido(
    pago_id: int,
    request: Request,
    monto: Annotated[str, Form()] = "",
    metodo: Annotated[str, Form()] = "",
    boleta: Annotated[str, Form()] = "",
    imagen: Annotated[UploadFile | None, File()] = None,
    visitante: Visitante = Depends(visitante_de_finanzas),
    sesion: Session = Depends(obtener_sesion),
):
    pago = sesion.get(Pago, pago_id)
    if pago is None:
        return pagina(request, "no_encontrada.html", visitante, codigo=404)
    try:
        datos = await _leer_imagen(imagen)
        marcar_recibido(sesion, pago_id, monto, metodo, boleta, datos, visitante.integrante)
    except ErrorFinanzas as error:
        sesion.rollback()
        return _mostrar_mes(request, sesion, visitante, pago.mes, error=str(error))
    return _volver(pago.mes, "recibido")


@router.post("/pagos/{pago_id}/deshacer")
def deshacer(
    pago_id: int,
    request: Request,
    motivo: Annotated[str, Form()] = "",
    visitante: Visitante = Depends(visitante_de_finanzas),
    sesion: Session = Depends(obtener_sesion),
):
    pago = sesion.get(Pago, pago_id)
    if pago is None:
        return pagina(request, "no_encontrada.html", visitante, codigo=404)
    try:
        if pago.concepto == "atrasado":
            deshacer_atrasado(sesion, pago_id, motivo, visitante.integrante)
        else:
            deshacer_recibido(sesion, pago_id, motivo, visitante.integrante)
    except ErrorFinanzas as error:
        sesion.rollback()
        return _mostrar_mes(request, sesion, visitante, pago.mes, error=str(error))
    return _volver(pago.mes, "deshecho")


@router.post("/pagos/{pago_id}/comprobar")
def comprobar(
    pago_id: int,
    request: Request,
    visitante: Visitante = Depends(visitante_de_finanzas),
    sesion: Session = Depends(obtener_sesion),
):
    pago = sesion.get(Pago, pago_id)
    if pago is None:
        return pagina(request, "no_encontrada.html", visitante, codigo=404)
    try:
        if pago.concepto == "atrasado":
            comprobar_atrasado(sesion, pago_id, visitante.integrante)
        else:
            comprobar_pago(sesion, pago_id, visitante.integrante)
    except ErrorFinanzas as error:
        sesion.rollback()
        return _mostrar_mes(request, sesion, visitante, pago.mes, error=str(error))
    return _volver(pago.mes, "comprobado")


@router.post("/mes/{mes}/atrasados")
async def nuevo_atrasado(
    mes: str,
    request: Request,
    integrante_id: Annotated[str, Form()] = "",
    mes_corresponde: Annotated[str, Form()] = "",
    monto: Annotated[str, Form()] = "",
    metodo: Annotated[str, Form()] = "",
    boleta: Annotated[str, Form()] = "",
    cobrar_mora: Annotated[str, Form()] = "",
    motivo_sin_mora: Annotated[str, Form()] = "",
    imagen: Annotated[UploadFile | None, File()] = None,
    visitante: Visitante = Depends(visitante_de_finanzas),
    sesion: Session = Depends(obtener_sesion),
):
    """Pago atrasado (S3-02): entra este mes y corresponde a un mes anterior."""
    if not es_mes_valido(mes):
        return pagina(request, "no_encontrada.html", visitante, codigo=404)
    try:
        datos = await _leer_imagen(imagen)
        registrar_atrasado(
            sesion,
            mes,
            int(integrante_id) if integrante_id.isdigit() else 0,
            mes_corresponde.strip(),
            monto,
            metodo,
            boleta,
            datos,
            cobrar_mora == "si",
            motivo_sin_mora,
            visitante.integrante,
        )
    except ErrorFinanzas as error:
        sesion.rollback()
        return _mostrar_mes(request, sesion, visitante, mes, error=str(error))
    return _volver(mes, "atrasado")


@router.post("/huespedes/{huesped_id}/pagado")
async def huesped_pagado(
    huesped_id: int,
    request: Request,
    metodo: Annotated[str, Form()] = "",
    boleta: Annotated[str, Form()] = "",
    imagen: Annotated[UploadFile | None, File()] = None,
    visitante: Visitante = Depends(visitante_de_finanzas),
    sesion: Session = Depends(obtener_sesion),
):
    huesped = sesion.get(Huesped, huesped_id)
    if huesped is None:
        return pagina(request, "no_encontrada.html", visitante, codigo=404)
    try:
        datos = await _leer_imagen(imagen)
        marcar_huesped_pagado(sesion, huesped_id, metodo, boleta, datos, visitante.integrante)
    except ErrorFinanzas as error:
        sesion.rollback()
        return _mostrar_mes(request, sesion, visitante, huesped.mes, error=str(error))
    return _volver(huesped.mes, "huesped_pagado")


@router.get("/comprobantes/{comprobante_id}")
def ver_comprobante(
    comprobante_id: int,
    request: Request,
    visitante: Visitante = Depends(visitante_de_finanzas),
    sesion: Session = Depends(obtener_sesion),
):
    """Muestra la imagen de una boleta (solo Finanzas, coordinación y técnico)."""
    comprobante = sesion.get(Comprobante, comprobante_id)
    if comprobante is None:
        return pagina(request, "no_encontrada.html", visitante, codigo=404)
    return Response(
        content=comprobante.contenido,
        media_type=comprobante.tipo,
        headers={
            # Son datos privados: que el navegador no la guarde ni la comparta
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/recibos/{recibo_id}/pdf")
def descargar_recibo(
    recibo_id: int,
    request: Request,
    descargar: bool = False,
    visitante: Visitante = Depends(visitante_de_finanzas),
    sesion: Session = Depends(obtener_sesion),
):
    recibo = sesion.get(Recibo, recibo_id)
    if recibo is None:
        return pagina(request, "no_encontrada.html", visitante, codigo=404)
    nombre = f"recibo-{numero_con_ceros(recibo.numero)}{'-anulado' if recibo.anulado else ''}.pdf"
    return Response(
        content=pdf_del_recibo(recibo),
        media_type="application/pdf",
        headers={
            # "inline": se abre en el navegador; "attachment": se descarga directo
            "Content-Disposition": f'{"attachment" if descargar else "inline"}; filename="{nombre}"',
            "Cache-Control": "private, no-store",
        },
    )


@router.post("/recibos/{recibo_id}/anular")
def anular_un_recibo(
    recibo_id: int,
    request: Request,
    motivo: Annotated[str, Form()] = "",
    visitante: Visitante = Depends(visitante_de_finanzas),
    sesion: Session = Depends(obtener_sesion),
):
    recibo = sesion.get(Recibo, recibo_id)
    if recibo is None:
        return pagina(request, "no_encontrada.html", visitante, codigo=404)
    mes = _mes_del_recibo(recibo)
    try:
        anular_recibo(sesion, recibo_id, motivo, visitante.integrante)
    except ErrorRecibo as error:
        sesion.rollback()
        return _mostrar_mes(request, sesion, visitante, mes, error=str(error))
    return _volver(mes, "recibo_anulado")


@router.post("/recibos/{recibo_id}/enviado")
def enviado(
    recibo_id: int,
    medio: Annotated[str, Form()] = "enlace",
    visitante: Visitante = Depends(visitante_de_finanzas),
    sesion: Session = Depends(obtener_sesion),
):
    """Lo llama el botón de WhatsApp: marca el recibo como enviado."""
    try:
        marcar_enviado(sesion, recibo_id, medio, visitante.integrante)
    except ErrorRecibo as error:
        sesion.rollback()
        return Response(content=str(error), status_code=400, media_type="text/plain; charset=utf-8")
    return Response(status_code=204)
