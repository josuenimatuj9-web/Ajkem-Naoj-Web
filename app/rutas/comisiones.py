"""Páginas de cada comisión y el reglamento (S4-02).

Finanzas tiene su propia pantalla; el panel de coordinación está en rutas/coordinacion.py.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from fastapi.responses import RedirectResponse, Response
from sqlalchemy.orm import Session

from app.autenticacion import SinPermiso, Visitante, visitante_actual
from app.db import obtener_sesion
from app.modelos import Publicacion, Reglamento
from app.permisos import COMISIONES, NOMBRE_POR_DIRECCION, PANTALLA_PROPIA
from app.plantillas import pagina, plantillas
from app.publicaciones import (
    ESTADOS_CERRADOS,
    TAMANO_MAXIMO_PDF,
    ErrorPublicacion,
    archivar,
    cambiar_estado,
    editar,
    historial,
    integrantes_activos,
    listas_de,
    publicar,
    puede_cambiar_reglamento,
    puede_publicar,
    reglamento_vigente,
    restaurar,
    subir_reglamento,
    versiones_del_reglamento,
)

router = APIRouter()
plantillas.env.globals["historial_de"] = historial
plantillas.env.globals["ESTADOS_CERRADOS"] = ESTADOS_CERRADOS

DIRECCION_POR_NOMBRE = {nombre: direccion for nombre, direccion in COMISIONES}

AVISOS = {
    "publicado": "Publicado. Ya lo ve la comisión y la coordinación.",
    "publicado_todos": "Publicado. Ya lo ven todos los integrantes.",
    "editado": "Cambios guardados.",
    "estado": "Estado cambiado.",
    "archivado": "Archivado. Sigue guardado al final de la lista.",
    "restaurado": "Se volvió a mostrar.",
    "reglamento": "Reglamento actualizado. Ya lo ven todos los integrantes.",
}


def _codigo(request: Request, error) -> int:
    return 400 if error and not request.headers.get("HX-Request") else 200


def _mostrar(request, sesion, visitante, comision, error=None, aviso=None):
    return pagina(
        request, "comision.html", visitante, codigo=_codigo(request, error),
        comision=comision,
        direccion=DIRECCION_POR_NOMBRE[comision],
        listas=listas_de(sesion, comision),
        puede_publicar=puede_publicar(visitante.acceso, comision),
        integrantes=integrantes_activos(sesion),
        sesion=sesion,
        error=error, aviso=aviso,
    )


def _comision_visible(direccion: str, visitante: Visitante) -> str | None:
    """Nombre de la comisión, o None si no existe. Sin permiso para verla: 403."""
    nombre = NOMBRE_POR_DIRECCION.get(direccion)
    if nombre is None:
        return None
    # El permiso se revisa aquí aunque la opción no salga en el menú
    if not visitante.acceso.puede_ver_comision(nombre):
        raise SinPermiso
    return nombre


@router.get("/comision/{direccion}")
def ver_comision(
    direccion: str,
    request: Request,
    aviso: str | None = None,
    visitante: Visitante = Depends(visitante_actual),
    sesion: Session = Depends(obtener_sesion),
):
    nombre = _comision_visible(direccion, visitante)
    if nombre is None:
        return pagina(request, "no_encontrada.html", visitante, codigo=404)
    if nombre in PANTALLA_PROPIA:
        return RedirectResponse(PANTALLA_PROPIA[nombre], status_code=303)
    return _mostrar(request, sesion, visitante, nombre, aviso=AVISOS.get(aviso or ""))


@router.post("/comision/{direccion}/publicar")
def nueva_publicacion(
    direccion: str,
    request: Request,
    tipo: Annotated[str, Form()] = "",
    titulo: Annotated[str, Form()] = "",
    texto: Annotated[str, Form()] = "",
    responsable_id: Annotated[str, Form()] = "",
    lugar: Annotated[str, Form()] = "",
    fecha_meta: Annotated[str, Form()] = "",
    visitante: Visitante = Depends(visitante_actual),
    sesion: Session = Depends(obtener_sesion),
):
    nombre = _comision_visible(direccion, visitante)
    if nombre is None or nombre in PANTALLA_PROPIA:
        return pagina(request, "no_encontrada.html", visitante, codigo=404)
    try:
        publicar(sesion, visitante.acceso, nombre, tipo, titulo, texto, responsable_id, lugar, fecha_meta,
                 visitante.integrante)
    except ErrorPublicacion as error:
        sesion.rollback()
        return _mostrar(request, sesion, visitante, nombre, error=str(error))
    aviso = "publicado_todos" if nombre == "Proyectos" else "publicado"
    return RedirectResponse(f"/comision/{direccion}?aviso={aviso}", status_code=303)


def _con_publicacion(request, sesion, visitante, publicacion_id, accion, aviso):
    """Hace una acción sobre una publicación y vuelve a la página de su comisión."""
    publicacion = sesion.get(Publicacion, publicacion_id)
    if publicacion is None:
        return pagina(request, "no_encontrada.html", visitante, codigo=404)
    comision = publicacion.comision.nombre
    if not visitante.acceso.puede_ver_comision(comision):
        raise SinPermiso
    try:
        accion()
    except ErrorPublicacion as error:
        sesion.rollback()
        return _mostrar(request, sesion, visitante, comision, error=str(error))
    return RedirectResponse(f"/comision/{DIRECCION_POR_NOMBRE[comision]}?aviso={aviso}", status_code=303)


@router.post("/publicaciones/{publicacion_id}/editar")
def editar_publicacion(
    publicacion_id: int,
    request: Request,
    titulo: Annotated[str, Form()] = "",
    texto: Annotated[str, Form()] = "",
    responsable_id: Annotated[str, Form()] = "",
    lugar: Annotated[str, Form()] = "",
    fecha_meta: Annotated[str, Form()] = "",
    visitante: Visitante = Depends(visitante_actual),
    sesion: Session = Depends(obtener_sesion),
):
    return _con_publicacion(
        request, sesion, visitante, publicacion_id,
        lambda: editar(sesion, visitante.acceso, publicacion_id, titulo, texto, responsable_id, lugar, fecha_meta,
                       visitante.integrante),
        "editado",
    )


@router.post("/publicaciones/{publicacion_id}/estado")
def estado_publicacion(
    publicacion_id: int,
    request: Request,
    estado: Annotated[str, Form()] = "",
    nota: Annotated[str, Form()] = "",
    visitante: Visitante = Depends(visitante_actual),
    sesion: Session = Depends(obtener_sesion),
):
    return _con_publicacion(
        request, sesion, visitante, publicacion_id,
        lambda: cambiar_estado(sesion, visitante.acceso, publicacion_id, estado, nota, visitante.integrante),
        "estado",
    )


@router.post("/publicaciones/{publicacion_id}/archivar")
def archivar_publicacion(
    publicacion_id: int,
    request: Request,
    visitante: Visitante = Depends(visitante_actual),
    sesion: Session = Depends(obtener_sesion),
):
    return _con_publicacion(
        request, sesion, visitante, publicacion_id,
        lambda: archivar(sesion, visitante.acceso, publicacion_id, visitante.integrante),
        "archivado",
    )


@router.post("/publicaciones/{publicacion_id}/restaurar")
def restaurar_publicacion(
    publicacion_id: int,
    request: Request,
    visitante: Visitante = Depends(visitante_actual),
    sesion: Session = Depends(obtener_sesion),
):
    return _con_publicacion(
        request, sesion, visitante, publicacion_id,
        lambda: restaurar(sesion, visitante.acceso, publicacion_id, visitante.integrante),
        "restaurado",
    )


# --- Reglamento (lo leen todos) ---


def _mostrar_reglamento(request, sesion, visitante, error=None, aviso=None):
    return pagina(
        request, "reglamento.html", visitante, codigo=_codigo(request, error),
        vigente=reglamento_vigente(sesion),
        versiones=versiones_del_reglamento(sesion),
        puede_cambiar=puede_cambiar_reglamento(visitante.acceso),
        error=error, aviso=aviso,
    )


@router.get("/reglamento")
def ver_reglamento(
    request: Request,
    aviso: str | None = None,
    visitante: Visitante = Depends(visitante_actual),
    sesion: Session = Depends(obtener_sesion),
):
    return _mostrar_reglamento(request, sesion, visitante, aviso=AVISOS.get(aviso or ""))


@router.post("/reglamento")
async def nuevo_reglamento(
    request: Request,
    archivo: Annotated[UploadFile | None, File()] = None,
    nota: Annotated[str, Form()] = "",
    visitante: Visitante = Depends(visitante_actual),
    sesion: Session = Depends(obtener_sesion),
):
    datos = b""
    if archivo is not None:
        # Se lee un poco más del límite: basta para saber si se pasa
        datos = await archivo.read(TAMANO_MAXIMO_PDF + 1)
    try:
        subir_reglamento(sesion, visitante.acceso, datos, nota, visitante.integrante)
    except ErrorPublicacion as error:
        sesion.rollback()
        return _mostrar_reglamento(request, sesion, visitante, error=str(error))
    return RedirectResponse("/reglamento?aviso=reglamento", status_code=303)


@router.get("/reglamento/{reglamento_id}/pdf")
def pdf_reglamento(
    reglamento_id: int,
    request: Request,
    descargar: bool = False,
    visitante: Visitante = Depends(visitante_actual),
    sesion: Session = Depends(obtener_sesion),
):
    reglamento = sesion.get(Reglamento, reglamento_id)
    if reglamento is None:
        return pagina(request, "no_encontrada.html", visitante, codigo=404)
    forma = "attachment" if descargar else "inline"
    nombre = f"reglamento_{reglamento.fecha:%Y-%m-%d}.pdf"
    return Response(
        reglamento.pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'{forma}; filename="{nombre}"', "Cache-Control": "no-store"},
    )
