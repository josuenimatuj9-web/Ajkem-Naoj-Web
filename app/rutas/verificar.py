"""Página pública para verificar un recibo con su código (no pide iniciar sesión).

Muestra lo mínimo para saber si el recibo es auténtico: número, fecha,
monto y estado. Del nombre solo se muestran las iniciales, por privacidad.
"""

from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import obtener_sesion
from app.modelos import Recibo
from app.plantillas import pagina
from app.recibos import numero_con_ceros

router = APIRouter()


def iniciales(nombre: str) -> str:
    """'Ana María López' -> 'A. M. L.'"""
    return " ".join(f"{palabra[0].upper()}." for palabra in nombre.split() if palabra[0].isalpha())


@router.get("/verificar")
def verificar(request: Request, codigo: str = "", sesion: Session = Depends(obtener_sesion)):
    codigo = codigo.strip().upper().replace(" ", "")
    if codigo and "-" not in codigo and len(codigo) == 8:
        codigo = f"{codigo[:4]}-{codigo[4:]}"
    recibo = None
    if codigo:
        recibo = sesion.scalars(select(Recibo).where(Recibo.codigo_verificacion == codigo)).first()
    return pagina(
        request,
        "verificar.html",
        codigo_buscado=codigo,
        buscado=bool(codigo),
        recibo=recibo,
        numero=numero_con_ceros(recibo.numero) if recibo else None,
        iniciales=iniciales(recibo.recibido_de) if recibo else None,
    )
