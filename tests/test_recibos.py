"""Recibos en PDF (S2-03, HU-06). Solo datos de ejemplo."""

import json
import re
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.finanzas_mes import (
    abrir_mes,
    agregar_huesped,
    comprobar_pago,
    marcar_huesped_pagado,
    marcar_recibido,
    resumen_mes,
)
from app.letras import monto_en_letras
from app.modelos import Bitacora, Huesped, Pago, Recibo
from app.recibos import ErrorRecibo, anular_recibo, datos_del_recibo, pdf_del_recibo
from app.rutas.verificar import iniciales
from tests.test_login import crear, entrar

JULIO = "2026-07"


@pytest.fixture
def ana(sesion):
    return crear(sesion, "ana.prueba", ["Finanzas"])


@pytest.fixture
def luis(sesion):
    return crear(sesion, "luis.prueba", ["Proyectos"])


@pytest.fixture
def mes_abierto(sesion, ana, luis):
    abrir_mes(sesion, JULIO, ana)


def fila(sesion, integrante):
    return next(f for f in resumen_mes(sesion, JULIO).filas if f.integrante.id == integrante.id)


def pagar(sesion, integrante, quien, monto="200"):
    pago = marcar_recibido(sesion, fila(sesion, integrante).pago.id, monto, "efectivo", None, None, quien)
    comprobar_pago(sesion, pago.id, quien)
    return pago


def conceptos(recibo):
    return [(texto, Decimal(valor)) for texto, valor in json.loads(recibo.conceptos)]


# --- Montos en letras ---


@pytest.mark.parametrize("monto, texto", [
    ("1", "Un quetzal exacto"),
    ("21", "Veintiún quetzales exactos"),
    ("100", "Cien quetzales exactos"),
    ("115", "Ciento quince quetzales exactos"),
    ("260", "Doscientos sesenta quetzales exactos"),
    ("350", "Trescientos cincuenta quetzales exactos"),
    ("350.50", "Trescientos cincuenta quetzales con cincuenta centavos"),
    ("10.01", "Diez quetzales con un centavo"),
    ("0.21", "Cero quetzales con veintiún centavos"),
    ("1000", "Mil quetzales exactos"),
    ("21000", "Veintiún mil quetzales exactos"),
    ("25103.81", "Veinticinco mil ciento tres quetzales con ochenta y un centavos"),
    ("1000000", "Un millón de quetzales exactos"),
])
def test_monto_en_letras(monto, texto):
    assert monto_en_letras(Decimal(monto)) == texto


# --- Emisión ---


def test_al_comprobar_se_emite_el_recibo(sesion, mes_abierto, ana, luis):
    pago = pagar(sesion, luis, ana)
    recibo = sesion.scalars(select(Recibo).where(Recibo.pago_id == pago.id)).one()
    assert recibo.numero == 1
    assert re.fullmatch(r"[A-Z2-9]{4}-[A-Z2-9]{4}", recibo.codigo_verificacion)
    assert recibo.recibido_de == "Persona luis.prueba"
    assert recibo.monto == Decimal("200.00")
    assert recibo.emitido_por_id == ana.id
    assert conceptos(recibo) == [("Cuota de julio 2026", Decimal("200.00"))]


def test_marcar_recibido_no_emite_recibo(sesion, mes_abierto, ana, luis):
    marcar_recibido(sesion, fila(sesion, luis).pago.id, "200", "efectivo", None, None, ana)
    assert sesion.scalars(select(Recibo)).all() == []


def test_numeros_correlativos_y_unicos(sesion, mes_abierto, ana, luis):
    pagar(sesion, ana, ana)
    pagar(sesion, luis, ana)
    assert sorted(sesion.scalars(select(Recibo.numero))) == [1, 2]
    codigos = sesion.scalars(select(Recibo.codigo_verificacion)).all()
    assert len(set(codigos)) == 2


def test_recibo_separa_cuota_y_huespedes(sesion, mes_abierto, ana, luis):
    agregar_huesped(sesion, JULIO, "Visita", luis.id, noches=2, mes_completo=False, quien=ana)
    pago = pagar(sesion, luis, ana, monto="260")
    recibo = pago.recibos[0]
    assert recibo.monto == Decimal("260.00")
    assert conceptos(recibo) == [
        ("Cuota de julio 2026", Decimal("200.00")),
        ("Huéspedes de julio 2026 (2 noche(s))", Decimal("60.00")),
    ]


def test_recibo_de_pago_parcial(sesion, mes_abierto, ana, luis):
    pago = pagar(sesion, luis, ana, monto="100")
    assert conceptos(pago.recibos[0]) == [
        ("Cuota de julio 2026 (pago parcial de Q200.00)", Decimal("100.00")),
    ]


def test_recibo_de_huesped_sin_anfitrion(sesion, mes_abierto, ana):
    h = agregar_huesped(sesion, JULIO, "Visita Directa", None, noches=None, mes_completo=True, quien=ana)
    marcar_huesped_pagado(sesion, h.id, "efectivo", None, None, ana)
    recibo = sesion.scalars(select(Recibo).where(Recibo.huesped_id == h.id)).one()
    assert recibo.pago_id is None
    assert recibo.recibido_de == "Visita Directa"
    assert conceptos(recibo) == [("Hospedaje, mes completo de julio 2026", Decimal("350.00"))]


def test_recibo_debe_ser_de_pago_o_de_huesped(sesion):
    sesion.add(Recibo(numero=99, codigo_verificacion="AAAA-AAAA"))
    with pytest.raises(IntegrityError):
        sesion.flush()


def test_recibo_no_cambia_si_cambian_los_datos(sesion, mes_abierto, ana, luis):
    pago = pagar(sesion, luis, ana)
    luis.nombre = "Otro Nombre"
    sesion.commit()
    assert datos_del_recibo(pago.recibos[0])["recibo"].recibido_de == "Persona luis.prueba"


# --- Anulación ---


def test_anular_recibo_y_emitir_otro_con_numero_nuevo(sesion, mes_abierto, ana, luis):
    pago = pagar(sesion, luis, ana)
    primero = pago.recibos[0]
    anular_recibo(sesion, primero.id, "Monto equivocado", ana)

    assert primero.anulado and primero.motivo_anulacion == "Monto equivocado"
    assert primero.anulado_por_id == ana.id
    assert pago.estado == "recibido" and pago.validado_por_id is None

    comprobar_pago(sesion, pago.id, ana)
    numeros = sorted((r.numero, r.anulado) for r in sesion.scalars(select(Recibo)))
    assert numeros == [(1, True), (2, False)]  # el 1 no se reutiliza


def test_anular_devuelve_huespedes_a_no_pagados(sesion, mes_abierto, ana, luis):
    h = agregar_huesped(sesion, JULIO, "Visita", luis.id, noches=1, mes_completo=False, quien=ana)
    pago = pagar(sesion, luis, ana, monto="230")
    assert sesion.get(Huesped, h.id).pagado
    anular_recibo(sesion, pago.recibos[0].id, "Error", ana)
    assert not sesion.get(Huesped, h.id).pagado


def test_anular_recibo_de_huesped_sin_anfitrion(sesion, mes_abierto, ana):
    h = agregar_huesped(sesion, JULIO, "Visita Directa", None, noches=3, mes_completo=False, quien=ana)
    marcar_huesped_pagado(sesion, h.id, "efectivo", None, None, ana)
    anular_recibo(sesion, h.recibos[0].id, "Se equivocó de huésped", ana)
    assert not h.pagado
    marcar_huesped_pagado(sesion, h.id, "efectivo", None, None, ana)
    assert [r.numero for r in h.recibos if not r.anulado] == [2]


@pytest.mark.parametrize("motivo, mensaje", [("", "motivo")])
def test_anular_pide_motivo(sesion, mes_abierto, ana, luis, motivo, mensaje):
    pago = pagar(sesion, luis, ana)
    with pytest.raises(ErrorRecibo, match=mensaje):
        anular_recibo(sesion, pago.recibos[0].id, motivo, ana)


def test_no_se_anula_dos_veces(sesion, mes_abierto, ana, luis):
    pago = pagar(sesion, luis, ana)
    anular_recibo(sesion, pago.recibos[0].id, "Error", ana)
    with pytest.raises(ErrorRecibo, match="ya estaba"):
        anular_recibo(sesion, pago.recibos[0].id, "Error", ana)


def test_bitacora_de_recibos(sesion, mes_abierto, ana, luis):
    pago = pagar(sesion, luis, ana)
    anular_recibo(sesion, pago.recibos[0].id, "Error", ana)
    acciones = sesion.scalars(
        select(Bitacora.accion).where(Bitacora.tabla == "recibos").order_by(Bitacora.id)
    ).all()
    assert acciones == ["emitir_recibo", "anular_recibo"]


# --- PDF ---


def test_pdf_del_recibo(sesion, mes_abierto, ana, luis):
    pago = pagar(sesion, luis, ana)
    pdf = pdf_del_recibo(pago.recibos[0])
    assert pdf.startswith(b"%PDF")
    assert len(pdf) > 1000


def test_datos_del_recibo(sesion, mes_abierto, ana, luis):
    pago = pagar(sesion, luis, ana)
    datos = datos_del_recibo(pago.recibos[0])
    assert datos["numero"] == "0001"
    assert datos["monto_letras"] == "Doscientos quetzales exactos"
    assert datos["firma"] == "Persona ana.prueba"
    assert datos["lugar"] == "Colectivo de Estudiantes Ajkem Na'oj"


# --- Pantalla ---


def test_descargar_pdf_desde_la_pantalla(cliente, sesion, mes_abierto, ana, luis):
    pago = pagar(sesion, luis, ana)
    entrar(cliente, "ana.prueba")
    pagina = cliente.get(f"/finanzas/mes/{JULIO}")
    assert "Recibo No. 0001" in pagina.text

    respuesta = cliente.get(f"/finanzas/recibos/{pago.recibos[0].id}/pdf")
    assert respuesta.status_code == 200
    assert respuesta.headers["content-type"] == "application/pdf"
    assert 'filename="recibo-0001.pdf"' in respuesta.headers["content-disposition"]
    assert respuesta.content.startswith(b"%PDF")


def test_anular_desde_la_pantalla(cliente, sesion, mes_abierto, ana, luis):
    pago = pagar(sesion, luis, ana)
    entrar(cliente, "ana.prueba")
    respuesta = cliente.post(f"/finanzas/recibos/{pago.recibos[0].id}/anular", data={"motivo": "Error"})
    assert "Recibo anulado" in respuesta.text
    sesion.expire_all()  # la pantalla usó otra conexión: volver a leer
    assert sesion.get(Pago, pago.id).estado == "recibido"


def test_otra_comision_no_descarga_recibos(cliente, sesion, mes_abierto, ana, luis):
    pago = pagar(sesion, luis, ana)
    entrar(cliente, "luis.prueba")
    assert cliente.get(f"/finanzas/recibos/{pago.recibos[0].id}/pdf").status_code == 403


# --- Verificación pública ---


def test_verificar_recibo_valido_sin_iniciar_sesion(cliente, sesion, mes_abierto, ana, luis):
    pago = pagar(sesion, luis, ana)
    codigo = pago.recibos[0].codigo_verificacion
    respuesta = cliente.get("/verificar", params={"codigo": codigo.lower().replace("-", "")})
    assert respuesta.status_code == 200
    assert "Recibo válido" in respuesta.text
    assert "Q200.00" in respuesta.text
    assert "P. L." in respuesta.text  # solo iniciales
    assert "luis.prueba" not in respuesta.text


def test_verificar_recibo_anulado(cliente, sesion, mes_abierto, ana, luis):
    pago = pagar(sesion, luis, ana)
    recibo = pago.recibos[0]
    anular_recibo(sesion, recibo.id, "Error", ana)
    respuesta = cliente.get("/verificar", params={"codigo": recibo.codigo_verificacion})
    assert "ANULADO" in respuesta.text


def test_verificar_codigo_que_no_existe(cliente):
    respuesta = cliente.get("/verificar", params={"codigo": "ZZZZ-ZZZZ"})
    assert "No existe ningún recibo" in respuesta.text


def test_iniciales():
    assert iniciales("Ana María López") == "A. M. L."
