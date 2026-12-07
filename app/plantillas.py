"""Plantillas Jinja2 compartidas por todas las páginas."""

from decimal import Decimal
from pathlib import Path

from fastapi import Request
from fastapi.templating import Jinja2Templates

from app.autenticacion import Visitante
from app.config import AVISO_ENTORNO

CARPETA_PLANTILLAS = Path(__file__).resolve().parent / "templates"

plantillas = Jinja2Templates(directory=CARPETA_PLANTILLAS)


def quetzales(monto: Decimal | None) -> str:
    """Decimal('1200.5') -> 'Q1,200.50'."""
    if monto is None:
        return "—"
    return f"Q{monto:,.2f}"


plantillas.env.filters["quetzales"] = quetzales
plantillas.env.globals["aviso_entorno"] = AVISO_ENTORNO


def pagina(
    request: Request,
    nombre: str,
    visitante: Visitante | None = None,
    codigo: int = 200,
    **datos,
):
    """Muestra una plantilla con el menú del visitante (si hay sesión)."""
    contexto = {"visitante": visitante, "menu": visitante.acceso.menu() if visitante else [], **datos}
    return plantillas.TemplateResponse(request, nombre, contexto, status_code=codigo)
