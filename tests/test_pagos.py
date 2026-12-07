"""Recibido y comprobado (S2-02, HU-05). Solo datos de ejemplo."""

from decimal import Decimal
from io import BytesIO

import pytest
from PIL import Image
from sqlalchemy import select

from app.comprobantes import ImagenInvalida, preparar_imagen
from app.finanzas_mes import (
    ErrorFinanzas,
    abrir_mes,
    agregar_huesped,
    anular_huesped,
    comprobar_pago,
    deshacer_recibido,
    marcar_huesped_pagado,
    marcar_recibido,
    resumen_mes,
)
from app.modelos import Bitacora, CierreMes, Comprobante, Huesped, Pago
from tests.test_login import crear, entrar

JULIO = "2026-07"


def imagen_de_prueba(ancho=3000, alto=2000, formato="PNG") -> bytes:
    salida = BytesIO()
    Image.new("RGB", (ancho, alto), (200, 220, 240)).save(salida, format=formato)
    return salida.getvalue()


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


def recibir(sesion, integrante, quien, monto="200", metodo="efectivo", boleta=None, imagen=None):
    return marcar_recibido(sesion, fila(sesion, integrante).pago.id, monto, metodo, boleta, imagen, quien)


# --- Paso 1: recibido ---


def test_marcar_recibido_guarda_metodo_quien_y_cuando(sesion, mes_abierto, ana, luis):
    pago = recibir(sesion, luis, ana, metodo="deposito", boleta="123456")
    assert pago.estado == "recibido"
    assert pago.monto_pagado == Decimal("200.00")
    assert pago.metodo == "deposito" and pago.boleta == "123456"
    assert pago.recibido_por_id == ana.id and pago.fecha_recibido is not None
    assert pago.validado_por_id is None


def test_deposito_necesita_boleta_o_imagen(sesion, mes_abierto, ana, luis):
    with pytest.raises(ErrorFinanzas, match="boleta"):
        recibir(sesion, luis, ana, metodo="deposito")


def test_deposito_con_solo_la_imagen(sesion, mes_abierto, ana, luis):
    pago = recibir(sesion, luis, ana, metodo="deposito", imagen=imagen_de_prueba())
    assert pago.boleta is None
    assert pago.comprobante.tipo == "image/jpeg"


def test_efectivo_no_necesita_boleta(sesion, mes_abierto, ana, luis):
    assert recibir(sesion, luis, ana, metodo="efectivo").estado == "recibido"


@pytest.mark.parametrize("monto, mensaje", [("0", "mayor que cero"), ("250", "mayor que el total")])
def test_monto_pagado_fuera_de_rango(sesion, mes_abierto, ana, luis, monto, mensaje):
    with pytest.raises(ErrorFinanzas, match=mensaje):
        recibir(sesion, luis, ana, monto=monto)


def test_metodo_invalido(sesion, mes_abierto, ana, luis):
    with pytest.raises(ErrorFinanzas, match="método"):
        recibir(sesion, luis, ana, metodo="tarjeta")


def test_no_se_marca_recibido_dos_veces(sesion, mes_abierto, ana, luis):
    recibir(sesion, luis, ana)
    with pytest.raises(ErrorFinanzas, match="ya estaba"):
        recibir(sesion, luis, ana)


# --- Paso 2: comprobado ---


def test_no_se_puede_comprobar_sin_estar_recibido(sesion, mes_abierto, ana, luis):
    with pytest.raises(ErrorFinanzas, match="Primero"):
        comprobar_pago(sesion, fila(sesion, luis).pago.id, ana)


def test_comprobar_guarda_las_dos_personas(sesion, mes_abierto, ana, luis):
    coordi = crear(sesion, "coordi.prueba", ["Proyectos"], coordinador=True)
    pago = recibir(sesion, luis, ana)
    comprobar_pago(sesion, pago.id, coordi)
    assert pago.estado == "comprobado"
    assert pago.recibido_por_id == ana.id
    assert pago.validado_por_id == coordi.id and pago.fecha_validacion is not None


def test_la_misma_persona_puede_recibir_y_comprobar(sesion, mes_abierto, ana, luis):
    pago = recibir(sesion, luis, ana)
    comprobar_pago(sesion, pago.id, ana)
    assert pago.recibido_por_id == pago.validado_por_id == ana.id


def test_comprobado_no_se_deshace(sesion, mes_abierto, ana, luis):
    pago = recibir(sesion, luis, ana)
    comprobar_pago(sesion, pago.id, ana)
    with pytest.raises(ErrorFinanzas, match="no se puede deshacer"):
        deshacer_recibido(sesion, pago.id, "error", ana)


def test_comprobar_marca_pagados_a_los_huespedes(sesion, mes_abierto, ana, luis):
    agregar_huesped(sesion, JULIO, "Visita", luis.id, noches=2, mes_completo=False, quien=ana)
    pago = recibir(sesion, luis, ana, monto="260")
    assert not fila(sesion, luis).huespedes[0].pagado  # recibido todavía no basta
    comprobar_pago(sesion, pago.id, ana)
    assert fila(sesion, luis).huespedes[0].pagado


# --- Pago parcial ---


def test_pago_parcial_se_comprueba_por_lo_pagado_y_muestra_saldo(sesion, mes_abierto, ana, luis):
    pago = recibir(sesion, luis, ana, monto="100")
    comprobar_pago(sesion, pago.id, ana)
    f = fila(sesion, luis)
    assert f.pagado == Decimal("100.00")
    assert f.saldo == Decimal("100.00")
    assert f.cuota_cubierta == Decimal("100.00")


def test_parcial_cubre_primero_la_cuota(sesion, mes_abierto, ana, luis):
    agregar_huesped(sesion, JULIO, "Uno", luis.id, noches=1, mes_completo=False, quien=ana)  # Q30
    agregar_huesped(sesion, JULIO, "Dos", luis.id, noches=2, mes_completo=False, quien=ana)  # Q60
    pago = recibir(sesion, luis, ana, monto="250")  # total 290
    comprobar_pago(sesion, pago.id, ana)

    f = fila(sesion, luis)
    assert f.cuota_cubierta == Decimal("200.00")
    assert f.huespedes_cubierto == Decimal("50.00")
    assert [h.nombre_huesped for h in f.huespedes if h.pagado] == ["Uno"]
    assert f.saldo == Decimal("40.00")


# --- Deshacer ---


def test_deshacer_recibido_vuelve_a_pendiente_y_conserva_la_imagen(sesion, mes_abierto, ana, luis):
    pago = recibir(sesion, luis, ana, metodo="deposito", imagen=imagen_de_prueba())
    comprobante_id = pago.comprobante_id
    deshacer_recibido(sesion, pago.id, "Era de otra persona", ana)

    assert pago.estado == "pendiente" and pago.monto_pagado == Decimal("0.00")
    assert pago.recibido_por_id is None and pago.comprobante_id is None
    assert sesion.get(Comprobante, comprobante_id) is not None  # no se borra
    detalle = sesion.scalars(select(Bitacora.detalle).where(Bitacora.accion == "deshacer_recibido")).one()
    assert "Era de otra persona" in detalle and str(comprobante_id) in detalle


def test_deshacer_pide_motivo(sesion, mes_abierto, ana, luis):
    pago = recibir(sesion, luis, ana)
    with pytest.raises(ErrorFinanzas, match="motivo"):
        deshacer_recibido(sesion, pago.id, "", ana)


def test_no_se_anula_huesped_ya_pagado(sesion, mes_abierto, ana, luis):
    h = agregar_huesped(sesion, JULIO, "Visita", luis.id, noches=1, mes_completo=False, quien=ana)
    comprobar_pago(sesion, recibir(sesion, luis, ana, monto="230").id, ana)
    with pytest.raises(ErrorFinanzas, match="pagado"):
        anular_huesped(sesion, h.id, "error", ana)


def test_no_se_anula_huesped_si_dejaria_pagado_de_mas(sesion, mes_abierto, ana, luis):
    h = agregar_huesped(sesion, JULIO, "Visita", luis.id, noches=1, mes_completo=False, quien=ana)
    recibir(sesion, luis, ana, monto="230")
    with pytest.raises(ErrorFinanzas, match="deshaz"):
        anular_huesped(sesion, h.id, "error", ana)


# --- Huéspedes sin anfitrión ---


def test_huesped_sin_anfitrion_se_marca_pagado(sesion, mes_abierto, ana):
    h = agregar_huesped(sesion, JULIO, "Visita Directa", None, noches=None, mes_completo=True, quien=ana)
    marcar_huesped_pagado(sesion, h.id, "deposito", None, imagen_de_prueba(), ana)
    assert h.pagado and h.metodo == "deposito" and h.comprobante_id
    assert h.pagado_validado_por_id == ana.id and h.fecha_pago is not None

    resumen = resumen_mes(sesion, JULIO)
    assert resumen.total_comprobado == Decimal("350.00")
    with pytest.raises(ErrorFinanzas, match="ya estaba"):
        marcar_huesped_pagado(sesion, h.id, "efectivo", None, None, ana)


def test_huesped_con_anfitrion_se_paga_con_la_cuota(sesion, mes_abierto, ana, luis):
    h = agregar_huesped(sesion, JULIO, "Visita", luis.id, noches=1, mes_completo=False, quien=ana)
    with pytest.raises(ErrorFinanzas, match="anfitrión"):
        marcar_huesped_pagado(sesion, h.id, "efectivo", None, None, ana)


# --- Totales del mes ---


def test_totales_recibido_comprobado_y_por_cobrar(sesion, mes_abierto, ana, luis):
    comprobar_pago(sesion, recibir(sesion, ana, ana).id, ana)  # 200 comprobado
    recibir(sesion, luis, ana, monto="150")  # 150 recibido
    resumen = resumen_mes(sesion, JULIO)
    assert resumen.total == Decimal("400.00")
    assert resumen.total_recibido == Decimal("350.00")
    assert resumen.total_comprobado == Decimal("200.00")
    assert resumen.por_cobrar == Decimal("50.00")
    assert isinstance(resumen.por_cobrar, Decimal)


def test_mes_cerrado_no_acepta_pagos(sesion, mes_abierto, ana, luis):
    pago = recibir(sesion, luis, ana)
    sesion.add(CierreMes(
        mes=JULIO, saldo_anterior=Decimal("0"), ingresos=Decimal("0"), egresos=Decimal("0"),
        saldo=Decimal("0"), bancos=Decimal("0"), efectivo=Decimal("0"),
    ))
    sesion.commit()
    with pytest.raises(ErrorFinanzas, match="cerrado"):
        comprobar_pago(sesion, pago.id, ana)


def test_bitacora_de_pagos(sesion, mes_abierto, ana, luis):
    pago = recibir(sesion, luis, ana, monto="100")
    comprobar_pago(sesion, pago.id, ana)
    registros = sesion.scalars(
        select(Bitacora).where(Bitacora.accion.in_(["marcar_recibido", "comprobar_pago"])).order_by(Bitacora.id)
    ).all()
    assert [r.accion for r in registros] == ["marcar_recibido", "comprobar_pago"]
    assert "parcial" in registros[0].detalle


# --- Imágenes ---


def test_imagen_se_achica_y_se_guarda_como_jpeg():
    contenido, tipo = preparar_imagen(imagen_de_prueba(4000, 3000))
    assert tipo == "image/jpeg"
    with Image.open(BytesIO(contenido)) as guardada:
        assert max(guardada.size) == 1600
    assert len(contenido) < 500_000


@pytest.mark.parametrize("datos", [b"", b"esto no es una imagen", b"%PDF-1.4 documento"])
def test_archivo_que_no_es_imagen_se_rechaza(datos):
    with pytest.raises(ImagenInvalida):
        preparar_imagen(datos)


def test_imagen_demasiado_grande():
    with pytest.raises(ImagenInvalida, match="10 MB"):
        preparar_imagen(b"0" * (10 * 1024 * 1024 + 1))


# --- Pantalla ---


def test_flujo_completo_desde_la_pantalla(cliente, sesion, ana, luis):
    entrar(cliente, "ana.prueba")
    cliente.post(f"/finanzas/mes/{JULIO}/abrir")
    pago_id = sesion.scalars(select(Pago.id).where(Pago.integrante_id == luis.id)).one()

    respuesta = cliente.post(
        f"/finanzas/pagos/{pago_id}/recibido",
        data={"monto": "200", "metodo": "deposito", "boleta": ""},
        files={"imagen": ("boleta.png", imagen_de_prueba(800, 600), "image/png")},
    )
    assert "Pago marcado como recibido." in respuesta.text
    assert "Ver boleta" in respuesta.text

    respuesta = cliente.post(f"/finanzas/pagos/{pago_id}/comprobar")
    assert "Pago comprobado y recibo emitido." in respuesta.text
    assert "Comprobó: Persona ana.prueba" in respuesta.text

    comprobante_id = sesion.scalars(select(Pago.comprobante_id).where(Pago.id == pago_id)).one()
    imagen = cliente.get(f"/finanzas/comprobantes/{comprobante_id}")
    assert imagen.status_code == 200
    assert imagen.headers["content-type"] == "image/jpeg"
    assert "no-store" in imagen.headers["cache-control"]


def test_error_de_imagen_se_muestra(cliente, sesion, ana, luis):
    entrar(cliente, "ana.prueba")
    cliente.post(f"/finanzas/mes/{JULIO}/abrir")
    pago_id = sesion.scalars(select(Pago.id).where(Pago.integrante_id == luis.id)).one()
    respuesta = cliente.post(
        f"/finanzas/pagos/{pago_id}/recibido",
        data={"monto": "200", "metodo": "deposito"},
        files={"imagen": ("virus.exe", b"MZ no es imagen", "image/png")},
    )
    assert respuesta.status_code == 400
    assert "Solo se aceptan imágenes" in respuesta.text
    assert sesion.scalars(select(Comprobante)).all() == []


def test_otra_comision_no_ve_las_boletas(cliente, sesion, mes_abierto, ana, luis):
    pago = recibir(sesion, luis, ana, metodo="deposito", imagen=imagen_de_prueba())
    entrar(cliente, "luis.prueba")
    assert cliente.get(f"/finanzas/comprobantes/{pago.comprobante_id}").status_code == 403
    assert cliente.post(f"/finanzas/pagos/{pago.id}/comprobar").status_code == 403
    assert sesion.get(Pago, pago.id).estado == "recibido"
