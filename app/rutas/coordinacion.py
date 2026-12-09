"""Panel de coordinación (S4-01): integrantes, relevo, tarifas y bitácora."""

from typing import Annotated

from fastapi import APIRouter, Depends, Form, Query, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.autenticacion import SinPermiso, Visitante, visitante_actual
from app.coordinacion import (
    NOMBRES_TARIFA,
    acciones_usadas,
    asignar_comision,
    buscar_bitacora,
    coordinadores_actuales,
    crear_integrante,
    desactivar,
    editar_integrante,
    fichas,
    fin_previsto,
    historial_coordinacion,
    hoy,
    nombre_accion,
    nueva_tarifa,
    quitar_comision,
    reactivar,
    relevar,
    restablecer_contrasena,
    tarifas_por_tipo,
    toca_relevo,
)
from app.db import obtener_sesion
from app.finanzas_mes import ErrorFinanzas, mes_actual, mover_mes, nombre_mes
from app.modelos import Comision, Integrante
from app.permisos import COMISIONES
from app.plantillas import pagina, plantillas

router = APIRouter(prefix="/coordinacion")
plantillas.env.globals["nombre_accion"] = nombre_accion
plantillas.env.globals["fin_previsto"] = fin_previsto

AVISOS = {
    "creado": "Integrante creado. Ya puede entrar con la contraseña común y cambiarla en «Mi perfil» si quiere.",
    "editado": "Datos guardados.",
    "comision": "Comisión asignada.",
    "comision_quitada": "Comisión quitada (queda en su historial).",
    "reactivado": "Integrante reactivado: recibirá cuota al abrir el próximo mes.",
    "contrasena": "Contraseña restablecida. Avísale que ya puede entrar.",
    "relevo": "Relevo registrado. Los que salen siguen en su comisión.",
    "tarifa": "Tarifa guardada. Los meses ya abiertos no cambian.",
}


def visitante_de_coordinacion(visitante: Visitante = Depends(visitante_actual)) -> Visitante:
    """Solo la coordinación vigente y el técnico."""
    if not visitante.acceso.ve_coordinacion:
        raise SinPermiso
    return visitante


def _codigo(request: Request, error) -> int:
    return 400 if error and not request.headers.get("HX-Request") else 200


def _comisiones(sesion: Session) -> list[Comision]:
    orden = [nombre for nombre, _ in COMISIONES]
    todas = sesion.scalars(select(Comision)).all()
    return sorted(todas, key=lambda c: orden.index(c.nombre) if c.nombre in orden else 99)


@router.get("")
def inicio(_visitante: Visitante = Depends(visitante_de_coordinacion)):
    return RedirectResponse("/coordinacion/integrantes", status_code=303)


# --- Integrantes ---


def _mostrar_integrantes(request, sesion, visitante, error=None, aviso=None):
    lista = fichas(sesion)
    comisiones = _comisiones(sesion)
    # Integrantes activos por comisión (para las tarjetas de arriba)
    conteo = {
        c.id: sum(1 for f in lista if f.integrante.activo and any(m.comision_id == c.id for m in f.comisiones))
        for c in comisiones
    }
    return pagina(
        request, "coord_integrantes.html", visitante, codigo=_codigo(request, error),
        fichas=lista, comisiones=comisiones, conteo=conteo, hoy=hoy(), error=error, aviso=aviso,
    )


@router.get("/integrantes")
def ver_integrantes(
    request: Request,
    aviso: str | None = None,
    visitante: Visitante = Depends(visitante_de_coordinacion),
    sesion: Session = Depends(obtener_sesion),
):
    return _mostrar_integrantes(request, sesion, visitante, aviso=AVISOS.get(aviso or ""))


def _hacer(request, sesion, visitante, accion, aviso: str):
    """Ejecuta una acción de integrantes: si sale bien, vuelve con el aviso; si no, muestra el error."""
    try:
        accion()
    except ErrorFinanzas as error:
        sesion.rollback()
        return _mostrar_integrantes(request, sesion, visitante, error=str(error))
    return RedirectResponse(f"/coordinacion/integrantes?aviso={aviso}", status_code=303)


@router.post("/integrantes/nuevo")
def nuevo_integrante(
    request: Request,
    nombre: Annotated[str, Form()] = "",
    usuario: Annotated[str, Form()] = "",
    telefono: Annotated[str, Form()] = "",
    carrera: Annotated[str, Form()] = "",
    fecha_ingreso: Annotated[str, Form()] = "",
    comisiones: Annotated[list[int], Form()] = [],
    contrasena: Annotated[str, Form()] = "",
    visitante: Visitante = Depends(visitante_de_coordinacion),
    sesion: Session = Depends(obtener_sesion),
):
    return _hacer(
        request, sesion, visitante,
        lambda: crear_integrante(sesion, nombre, usuario, telefono, carrera, fecha_ingreso, comisiones, contrasena, visitante.integrante),
        "creado",
    )


@router.post("/integrantes/{integrante_id}/editar")
def editar(
    integrante_id: int,
    request: Request,
    nombre: Annotated[str, Form()] = "",
    telefono: Annotated[str, Form()] = "",
    carrera: Annotated[str, Form()] = "",
    fecha_ingreso: Annotated[str, Form()] = "",
    visitante: Visitante = Depends(visitante_de_coordinacion),
    sesion: Session = Depends(obtener_sesion),
):
    return _hacer(
        request, sesion, visitante,
        lambda: editar_integrante(sesion, integrante_id, nombre, telefono, carrera, fecha_ingreso, visitante.integrante),
        "editado",
    )


@router.post("/integrantes/{integrante_id}/comisiones")
def agregar_comision(
    integrante_id: int,
    request: Request,
    comision_id: Annotated[str, Form()] = "",
    visitante: Visitante = Depends(visitante_de_coordinacion),
    sesion: Session = Depends(obtener_sesion),
):
    comision = int(comision_id) if comision_id.isdigit() else 0
    return _hacer(
        request, sesion, visitante,
        lambda: asignar_comision(sesion, integrante_id, comision, visitante.integrante),
        "comision",
    )


@router.post("/membresias/{membresia_id}/quitar")
def sacar_de_comision(
    membresia_id: int,
    request: Request,
    visitante: Visitante = Depends(visitante_de_coordinacion),
    sesion: Session = Depends(obtener_sesion),
):
    return _hacer(
        request, sesion, visitante, lambda: quitar_comision(sesion, membresia_id, visitante.integrante), "comision_quitada"
    )


@router.post("/integrantes/{integrante_id}/desactivar")
def desactivar_integrante(
    integrante_id: int,
    request: Request,
    motivo: Annotated[str, Form()] = "",
    visitante: Visitante = Depends(visitante_de_coordinacion),
    sesion: Session = Depends(obtener_sesion),
):
    try:
        pendiente = desactivar(sesion, integrante_id, motivo, visitante.integrante)
    except ErrorFinanzas as error:
        sesion.rollback()
        return _mostrar_integrantes(request, sesion, visitante, error=str(error))
    aviso = "Integrante desactivado: ya no puede entrar ni recibe cuota. Su historial se conserva."
    if pendiente:
        aviso += f" Tiene un depósito sin devolver de Q{pendiente:,.2f}: devuélvelo en Finanzas › Depósitos."
    return _mostrar_integrantes(request, sesion, visitante, aviso=aviso)


@router.post("/integrantes/{integrante_id}/reactivar")
def reactivar_integrante(
    integrante_id: int,
    request: Request,
    visitante: Visitante = Depends(visitante_de_coordinacion),
    sesion: Session = Depends(obtener_sesion),
):
    return _hacer(request, sesion, visitante, lambda: reactivar(sesion, integrante_id, visitante.integrante), "reactivado")


@router.post("/integrantes/{integrante_id}/contrasena")
def nueva_contrasena(
    integrante_id: int,
    request: Request,
    contrasena: Annotated[str, Form()] = "",
    visitante: Visitante = Depends(visitante_de_coordinacion),
    sesion: Session = Depends(obtener_sesion),
):
    return _hacer(
        request, sesion, visitante,
        lambda: restablecer_contrasena(sesion, integrante_id, contrasena, visitante.integrante),
        "contrasena",
    )


# --- Coordinación y relevo ---


def _mostrar_relevo(request, sesion, visitante, error=None, aviso=None):
    actuales = coordinadores_actuales(sesion)
    ids_actuales = {p.integrante_id for p in actuales}
    candidatos = sesion.scalars(
        select(Integrante).where(Integrante.activo.is_(True)).order_by(Integrante.nombre)
    ).all()
    return pagina(
        request, "coord_relevo.html", visitante, codigo=_codigo(request, error),
        actuales=actuales,
        candidatos=[c for c in candidatos if c.id not in ids_actuales],
        historial=historial_coordinacion(sesion),
        toca=toca_relevo(actuales),
        hoy=hoy(), error=error, aviso=aviso,
    )


@router.get("/relevo")
def ver_relevo(
    request: Request,
    aviso: str | None = None,
    visitante: Visitante = Depends(visitante_de_coordinacion),
    sesion: Session = Depends(obtener_sesion),
):
    return _mostrar_relevo(request, sesion, visitante, aviso=AVISOS.get(aviso or ""))


@router.post("/relevo")
def hacer_relevo(
    request: Request,
    salientes: Annotated[list[int], Form()] = [],
    entrantes: Annotated[list[str], Form()] = [],
    inicio: Annotated[str, Form()] = "",
    visitante: Visitante = Depends(visitante_de_coordinacion),
    sesion: Session = Depends(obtener_sesion),
):
    ids = [int(e) for e in entrantes if e.isdigit()]
    try:
        relevar(sesion, salientes, ids, inicio, visitante.integrante)
    except ErrorFinanzas as error:
        sesion.rollback()
        return _mostrar_relevo(request, sesion, visitante, error=str(error))
    return RedirectResponse("/coordinacion/relevo?aviso=relevo", status_code=303)


# --- Tarifas ---


def _mostrar_tarifas(request, sesion, visitante, error=None, aviso=None):
    return pagina(
        request, "coord_tarifas.html", visitante, codigo=_codigo(request, error),
        tarifas=tarifas_por_tipo(sesion), nombres=NOMBRES_TARIFA,
        mes_sugerido=mover_mes(mes_actual(), 1), titulo_mes=nombre_mes(mes_actual()),
        error=error, aviso=aviso,
    )


@router.get("/tarifas")
def ver_tarifas(
    request: Request,
    aviso: str | None = None,
    visitante: Visitante = Depends(visitante_de_coordinacion),
    sesion: Session = Depends(obtener_sesion),
):
    return _mostrar_tarifas(request, sesion, visitante, aviso=AVISOS.get(aviso or ""))


@router.post("/tarifas")
def guardar_tarifa(
    request: Request,
    tipo: Annotated[str, Form()] = "",
    monto: Annotated[str, Form()] = "",
    desde: Annotated[str, Form()] = "",
    visitante: Visitante = Depends(visitante_de_coordinacion),
    sesion: Session = Depends(obtener_sesion),
):
    try:
        nueva_tarifa(sesion, tipo, monto, desde, visitante.integrante)
    except ErrorFinanzas as error:
        sesion.rollback()
        return _mostrar_tarifas(request, sesion, visitante, error=str(error))
    return RedirectResponse("/coordinacion/tarifas?aviso=tarifa", status_code=303)


# --- Bitácora ---


@router.get("/bitacora")
def ver_bitacora(
    request: Request,
    mes: str = "",
    accion: str = "",
    pagina_num: Annotated[int, Query(alias="pagina", ge=1)] = 1,
    visitante: Visitante = Depends(visitante_de_coordinacion),
    sesion: Session = Depends(obtener_sesion),
):
    resultado = buscar_bitacora(sesion, mes, accion, pagina_num)
    return pagina(
        request, "coord_bitacora.html", visitante,
        resultado=resultado, acciones=acciones_usadas(sesion), mes=mes, accion=accion,
    )
