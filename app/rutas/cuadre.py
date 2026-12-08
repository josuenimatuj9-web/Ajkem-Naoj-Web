"""Pantalla del cuadre del mes, cierre, reapertura y PDF (S3-03)."""

from typing import Annotated

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse, Response
from sqlalchemy.orm import Session

from app.autenticacion import Visitante
from app.cuadre import cerrar_mes, cierres_del_mes, cuadre_del_mes, leer_conciliacion, reabrir_mes
from app.db import obtener_sesion
from app.finanzas_mes import ErrorFinanzas, es_mes_valido, mes_actual, mover_mes, nombre_mes
from app.modelos import CierreMes
from app.pdf_cuadre import pdf_del_cuadre
from app.plantillas import pagina
from app.rutas.finanzas import visitante_de_finanzas

router = APIRouter(prefix="/finanzas")

AVISOS = {
    "cerrado": "Mes cerrado. El PDF del acta quedó guardado y el mes ya no acepta cambios.",
    "reabierto": "Mes reabierto. El cierre anterior quedó guardado en el historial.",
}


def _mostrar(request, sesion, visitante, mes, error=None, aviso=None, saldo_anterior="", bancos="", efectivo="", nota=""):
    try:
        montos = leer_conciliacion(saldo_anterior, bancos, efectivo)
    except ErrorFinanzas as problema:
        error = error or str(problema)
        montos = (None, None, None)
    cuadre = cuadre_del_mes(sesion, mes, *montos)
    return pagina(
        request,
        "cuadre.html",
        visitante,
        codigo=400 if error and not request.headers.get("HX-Request") else 200,
        cuadre=cuadre,
        historial=[c for c in cierres_del_mes(sesion, mes) if c.reabierto],
        titulo_mes=nombre_mes(mes),
        mes_anterior=mover_mes(mes, -1),
        mes_siguiente=mover_mes(mes, 1),
        puede_reabrir=visitante.acceso.ve_coordinacion,
        escrito={"saldo_anterior": saldo_anterior, "bancos": bancos, "efectivo": efectivo, "nota": nota},
        error=error,
        aviso=aviso,
    )


@router.get("/cuadre")
def cuadre_inicio(_visitante: Visitante = Depends(visitante_de_finanzas)):
    return RedirectResponse(f"/finanzas/cuadre/{mes_actual()}", status_code=303)


@router.get("/cuadre/{mes}")
def ver_cuadre(
    mes: str,
    request: Request,
    aviso: str | None = None,
    saldo_anterior: str = "",
    bancos: str = "",
    efectivo: str = "",
    nota: str = "",
    visitante: Visitante = Depends(visitante_de_finanzas),
    sesion: Session = Depends(obtener_sesion),
):
    """Con bancos y efectivo en la dirección muestra la conciliación (botón "Revisar")."""
    if not es_mes_valido(mes):
        return pagina(request, "no_encontrada.html", visitante, codigo=404)
    return _mostrar(
        request, sesion, visitante, mes, aviso=AVISOS.get(aviso or ""),
        saldo_anterior=saldo_anterior, bancos=bancos, efectivo=efectivo, nota=nota,
    )


@router.post("/cuadre/{mes}/cerrar")
def cerrar(
    mes: str,
    request: Request,
    saldo_anterior: Annotated[str, Form()] = "",
    bancos: Annotated[str, Form()] = "",
    efectivo: Annotated[str, Form()] = "",
    nota: Annotated[str, Form()] = "",
    visitante: Visitante = Depends(visitante_de_finanzas),
    sesion: Session = Depends(obtener_sesion),
):
    """Cierra el mes la persona de Finanzas que hace el cuadre."""
    if not es_mes_valido(mes):
        return pagina(request, "no_encontrada.html", visitante, codigo=404)
    try:
        cerrar_mes(sesion, mes, saldo_anterior, bancos, efectivo, nota, visitante.integrante)
    except ErrorFinanzas as error:
        sesion.rollback()
        return _mostrar(
            request, sesion, visitante, mes, error=str(error),
            saldo_anterior=saldo_anterior, bancos=bancos, efectivo=efectivo, nota=nota,
        )
    return RedirectResponse(f"/finanzas/cuadre/{mes}?aviso=cerrado", status_code=303)


@router.post("/cuadre/{mes}/reabrir")
def reabrir(
    mes: str,
    request: Request,
    motivo: Annotated[str, Form()] = "",
    visitante: Visitante = Depends(visitante_de_finanzas),
    sesion: Session = Depends(obtener_sesion),
):
    """Solo la coordinación (y el técnico) reabre un mes, en casos especiales."""
    if not es_mes_valido(mes):
        return pagina(request, "no_encontrada.html", visitante, codigo=404)
    if not visitante.acceso.ve_coordinacion:
        return _mostrar(request, sesion, visitante, mes, error="Solo un coordinador puede reabrir un mes cerrado.")
    try:
        reabrir_mes(sesion, mes, motivo, visitante.integrante)
    except ErrorFinanzas as error:
        sesion.rollback()
        return _mostrar(request, sesion, visitante, mes, error=str(error))
    return RedirectResponse(f"/finanzas/cuadre/{mes}?aviso=reabierto", status_code=303)


def _respuesta_pdf(contenido: bytes, nombre: str, descargar: bool) -> Response:
    forma = "attachment" if descargar else "inline"
    return Response(
        contenido,
        media_type="application/pdf",
        headers={"Content-Disposition": f'{forma}; filename="{nombre}"', "Cache-Control": "no-store"},
    )


@router.get("/cuadre/{mes}/pdf")
def pdf_cuadre(
    mes: str,
    request: Request,
    descargar: bool = False,
    saldo_anterior: str = "",
    bancos: str = "",
    efectivo: str = "",
    visitante: Visitante = Depends(visitante_de_finanzas),
    sesion: Session = Depends(obtener_sesion),
):
    """Mes cerrado: el PDF guardado. Mes abierto: un borrador con los datos de hoy."""
    if not es_mes_valido(mes):
        return pagina(request, "no_encontrada.html", visitante, codigo=404)
    cuadre = cuadre_del_mes(sesion, mes)
    if cuadre.cierre is not None and cuadre.cierre.pdf:
        return _respuesta_pdf(cuadre.cierre.pdf, f"cuadre-{mes}.pdf", descargar)
    try:
        montos = leer_conciliacion(saldo_anterior, bancos, efectivo)
    except ErrorFinanzas:
        montos = (None, None, None)
    borrador = cuadre_del_mes(sesion, mes, *montos)
    return _respuesta_pdf(pdf_del_cuadre(borrador), f"cuadre-{mes}-borrador.pdf", descargar)


@router.get("/cierres/{cierre_id}/pdf")
def pdf_de_un_cierre(
    cierre_id: int,
    request: Request,
    visitante: Visitante = Depends(visitante_de_finanzas),
    sesion: Session = Depends(obtener_sesion),
):
    """El PDF de un cierre anterior (también de los reabiertos)."""
    cierre = sesion.get(CierreMes, cierre_id)
    if cierre is None or not cierre.pdf:
        return pagina(request, "no_encontrada.html", visitante, codigo=404)
    return _respuesta_pdf(cierre.pdf, f"cuadre-{cierre.mes}-cierre-{cierre.id}.pdf", False)
