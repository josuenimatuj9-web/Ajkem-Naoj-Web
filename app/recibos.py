"""Recibos (S2-03, HU-06): número correlativo, código, conceptos, anulación y PDF.

- Se emite solo al comprobar un pago (o al marcar pagado un huésped sin anfitrión).
- El número nunca se reutiliza: un recibo con error se anula y queda guardado.
- El recibo guarda copia de lo que dice, así el PDF sale siempre igual.
"""

import base64
import json
import secrets
from decimal import Decimal
from functools import lru_cache
from io import BytesIO
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import LUGAR_RECIBO, SELLO_RUTA, URL_PUBLICA
from app.letras import monto_en_letras
from app.modelos import Bitacora, Huesped, Integrante, Pago, Recibo
from app.modelos.tipos import ahora

# Letras y números que no se confunden entre sí (sin 0/O, 1/I/L)
ALFABETO_CODIGO = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"


class ErrorRecibo(Exception):
    """Algo no se puede hacer con el recibo; el mensaje se muestra tal cual."""


def nuevo_codigo(sesion: Session) -> str:
    """Código de verificación difícil de adivinar, por ejemplo 'K7Q2-9XM4'."""
    while True:
        letras = "".join(secrets.choice(ALFABETO_CODIGO) for _ in range(8))
        codigo = f"{letras[:4]}-{letras[4:]}"
        existe = sesion.scalars(select(Recibo.id).where(Recibo.codigo_verificacion == codigo)).first()
        if existe is None:
            return codigo


def siguiente_numero(sesion: Session) -> int:
    """El siguiente número correlativo, contando también los anulados."""
    return (sesion.scalar(select(func.max(Recibo.numero))) or 0) + 1


def numero_con_ceros(numero: int) -> str:
    return f"{numero:04d}"


def _emitir(sesion: Session, recibido_de: str, monto: Decimal, conceptos: list, quien: Integrante | None, **dueno) -> Recibo:
    recibo = Recibo(
        numero=siguiente_numero(sesion),
        codigo_verificacion=nuevo_codigo(sesion),
        recibido_de=recibido_de,
        monto=monto,
        conceptos=json.dumps([[texto, str(valor)] for texto, valor in conceptos], ensure_ascii=False),
        emitido_por_id=quien.id if quien else None,
        **dueno,
    )
    sesion.add(recibo)
    sesion.flush()
    sesion.add(
        Bitacora(
            integrante_id=quien.id if quien else None,
            accion="emitir_recibo",
            tabla="recibos",
            registro_id=recibo.id,
            detalle=f"Recibo {numero_con_ceros(recibo.numero)} a {recibido_de}: Q{monto}",
        )
    )
    return recibo


def emitir_recibo_de_pago(sesion: Session, fila, quien: Integrante | None) -> Recibo:
    """Recibo de la cuota de un integrante (con sus huéspedes). No hace commit.

    `fila` es la FilaIntegrante del mes: lo pagado cubre primero la cuota.
    """
    from app.finanzas_mes import nombre_mes

    pago: Pago = fila.pago
    mes = nombre_mes(pago.mes)
    conceptos = []
    if fila.cuota_cubierta:
        texto = f"Cuota de {mes}"
        if fila.cuota_cubierta < pago.monto_esperado:
            texto += f" (pago parcial de Q{pago.monto_esperado:,.2f})"
        conceptos.append((texto, fila.cuota_cubierta))
    if fila.huespedes_cubierto:
        noches = sum(h.noches or 0 for h in fila.huespedes_vigentes)
        meses = sum(1 for h in fila.huespedes_vigentes if h.noches is None)
        detalle = []
        if noches:
            detalle.append(f"{noches} noche(s)")
        if meses:
            detalle.append(f"{meses} mes(es) completo(s)")
        texto = f"Huéspedes de {mes}"
        if detalle:
            texto += f" ({', '.join(detalle)})"
        if fila.huespedes_cubierto < fila.total_huespedes:
            texto += " — pago parcial"
        conceptos.append((texto, fila.huespedes_cubierto))
    return _emitir(sesion, fila.integrante.nombre, fila.pagado, conceptos, quien, pago_id=pago.id)


def emitir_recibo_de_atrasado(
    sesion: Session, pago: Pago, mora: Pago | None, queda: Decimal | None, quien: Integrante | None
) -> Recibo:
    """Recibo de un pago atrasado (S3-02): una línea para el atrasado y otra para la mora.

    `queda` es lo que todavía debe de ese mes (None si el mes no está en el sistema).
    No hace commit.
    """
    from app.finanzas_mes import nombre_mes

    mes = nombre_mes(pago.mes_corresponde)
    texto = f"Pago atrasado de {mes}"
    if queda:
        texto += f" (pago parcial, queda Q{queda:,.2f})"
    conceptos = [(texto, pago.monto_pagado)]
    total = pago.monto_pagado
    if mora is not None:
        conceptos.append((f"Mora por pago atrasado de {mes}", mora.monto_pagado))
        total += mora.monto_pagado
    return _emitir(sesion, pago.integrante.nombre, total, conceptos, quien, pago_id=pago.id)


def emitir_recibo_de_huesped(sesion: Session, huesped: Huesped, quien: Integrante | None) -> Recibo:
    """Recibo de un huésped sin anfitrión. No hace commit."""
    from app.finanzas_mes import nombre_mes

    mes = nombre_mes(huesped.mes)
    if huesped.noches is None:
        texto = f"Hospedaje, mes completo de {mes}"
    else:
        texto = f"Hospedaje, {huesped.noches} noche(s) en {mes}"
    return _emitir(
        sesion, huesped.nombre_huesped, huesped.monto, [(texto, huesped.monto)], quien, huesped_id=huesped.id
    )


def recibo_vigente(recibos: list[Recibo]) -> Recibo | None:
    return next((r for r in recibos if not r.anulado), None)


def anular_recibo(sesion: Session, recibo_id: int, motivo: str, quien: Integrante | None) -> Recibo:
    """Anula un recibo con error. El pago vuelve a "recibido" para corregirlo
    y, al comprobarlo otra vez, sale un recibo nuevo con otro número."""
    from app.finanzas_mes import mes_cerrado, nombre_mes

    recibo = sesion.get(Recibo, recibo_id)
    if recibo is None:
        raise ErrorRecibo("Ese recibo no existe.")
    if recibo.anulado:
        raise ErrorRecibo("Ese recibo ya estaba anulado.")
    motivo = (motivo or "").strip()
    if not motivo:
        raise ErrorRecibo("Escribe el motivo para anular el recibo.")
    mes = _mes_del_recibo(recibo)
    if mes_cerrado(sesion, mes):
        raise ErrorRecibo(f"El mes de {nombre_mes(mes)} ya está cerrado y no acepta cambios.")

    recibo.anulado = True
    recibo.motivo_anulacion = motivo
    recibo.anulado_por_id = quien.id if quien else None
    recibo.fecha_anulacion = ahora()

    from app.atrasados import mora_de, recalcular_huespedes

    if recibo.pago and recibo.pago.concepto == "atrasado":
        # El atrasado y su mora vuelven a "recibido"; los huéspedes se recalculan
        pago = recibo.pago
        for cobro in (pago, mora_de(sesion, pago)):
            if cobro is not None and cobro.estado == "comprobado":
                cobro.estado = "recibido"
                cobro.validado_por_id = None
                cobro.fecha_validacion = None
        sesion.flush()
        recalcular_huespedes(sesion, pago.integrante_id, pago.mes_corresponde)
    elif recibo.pago:
        pago = recibo.pago
        pago.estado = "recibido"
        pago.validado_por_id = None
        pago.fecha_validacion = None
        # Quedan pagados solo los huéspedes cubiertos por pagos atrasados comprobados
        sesion.flush()
        recalcular_huespedes(sesion, pago.integrante_id, pago.mes)
    else:
        huesped = recibo.huesped
        huesped.pagado = False
        huesped.pagado_validado_por_id = None
        huesped.fecha_pago = None

    sesion.add(
        Bitacora(
            integrante_id=quien.id if quien else None,
            accion="anular_recibo",
            tabla="recibos",
            registro_id=recibo.id,
            detalle=f"Recibo {numero_con_ceros(recibo.numero)} anulado. Motivo: {motivo}",
        )
    )
    sesion.commit()
    return recibo


# --- PDF ---


@lru_cache(maxsize=4)
def _sello_como_imagen(ruta: str, modificado: float) -> str | None:
    """Sello con fondo transparente y tinta azul, listo para el PDF (data URI)."""
    from PIL import Image, ImageOps

    with Image.open(ruta) as original:
        gris = ImageOps.grayscale(original.convert("RGBA").convert("RGB"))
    # Lo oscuro es tinta; lo claro se vuelve transparente
    alfa = gris.point(lambda v: 0 if v > 200 else min(255, int((255 - v) * 1.4)))
    sello = Image.new("RGBA", gris.size, (32, 56, 140, 0))
    sello.putalpha(alfa)
    # Quitar el margen vacío alrededor del sello
    borde = alfa.getbbox()
    if borde:
        sello = sello.crop(borde)
    sello.thumbnail((600, 600))
    salida = BytesIO()
    sello.save(salida, format="PNG", optimize=True)
    return "data:image/png;base64," + base64.b64encode(salida.getvalue()).decode()


def sello_para_pdf(ruta: Path = SELLO_RUTA) -> str | None:
    if not ruta.is_file():
        return None
    return _sello_como_imagen(str(ruta), ruta.stat().st_mtime)


def datos_del_recibo(recibo: Recibo) -> dict:
    """Todo lo que se escribe en el recibo, a partir de la copia guardada."""
    return {
        "recibo": recibo,
        "numero": numero_con_ceros(recibo.numero),
        "monto": recibo.monto,
        "monto_letras": monto_en_letras(recibo.monto),
        "conceptos": [(texto, Decimal(valor)) for texto, valor in json.loads(recibo.conceptos)],
        "lugar": LUGAR_RECIBO,
        "fecha": recibo.fecha,
        "firma": recibo.emitido_por.nombre if recibo.emitido_por else "",
        "sello": sello_para_pdf(),
        "url_verificar": f"{URL_PUBLICA}/verificar",
    }


def pdf_del_recibo(recibo: Recibo) -> bytes:
    from app.plantillas import plantillas

    # WeasyPrint se carga aquí, después de leer .env (en Windows necesita la ruta de MSYS2)
    from weasyprint import HTML

    html = plantillas.get_template("recibo_pdf.html").render(**datos_del_recibo(recibo))
    return HTML(string=html).write_pdf()


# --- WhatsApp (S2-04, HU-07) ---


def telefono_whatsapp(telefono: str | None) -> str | None:
    """'47574839' -> '50247574839'. Devuelve None si no es un número de Guatemala válido."""
    digitos = "".join(c for c in (telefono or "") if c.isdigit())
    if len(digitos) == 11 and digitos.startswith("502"):
        digitos = digitos[3:]
    return f"502{digitos}" if len(digitos) == 8 else None


def _mes_del_recibo(recibo: Recibo) -> str:
    return recibo.pago.mes if recibo.pago else recibo.huesped.mes


def mensaje_whatsapp(recibo: Recibo) -> str:
    """Hola, Luis. Te comparto tu recibo No. 0012 del Colectivo Ajkem Na'oj por Q260.00
    (cuota y huéspedes de diciembre 2026). ¡Gracias!"""
    from app.finanzas_mes import nombre_mes

    mes = nombre_mes(_mes_del_recibo(recibo))
    if recibo.huesped_id:
        motivo = f"hospedaje de {mes}"
    elif recibo.pago.concepto == "atrasado":
        textos = [texto for texto, _ in json.loads(recibo.conceptos)]
        con_mora = " con mora" if any(t.startswith("Mora") for t in textos) else ""
        motivo = f"pago atrasado de {nombre_mes(recibo.pago.mes_corresponde)}{con_mora}"
    else:
        textos = [texto for texto, _ in json.loads(recibo.conceptos)]
        partes = []
        if any(t.startswith("Cuota") for t in textos):
            partes.append("cuota")
        if any(t.startswith("Huéspedes") for t in textos):
            partes.append("huéspedes")
        motivo = f"{' y '.join(partes) or 'pago'} de {mes}"
    primer_nombre = (recibo.recibido_de.split() or [""])[0]
    return (
        f"Hola, {primer_nombre}. Te comparto tu recibo No. {numero_con_ceros(recibo.numero)} "
        f"del Colectivo Ajkem Na'oj por Q{recibo.monto:,.2f} ({motivo}). ¡Gracias!"
    )


def enlace_whatsapp(recibo: Recibo) -> str:
    """Enlace wa.me con el mensaje. Sin teléfono, WhatsApp pide elegir el contacto."""
    from urllib.parse import quote

    telefono = None
    if recibo.pago:
        telefono = telefono_whatsapp(recibo.pago.integrante.telefono)
    return f"https://wa.me/{telefono or ''}?text={quote(mensaje_whatsapp(recibo))}"


def marcar_enviado(sesion: Session, recibo_id: int, medio: str, quien: Integrante | None) -> Recibo:
    """Marca el recibo como enviado por WhatsApp (se puede reenviar)."""
    recibo = sesion.get(Recibo, recibo_id)
    if recibo is None:
        raise ErrorRecibo("Ese recibo no existe.")
    if recibo.anulado:
        raise ErrorRecibo("Un recibo anulado no se envía.")
    reenvio = recibo.enviado_whatsapp
    recibo.enviado_whatsapp = True
    recibo.fecha_envio = ahora()
    forma = "compartiendo el PDF" if medio == "compartir" else "con el enlace de WhatsApp"
    sesion.add(
        Bitacora(
            integrante_id=quien.id if quien else None,
            accion="enviar_whatsapp",
            tabla="recibos",
            registro_id=recibo.id,
            detalle=f"{'Reenvío' if reenvio else 'Envío'} del recibo {numero_con_ceros(recibo.numero)} {forma}",
        )
    )
    sesion.commit()
    return recibo
