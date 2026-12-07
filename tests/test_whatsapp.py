"""Botón de WhatsApp y marca de enviado (S2-04, HU-07). Solo datos de ejemplo."""

from urllib.parse import parse_qs, urlparse

import pytest
from sqlalchemy import select

from app.finanzas_mes import (
    abrir_mes,
    agregar_huesped,
    comprobar_pago,
    marcar_huesped_pagado,
    marcar_recibido,
    resumen_mes,
)
from app.modelos import Bitacora, Recibo
from app.recibos import (
    ErrorRecibo,
    anular_recibo,
    enlace_whatsapp,
    marcar_enviado,
    mensaje_whatsapp,
    telefono_whatsapp,
)
from tests.test_login import crear, entrar

JULIO = "2026-07"


@pytest.fixture
def ana(sesion):
    return crear(sesion, "ana.prueba", ["Finanzas"])


@pytest.fixture
def luis(sesion):
    luis = crear(sesion, "luis.prueba", ["Proyectos"])
    luis.nombre = "Luis Ejemplo Toj"
    luis.telefono = "55550002"
    sesion.commit()
    return luis


@pytest.fixture
def mes_abierto(sesion, ana, luis):
    abrir_mes(sesion, JULIO, ana)


def recibo_de(sesion, integrante, quien, monto="200"):
    fila = next(f for f in resumen_mes(sesion, JULIO).filas if f.integrante.id == integrante.id)
    pago = marcar_recibido(sesion, fila.pago.id, monto, "efectivo", None, None, quien)
    comprobar_pago(sesion, pago.id, quien)
    return pago.recibos[0]


# --- Teléfono ---


@pytest.mark.parametrize("telefono, esperado", [
    ("55550002", "50255550002"),
    ("5555-0002", "50255550002"),
    ("+502 5555 0002", "50255550002"),
    ("50255550002", "50255550002"),
    ("1234", None),
    ("", None),
    (None, None),
])
def test_telefono_whatsapp(telefono, esperado):
    assert telefono_whatsapp(telefono) == esperado


# --- Mensaje y enlace ---


def test_mensaje_de_cuota(sesion, mes_abierto, ana, luis):
    recibo = recibo_de(sesion, luis, ana)
    assert mensaje_whatsapp(recibo) == (
        "Hola, Luis. Te comparto tu recibo No. 0001 del Colectivo Ajkem Na'oj "
        "por Q200.00 (cuota de julio 2026). ¡Gracias!"
    )


def test_mensaje_de_cuota_y_huespedes(sesion, mes_abierto, ana, luis):
    agregar_huesped(sesion, JULIO, "Visita", luis.id, noches=2, mes_completo=False, quien=ana)
    recibo = recibo_de(sesion, luis, ana, monto="260")
    assert "por Q260.00 (cuota y huéspedes de julio 2026)" in mensaje_whatsapp(recibo)


def test_mensaje_no_lleva_el_codigo(sesion, mes_abierto, ana, luis):
    recibo = recibo_de(sesion, luis, ana)
    assert recibo.codigo_verificacion not in mensaje_whatsapp(recibo)
    assert "verificar" not in mensaje_whatsapp(recibo)


def test_enlace_abre_el_chat_del_integrante(sesion, mes_abierto, ana, luis):
    recibo = recibo_de(sesion, luis, ana)
    enlace = urlparse(enlace_whatsapp(recibo))
    assert enlace.netloc == "wa.me"
    assert enlace.path == "/50255550002"
    assert parse_qs(enlace.query)["text"][0] == mensaje_whatsapp(recibo)


def test_sin_telefono_whatsapp_pide_el_contacto(sesion, mes_abierto, ana, luis):
    luis.telefono = None
    sesion.commit()
    recibo = recibo_de(sesion, luis, ana)
    assert urlparse(enlace_whatsapp(recibo)).path == "/"


def test_huesped_sin_anfitrion(sesion, mes_abierto, ana):
    h = agregar_huesped(sesion, JULIO, "Salo Ejemplo", None, noches=None, mes_completo=True, quien=ana)
    marcar_huesped_pagado(sesion, h.id, "efectivo", None, None, ana)
    recibo = h.recibos[0]
    assert mensaje_whatsapp(recibo).startswith("Hola, Salo. Te comparto tu recibo No. 0001")
    assert "(hospedaje de julio 2026)" in mensaje_whatsapp(recibo)
    assert urlparse(enlace_whatsapp(recibo)).path == "/"


# --- Marca de enviado ---


def test_marcar_enviado(sesion, mes_abierto, ana, luis):
    recibo = recibo_de(sesion, luis, ana)
    assert not recibo.enviado_whatsapp
    marcar_enviado(sesion, recibo.id, "enlace", ana)
    assert recibo.enviado_whatsapp and recibo.fecha_envio is not None


def test_reenviar_queda_en_la_bitacora(sesion, mes_abierto, ana, luis):
    recibo = recibo_de(sesion, luis, ana)
    marcar_enviado(sesion, recibo.id, "enlace", ana)
    marcar_enviado(sesion, recibo.id, "compartir", ana)
    detalles = sesion.scalars(
        select(Bitacora.detalle).where(Bitacora.accion == "enviar_whatsapp").order_by(Bitacora.id)
    ).all()
    assert detalles == [
        "Envío del recibo 0001 con el enlace de WhatsApp",
        "Reenvío del recibo 0001 compartiendo el PDF",
    ]


def test_recibo_anulado_no_se_envia(sesion, mes_abierto, ana, luis):
    recibo = recibo_de(sesion, luis, ana)
    anular_recibo(sesion, recibo.id, "Error", ana)
    with pytest.raises(ErrorRecibo, match="anulado"):
        marcar_enviado(sesion, recibo.id, "enlace", ana)


# --- Pantalla ---


def test_botones_en_la_pantalla(cliente, sesion, mes_abierto, ana, luis):
    recibo_de(sesion, luis, ana)
    entrar(cliente, "ana.prueba")
    texto = cliente.get(f"/finanzas/mes/{JULIO}").text
    assert "Enviar por WhatsApp" in texto
    assert "Compartir PDF" in texto
    assert "https://wa.me/50255550002?text=" in texto


def test_boton_marca_enviado(cliente, sesion, mes_abierto, ana, luis):
    recibo = recibo_de(sesion, luis, ana)
    entrar(cliente, "ana.prueba")
    respuesta = cliente.post(f"/finanzas/recibos/{recibo.id}/enviado", data={"medio": "enlace"})
    assert respuesta.status_code == 204
    texto = cliente.get(f"/finanzas/mes/{JULIO}").text
    assert "Enviado por WhatsApp el" in texto
    assert "Reenviar por WhatsApp" in texto


def test_pdf_para_descargar(cliente, sesion, mes_abierto, ana, luis):
    recibo = recibo_de(sesion, luis, ana)
    entrar(cliente, "ana.prueba")
    respuesta = cliente.get(f"/finanzas/recibos/{recibo.id}/pdf", params={"descargar": "true"})
    assert respuesta.headers["content-disposition"].startswith("attachment;")


def test_aviso_si_no_hay_telefono(cliente, sesion, mes_abierto, ana, luis):
    luis.telefono = None
    sesion.commit()
    recibo_de(sesion, luis, ana)
    entrar(cliente, "ana.prueba")
    assert "No hay un teléfono válido guardado" in cliente.get(f"/finanzas/mes/{JULIO}").text


def test_otra_comision_no_marca_enviado(cliente, sesion, mes_abierto, ana, luis):
    recibo = recibo_de(sesion, luis, ana)
    entrar(cliente, "luis.prueba")
    assert cliente.post(f"/finanzas/recibos/{recibo.id}/enviado").status_code == 403
    sesion.expire_all()
    assert not sesion.get(Recibo, recibo.id).enviado_whatsapp
