"""Pagos atrasados con y sin mora (S3-02, HU-12). Solo datos de ejemplo,
salvo los montos del acta de julio 2026."""

import json
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.atrasados import (
    comprobar_atrasado,
    deshacer_atrasado,
    deudas_anteriores,
    registrar_atrasado,
)
from app.finanzas_mes import (
    ErrorFinanzas,
    abrir_mes,
    agregar_huesped,
    comprobar_pago,
    fila_de,
    marcar_recibido,
    resumen_mes,
)
from app.modelos import Bitacora, Huesped, Integrante, Pago
from app.recibos import anular_recibo, mensaje_whatsapp
from tests.test_login import crear, entrar

JUNIO, JULIO, AGOSTO, SEPTIEMBRE = "2026-06", "2026-07", "2026-08", "2026-09"


@pytest.fixture
def ana(sesion):
    return crear(sesion, "ana.prueba", ["Finanzas"])


@pytest.fixture
def luis(sesion):
    return crear(sesion, "luis.prueba", ["Proyectos"])


def atrasado(sesion, quien, integrante, mes=AGOSTO, corresponde=JULIO, monto="200", mora=True, motivo="", metodo="efectivo"):
    return registrar_atrasado(
        sesion, mes, integrante.id, corresponde, monto, metodo, None, None, mora, motivo, quien
    )


def mora_del(sesion, pago):
    return sesion.scalars(
        select(Pago).where(
            Pago.integrante_id == pago.integrante_id, Pago.mes == pago.mes,
            Pago.mes_corresponde == pago.mes_corresponde, Pago.concepto == "mora",
        )
    ).first()


def julio_con_parcial(sesion, ana, luis, pagado="100"):
    """Julio abierto; Luis pagó solo una parte de su cuota de Q200."""
    abrir_mes(sesion, JULIO, ana)
    pago = fila_de(sesion, JULIO, luis.id).pago
    marcar_recibido(sesion, pago.id, pagado, "efectivo", None, None, ana)
    comprobar_pago(sesion, pago.id, ana)


# --- Registrar ---


def test_registrar_con_mora(sesion, ana, luis):
    julio_con_parcial(sesion, ana, luis)
    pago = atrasado(sesion, ana, luis, monto="100")
    assert pago.concepto == "atrasado" and pago.estado == "recibido"
    assert pago.mes == AGOSTO and pago.mes_corresponde == JULIO
    mora = mora_del(sesion, pago)
    assert mora.monto_pagado == Decimal("50.00") and mora.estado == "recibido"


def test_sin_mora_pide_motivo(sesion, ana, luis):
    with pytest.raises(ErrorFinanzas, match="motivo"):
        atrasado(sesion, ana, luis, mes=JULIO, corresponde=JUNIO, mora=False)
    pago = atrasado(sesion, ana, luis, mes=JULIO, corresponde=JUNIO, mora=False, motivo="Reunión del 15/07")
    assert pago.nota == "Sin mora: Reunión del 15/07"
    assert mora_del(sesion, pago) is None


def test_debe_ser_de_un_mes_anterior(sesion, ana, luis):
    with pytest.raises(ErrorFinanzas, match="mes anterior"):
        atrasado(sesion, ana, luis, mes=JULIO, corresponde=JULIO)
    with pytest.raises(ErrorFinanzas, match="mes al que corresponde"):
        atrasado(sesion, ana, luis, mes=JULIO, corresponde="junio")


def test_no_se_recibe_mas_de_lo_que_debe(sesion, ana, luis):
    julio_con_parcial(sesion, ana, luis)
    with pytest.raises(ErrorFinanzas, match="debe Q100.00"):
        atrasado(sesion, ana, luis, monto="150")


def test_sin_deuda_no_hay_atrasado(sesion, ana, luis):
    julio_con_parcial(sesion, ana, luis, pagado="200")
    with pytest.raises(ErrorFinanzas, match="no tiene saldo pendiente"):
        atrasado(sesion, ana, luis, monto="10")


def test_mes_fuera_del_sistema_se_registra_a_mano(sesion, ana, luis):
    pago = atrasado(sesion, ana, luis, mes=JULIO, corresponde=JUNIO, monto="200")
    assert pago.monto_pagado == Decimal("200.00")


def test_deposito_pide_boleta(sesion, ana, luis):
    with pytest.raises(ErrorFinanzas, match="boleta"):
        atrasado(sesion, ana, luis, mes=JULIO, corresponde=JUNIO, metodo="deposito")


def test_dos_veces_en_el_mismo_mes(sesion, ana, luis):
    atrasado(sesion, ana, luis, mes=JULIO, corresponde=JUNIO, monto="100")
    with pytest.raises(ErrorFinanzas, match="Ya hay un pago atrasado"):
        atrasado(sesion, ana, luis, mes=JULIO, corresponde=JUNIO, monto="100", mora=False, motivo="x")


# --- Por partes y mora una sola vez ---


def test_por_partes_la_mora_se_cobra_una_vez(sesion, ana, luis):
    abrir_mes(sesion, JULIO, ana)  # Luis no paga nada en julio: debe Q200
    primero = atrasado(sesion, ana, luis, mes=AGOSTO, monto="100")
    comprobar_atrasado(sesion, primero.id, ana)

    with pytest.raises(ErrorFinanzas, match="ya se le cobró"):
        atrasado(sesion, ana, luis, mes=SEPTIEMBRE, monto="100")
    segundo = atrasado(sesion, ana, luis, mes=SEPTIEMBRE, monto="100", mora=False)  # sin pedir motivo
    assert "ya se cobró" in segundo.nota
    comprobar_atrasado(sesion, segundo.id, ana)

    assert fila_de(sesion, JULIO, luis.id).saldo == Decimal("0.00")
    assert [d for d in deudas_anteriores(sesion, SEPTIEMBRE) if d.integrante.id == luis.id] == []
    septiembre = resumen_mes(sesion, SEPTIEMBRE)
    assert septiembre.total_atrasados_sin_mora == Decimal("100.00")
    assert septiembre.total_mora == Decimal("0.00")


# --- Deudas y saldo del mes original ---


def test_deudas_de_meses_anteriores(sesion, ana, luis):
    julio_con_parcial(sesion, ana, luis)
    deudas = deudas_anteriores(sesion, AGOSTO)
    # Ana no pagó nada (Q200) y Luis pagó Q100 de Q200
    assert [(d.integrante.usuario, d.mes, d.saldo) for d in deudas] == [
        ("ana.prueba", JULIO, Decimal("200.00")),
        ("luis.prueba", JULIO, Decimal("100.00")),
    ]
    assert deudas_anteriores(sesion, JULIO) == []


def test_el_mes_original_muestra_lo_pagado_despues(sesion, ana, luis):
    julio_con_parcial(sesion, ana, luis)
    pago = atrasado(sesion, ana, luis, monto="100")
    fila = fila_de(sesion, JULIO, luis.id)
    assert fila.pagado_atrasado == Decimal("100.00") and fila.saldo == Decimal("0.00")
    # Por cobrar de julio ya no cuenta lo de Luis
    assert resumen_mes(sesion, JULIO).por_cobrar == Decimal("200.00")
    # Si se deshace, vuelve a deber
    deshacer_atrasado(sesion, pago.id, "Error", ana)
    assert fila_de(sesion, JULIO, luis.id).saldo == Decimal("100.00")


def test_deshacer_y_volver_a_registrar(sesion, ana, luis):
    pago = atrasado(sesion, ana, luis, mes=JULIO, corresponde=JUNIO)
    deshacer_atrasado(sesion, pago.id, "Era de mayo", ana)
    assert pago.estado == "pendiente" and mora_del(sesion, pago).estado == "pendiente"
    assert resumen_mes(sesion, JULIO).total_atrasados == Decimal("0.00")
    otra_vez = atrasado(sesion, ana, luis, mes=JULIO, corresponde=JUNIO, mora=False, motivo="Reunión")
    assert otra_vez.id == pago.id  # se reutiliza el registro, no se borra nada
    assert mora_del(sesion, pago).estado == "pendiente"
    assert resumen_mes(sesion, JULIO).total_mora == Decimal("0.00")


# --- Comprobar y recibo ---


def test_comprobar_emite_recibo_con_dos_lineas(sesion, ana, luis):
    pago = atrasado(sesion, ana, luis, mes=JULIO, corresponde=JUNIO)
    comprobar_atrasado(sesion, pago.id, ana)
    assert pago.estado == "comprobado" and mora_del(sesion, pago).estado == "comprobado"
    recibo = pago.recibos[0]
    assert recibo.monto == Decimal("250.00")
    assert json.loads(recibo.conceptos) == [
        ["Pago atrasado de junio 2026", "200.00"],
        ["Mora por pago atrasado de junio 2026", "50.00"],
    ]
    assert "pago atrasado de junio 2026 con mora" in mensaje_whatsapp(recibo)


def test_recibo_de_pago_parcial_dice_cuanto_queda(sesion, ana, luis):
    abrir_mes(sesion, JULIO, ana)
    pago = atrasado(sesion, ana, luis, monto="150", mora=False, motivo="Reunión")
    comprobar_atrasado(sesion, pago.id, ana)
    assert json.loads(pago.recibos[0].conceptos) == [
        ["Pago atrasado de julio 2026 (pago parcial, queda Q50.00)", "150.00"],
    ]


def test_anular_recibo_regresa_atrasado_y_mora(sesion, ana, luis):
    pago = atrasado(sesion, ana, luis, mes=JULIO, corresponde=JUNIO)
    comprobar_atrasado(sesion, pago.id, ana)
    anular_recibo(sesion, pago.recibos[0].id, "Monto equivocado", ana)
    assert pago.estado == "recibido" and mora_del(sesion, pago).estado == "recibido"
    comprobar_atrasado(sesion, pago.id, ana)
    vigentes = [r for r in pago.recibos if not r.anulado]
    assert len(vigentes) == 1 and len(pago.recibos) == 2


def test_huespedes_pagados_con_atraso(sesion, ana, luis):
    abrir_mes(sesion, JULIO, ana)
    agregar_huesped(sesion, JULIO, "Visita", luis.id, 1, False, ana)
    pago_julio = fila_de(sesion, JULIO, luis.id).pago
    marcar_recibido(sesion, pago_julio.id, "200", "efectivo", None, None, ana)
    comprobar_pago(sesion, pago_julio.id, ana)
    huesped = sesion.scalars(select(Huesped)).one()
    assert not huesped.pagado

    pago = atrasado(sesion, ana, luis, monto="30", mora=False, motivo="Reunión")
    comprobar_atrasado(sesion, pago.id, ana)
    assert huesped.pagado
    anular_recibo(sesion, pago.recibos[0].id, "Error", ana)
    assert not huesped.pagado


def test_bitacora(sesion, ana, luis):
    pago = atrasado(sesion, ana, luis, mes=JULIO, corresponde=JUNIO)
    comprobar_atrasado(sesion, pago.id, ana)
    acciones = sesion.scalars(select(Bitacora.accion).where(Bitacora.registro_id == pago.id, Bitacora.tabla == "pagos")).all()
    assert acciones == ["registrar_atrasado", "comprobar_atrasado"]


# --- Acta de julio 2026 ---


def test_atrasados_del_acta_de_julio(sesion, ana):
    """Pago atrasado junio sin mora: Marilyn 200, Carla 200.
    Pago atrasado junio: Lesvy 200 + mora 50. (Nombres de ejemplo.)"""
    personas = [crear(sesion, usuario, ["Proyectos"]) for usuario in ("m.ejemplo", "c.ejemplo", "l.ejemplo")]
    sin_mora = [
        atrasado(sesion, ana, personas[0], mes=JULIO, corresponde=JUNIO, mora=False, motivo="Reunión quincenal"),
        atrasado(sesion, ana, personas[1], mes=JULIO, corresponde=JUNIO, mora=False, motivo="Reunión quincenal"),
    ]
    con_mora = atrasado(sesion, ana, personas[2], mes=JULIO, corresponde=JUNIO)
    for pago in [*sin_mora, con_mora]:
        comprobar_atrasado(sesion, pago.id, ana)

    julio = resumen_mes(sesion, JULIO)
    assert julio.total_atrasados_sin_mora == Decimal("400.00")
    assert julio.total_atrasados_con_mora == Decimal("200.00")
    assert julio.total_mora == Decimal("50.00")
    assert julio.total_atrasados == Decimal("650.00")
    assert isinstance(julio.total_atrasados, Decimal)


# --- Pantalla ---


def test_pantalla_registrar_y_comprobar(cliente, sesion, ana, luis):
    julio_con_parcial(sesion, ana, luis)
    abrir_mes(sesion, AGOSTO, ana)
    entrar(cliente, "ana.prueba")

    texto = cliente.get(f"/finanzas/mes/{AGOSTO}").text
    assert "Deudas de meses anteriores" in texto and "Persona luis.prueba · julio 2026" in texto

    respuesta = cliente.post(
        f"/finanzas/mes/{AGOSTO}/atrasados",
        data={"integrante_id": str(luis.id), "mes_corresponde": JULIO, "monto": "100",
              "metodo": "efectivo", "cobrar_mora": "si"},
    )
    assert "Pago atrasado registrado" in respuesta.text
    assert "Atrasados con mora" in respuesta.text

    pago_id = sesion.scalars(select(Pago.id).where(Pago.concepto == "atrasado")).one()
    respuesta = cliente.post(f"/finanzas/pagos/{pago_id}/comprobar")
    assert "Pago comprobado y recibo emitido." in respuesta.text
    assert "Recibo No. 0002" in respuesta.text  # el 0001 fue la cuota de julio

    texto = cliente.get(f"/finanzas/mes/{JULIO}").text
    assert "Pagado con atraso en agosto 2026" in texto


def test_pantalla_error_sin_motivo(cliente, sesion, ana, luis):
    abrir_mes(sesion, JULIO, ana)
    entrar(cliente, "ana.prueba")
    respuesta = cliente.post(
        f"/finanzas/mes/{JULIO}/atrasados",
        data={"integrante_id": str(luis.id), "mes_corresponde": JUNIO, "monto": "200", "metodo": "efectivo"},
    )
    assert respuesta.status_code == 400 and "motivo para no cobrar la mora" in respuesta.text


def test_otra_comision_no_registra(cliente, sesion, ana, luis):
    entrar(cliente, "luis.prueba")
    respuesta = cliente.post(
        f"/finanzas/mes/{JULIO}/atrasados",
        data={"integrante_id": str(luis.id), "mes_corresponde": JUNIO, "monto": "200", "metodo": "efectivo"},
    )
    assert respuesta.status_code == 403
    assert sesion.scalars(select(Pago)).all() == []
