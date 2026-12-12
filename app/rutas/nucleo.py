"""Páginas del núcleo: entrar, salir, inicio y mi perfil."""

from typing import Annotated

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.autenticacion import Visitante, cerrar_sesion, iniciar_sesion, visitante_actual
from app.db import obtener_sesion
from app.modelos import Bitacora, Integrante
from app.plantillas import pagina
from app.publicaciones import ultimos_anuncios
from app.seguridad import cifrar, problema_con_contrasena, verificar

router = APIRouter()

MENSAJE_DATOS_INCORRECTOS = "Usuario o contraseña incorrectos."


def _anotar(sesion: Session, accion: str, integrante: Integrante | None, detalle: str | None = None):
    sesion.add(
        Bitacora(
            integrante_id=integrante.id if integrante else None,
            accion=accion,
            tabla="integrantes",
            registro_id=integrante.id if integrante else None,
            detalle=detalle,
        )
    )


@router.get("/entrar")
def formulario_entrar(request: Request):
    return pagina(request, "entrar.html")


@router.post("/entrar")
def entrar(
    request: Request,
    usuario: Annotated[str, Form()],
    contrasena: Annotated[str, Form()],
    sesion: Session = Depends(obtener_sesion),
):
    usuario = usuario.strip().lower()
    integrante = sesion.scalars(select(Integrante).where(Integrante.usuario == usuario)).first()

    # Siempre se verifica, exista o no el usuario, para no dar pistas
    correcta = verificar(contrasena, integrante.contrasena_hash if integrante else None)
    if not correcta or integrante is None or not integrante.activo:
        # Se anota el usuario escrito solo si existe (nunca la contraseña)
        _anotar(sesion, "entrada_fallida", integrante)
        sesion.commit()
        return pagina(
            request, "entrar.html", codigo=401, error=MENSAJE_DATOS_INCORRECTOS, usuario=usuario
        )

    iniciar_sesion(request, integrante)
    _anotar(sesion, "entrada", integrante)
    sesion.commit()
    return RedirectResponse("/", status_code=303)


@router.post("/salir")
def salir(request: Request):
    cerrar_sesion(request)
    return RedirectResponse("/entrar", status_code=303)


@router.get("/")
def inicio(
    request: Request,
    visitante: Visitante = Depends(visitante_actual),
    sesion: Session = Depends(obtener_sesion),
):
    return pagina(request, "inicio.html", visitante, anuncios=ultimos_anuncios(sesion))


@router.get("/perfil")
def perfil(request: Request, visitante: Visitante = Depends(visitante_actual)):
    return pagina(request, "perfil.html", visitante)


@router.post("/perfil/contrasena")
def cambiar_contrasena(
    request: Request,
    actual: Annotated[str, Form()],
    nueva: Annotated[str, Form()],
    repetida: Annotated[str, Form()],
    visitante: Visitante = Depends(visitante_actual),
    sesion: Session = Depends(obtener_sesion),
):
    integrante = sesion.get(Integrante, visitante.integrante.id)
    error = None
    if not verificar(actual, integrante.contrasena_hash):
        error = "La contraseña actual no es correcta."
    elif nueva != repetida:
        error = "La contraseña nueva no coincide al repetirla."
    else:
        error = problema_con_contrasena(nueva)

    if error:
        return pagina(request, "perfil.html", visitante, codigo=400, error=error)

    integrante.contrasena_hash = cifrar(nueva)
    _anotar(sesion, "cambio_contrasena", integrante)
    sesion.commit()
    return pagina(request, "perfil.html", visitante, aviso="Tu contraseña se cambió.")
