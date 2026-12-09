"""Aplicación web del Colectivo Ajkem Na'oj."""

from fastapi import FastAPI, Request
from fastapi.responses import RedirectResponse, Response
from starlette.middleware.sessions import SessionMiddleware

from app.autenticacion import NoAutenticado, SinPermiso
from app.config import CLAVE_SECRETA, MINUTOS_SESION, SESION_SOLO_HTTPS
from app.plantillas import pagina
from app.rutas import comisiones, coordinacion, cuadre, egresos, finanzas, nucleo, verificar

app = FastAPI(title="Sistema del Colectivo Ajkem Na'oj")

# Cookie de sesión firmada: no se puede falsificar ni leer desde JavaScript
app.add_middleware(
    SessionMiddleware,
    secret_key=CLAVE_SECRETA,
    session_cookie="sesion_colectivo",
    max_age=MINUTOS_SESION * 60,
    same_site="lax",
    https_only=SESION_SOLO_HTTPS,
)

app.include_router(nucleo.router)
app.include_router(comisiones.router)
app.include_router(finanzas.router)
app.include_router(egresos.router)
app.include_router(cuadre.router)
app.include_router(coordinacion.router)
app.include_router(verificar.router)


@app.exception_handler(NoAutenticado)
def sin_sesion(request: Request, _error: NoAutenticado):
    """Sin sesión iniciada: a la página de entrar (también desde HTMX)."""
    if request.headers.get("HX-Request"):
        return Response(status_code=401, headers={"HX-Redirect": "/entrar"})
    return RedirectResponse("/entrar", status_code=303)


@app.exception_handler(SinPermiso)
def sin_permiso(request: Request, _error: SinPermiso):
    """Hay sesión, pero esa página no le corresponde: aviso con su menú."""
    visitante = getattr(request.state, "visitante", None)
    return pagina(request, "sin_permiso.html", visitante, codigo=403)
