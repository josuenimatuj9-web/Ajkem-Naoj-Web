"""Cuadre automático, conciliación, cierre y PDF (S3-03, HU-09 y HU-10).

Incluye la prueba de aceptación del PRD: el acta de julio 2026 al centavo.
Los nombres son de ejemplo; los montos son los del acta.
"""

from decimal import Decimal

import pytest
from sqlalchemy import select

from app.atrasados import comprobar_atrasado, registrar_atrasado
from app.cuadre import cerrar_mes, cuadre_del_mes, reabrir_mes
from app.egresos import agregar_egreso, devolver_deposito, registrar_deposito
from app.finanzas_mes import (
    ErrorFinanzas,
    abrir_mes,
    agregar_huesped,
    comprobar_pago,
    fila_de,
    marcar_huesped_pagado,
    marcar_recibido,
    mes_cerrado,
)
from app.modelos import Bitacora, CierreMes, Huesped
from tests.test_login import crear, entrar

JUNIO, JULIO, AGOSTO, SEPTIEMBRE = "2026-06", "2026-07", "2026-08", "2026-09"


@pytest.fixture
def ana(sesion):
    return crear(sesion, "ana.prueba", ["Finanzas"])


def pagar(sesion, quien, integrante, monto, mes=JULIO):
    pago = fila_de(sesion, mes, integrante.id).pago
    marcar_recibido(sesion, pago.id, monto, "efectivo", None, None, quien)
    comprobar_pago(sesion, pago.id, quien)


def cerrar(sesion, quien, mes=JULIO, saldo="1000", bancos="1000", efectivo="0", nota=""):
    return cerrar_mes(sesion, mes, saldo, bancos, efectivo, nota, quien)


# --- Prueba de aceptación: acta de julio 2026 ---


@pytest.fixture
def julio_del_acta(sesion, ana):
    """Carga julio 2026 como en el acta (con nombres de ejemplo)."""
    # Quienes solo aparecen por pagos atrasados o devoluciones ya no están activos
    carla = crear(sesion, "carla.ejemplo", activo=False)
    claudia_sale = crear(sesion, "claudia.sale", activo=False)
    nombres = [
        "claudia", "candy", "chahim", "glendy", "judith", "catarina", "kilari", "lesvy",
        "lilian", "marilyn", "mishell", "silvia", "vanesa", "baltazar", "marco", "ernesto",
    ]
    p = {n: crear(sesion, f"{n}.ejemplo", ["Proyectos"]) for n in nombres}
    p["josue"] = ana  # 17 cuotas en total
    abrir_mes(sesion, JULIO, ana)

    # Huéspedes con anfitrión: Marilyn 1 noche, Ernesto 2 noches, Judith 1 noche
    for anfitrion, noches in (("marilyn", 1), ("ernesto", 2), ("judith", 1)):
        agregar_huesped(sesion, JULIO, f"Visita de {anfitrion}", p[anfitrion].id, noches, False, ana)
    # Huésped sin anfitrión, mes completo (Q350)
    directo = agregar_huesped(sesion, JULIO, "Salomón Ejemplo", None, None, True, ana)

    # Ingresos de julio: Claudia Q100 (parcial), el resto Q200 (+ sus huéspedes)
    extra = {"marilyn": 30, "ernesto": 60, "judith": 30}
    for nombre, integrante in p.items():
        monto = 100 if nombre == "claudia" else 200 + extra.get(nombre, 0)
        pagar(sesion, ana, integrante, str(monto))
    marcar_huesped_pagado(sesion, directo.id, "efectivo", None, None, ana)

    # Pagos atrasados de junio
    for persona, mora, motivo in ((p["marilyn"], False, "Reunión quincenal"), (carla, False, "Reunión quincenal"), (p["lesvy"], True, "")):
        pago = registrar_atrasado(sesion, JULIO, persona.id, JUNIO, "200", "efectivo", None, None, mora, motivo, ana)
        comprobar_atrasado(sesion, pago.id, ana)

    # Egresos
    for servicio, monto in (("energia", "1017.85"), ("agua", "414.83"), ("basura", "75.00"), ("internet", "409.75"), ("tarjeta_debito", "15.00")):
        agregar_egreso(sesion, JULIO, "servicios", servicio, "", monto, "2026-07-20", None, ana)
    agregar_egreso(sesion, JULIO, "infraestructura", None, "Materiales para reparación", "67.25", "2026-07-20", None, ana)
    agregar_egreso(sesion, JULIO, "proyectos", None, "Despedida de integrantes", "50.00", "2026-07-20", None, ana)
    # Devoluciones de depósito (pagados antes de julio, devueltos en julio)
    for persona, concepto, devuelto in ((claudia_sale, "ingreso", "100"), (claudia_sale, "llaves", "30"), (p["chahim"], "ingreso", "200"), (carla, "ingreso", "200")):
        deposito = registrar_deposito(sesion, persona.id, concepto, "200" if concepto == "ingreso" else "30", "2026-01-05", "efectivo", ana)
        devolver_deposito(sesion, deposito.id, devuelto, "2026-07-25", ana)
    return p


def test_cuadre_de_julio_al_centavo(sesion, ana, julio_del_acta):
    cuadre = cuadre_del_mes(sesion, JULIO, saldo_anterior_manual=Decimal("23263.49"))
    assert cuadre.saldo_anterior_manual  # primer cierre: saldo escrito a mano
    totales = {s.titulo: s.total for s in cuadre.ingresos}
    assert totales == {
        "Ingresos de julio": Decimal("3300.00"),
        "Pago atrasado junio sin mora": Decimal("400.00"),
        "Pago atrasado junio": Decimal("250.00"),
        "Huéspedes": Decimal("470.00"),
    }
    assert cuadre.suma_ingresos == Decimal("4420.00")
    assert cuadre.suma_total_ingresos == Decimal("27683.49")
    assert cuadre.suma_egresos == Decimal("2579.68")
    assert cuadre.saldo_actual == Decimal("25103.81")
    assert cuadre.pendientes == []

    cierre = cerrar_mes(sesion, JULIO, "23263.49", "22785.31", "2318.50", "", ana)
    assert cierre.saldo == Decimal("25103.81")
    assert cierre.bancos + cierre.efectivo == Decimal("25103.81")
    assert cierre.diferencia == Decimal("0.00")
    assert isinstance(cierre.saldo, Decimal)
    assert cierre.pdf.startswith(b"%PDF")
    assert mes_cerrado(sesion, JULIO)


def test_lineas_del_acta(sesion, ana, julio_del_acta):
    cuadre = cuadre_del_mes(sesion, JULIO, saldo_anterior_manual=Decimal("23263.49"))
    secciones = {s.titulo: s.lineas for s in cuadre.ingresos}
    assert ("Persona claudia.ejemplo", Decimal("100.00")) in secciones["Ingresos de julio"]
    assert secciones["Pago atrasado junio"] == [
        ("Persona lesvy.ejemplo", Decimal("200.00")),
        ("Persona lesvy.ejemplo (mora)", Decimal("50.00")),
    ]
    assert ("Salomón Ejemplo", Decimal("350.00")) in secciones["Huéspedes"]
    egresos = {s.titulo: s.lineas for s in cuadre.egresos}
    assert ("Persona claudia.sale (llaves)", Decimal("30.00")) in egresos["Devolución de depósito"]


# --- Saldo anterior ---


def test_el_saldo_pasa_al_mes_siguiente(sesion, ana):
    cerrar(sesion, ana, saldo="500", bancos="500")
    agosto = cuadre_del_mes(sesion, AGOSTO)
    assert agosto.saldo_anterior == Decimal("500.00") and not agosto.saldo_anterior_manual
    cierre = cerrar_mes(sesion, AGOSTO, "", "500", "0", "", ana)  # ya no pide saldo anterior
    assert cierre.saldo_anterior == Decimal("500.00")


def test_primer_cierre_pide_saldo_anterior(sesion, ana):
    with pytest.raises(ErrorFinanzas, match="primer cierre"):
        cerrar(sesion, ana, saldo="")


def test_hay_que_cerrar_el_mes_anterior(sesion, ana):
    cerrar(sesion, ana)
    assert "Primero hay que cerrar agosto" in cuadre_del_mes(sesion, SEPTIEMBRE).problema_saldo
    with pytest.raises(ErrorFinanzas, match="Primero hay que cerrar agosto"):
        cerrar(sesion, ana, mes=SEPTIEMBRE)


def test_no_se_cierra_un_mes_anterior_a_uno_cerrado(sesion, ana):
    cerrar(sesion, ana)
    with pytest.raises(ErrorFinanzas, match="julio 2026 ya está cerrado"):
        cerrar(sesion, ana, mes=JUNIO)


# --- Reglas del cierre ---


def test_no_se_cierra_con_pagos_en_recibido(sesion, ana):
    abrir_mes(sesion, JULIO, ana)
    pago = fila_de(sesion, JULIO, ana.id).pago
    marcar_recibido(sesion, pago.id, "200", "efectivo", None, None, ana)
    cuadre = cuadre_del_mes(sesion, JULIO)
    assert [p.nombre for p in cuadre.pendientes] == ["Persona ana.prueba"]
    assert cuadre.suma_ingresos == Decimal("0.00")  # lo recibido no entra
    with pytest.raises(ErrorFinanzas, match="«recibido»"):
        cerrar(sesion, ana)
    comprobar_pago(sesion, pago.id, ana)
    cierre = cerrar(sesion, ana, saldo="0", bancos="200")
    assert cierre.ingresos == Decimal("200.00")


def test_si_no_cuadra_pide_nota(sesion, ana):
    with pytest.raises(ErrorFinanzas, match="diferencia de Q50.00"):
        cerrar(sesion, ana, saldo="1000", bancos="950")
    cierre = cerrar(sesion, ana, saldo="1000", bancos="950", nota="Faltan Q50 de una comisión bancaria")
    assert cierre.diferencia == Decimal("50.00")


def test_mes_cerrado_no_acepta_cambios(sesion, ana):
    abrir_mes(sesion, JULIO, ana)
    cerrar(sesion, ana, saldo="0", bancos="0")
    with pytest.raises(ErrorFinanzas, match="cerrado"):
        agregar_egreso(sesion, JULIO, "proyectos", None, "Algo", "10", "2026-07-10", None, ana)
    with pytest.raises(ErrorFinanzas, match="cerrado"):
        agregar_huesped(sesion, JULIO, "Visita", ana.id, 1, False, ana)
    with pytest.raises(ErrorFinanzas, match="cerrado"):
        cerrar(sesion, ana, saldo="0", bancos="0")


def test_bitacora_del_cierre(sesion, ana):
    cierre = cerrar(sesion, ana)
    reabrir_mes(sesion, JULIO, "Faltó una factura", ana)
    acciones = sesion.scalars(select(Bitacora.accion).where(Bitacora.tabla == "cierres_mes", Bitacora.registro_id == cierre.id)).all()
    assert acciones == ["cerrar_mes", "reabrir_mes"]


# --- Reabrir ---


def test_reabrir_guarda_el_cierre_viejo(sesion, ana):
    primero = cerrar(sesion, ana)
    reabrir_mes(sesion, JULIO, "Faltó una factura", ana)
    assert not mes_cerrado(sesion, JULIO)
    assert primero.reabierto and primero.pdf  # no se borra
    segundo = cerrar(sesion, ana)
    assert segundo.id != primero.id
    assert len(sesion.scalars(select(CierreMes).where(CierreMes.mes == JULIO)).all()) == 2


def test_solo_se_reabre_el_ultimo_mes_cerrado(sesion, ana):
    cerrar(sesion, ana)
    cerrar_mes(sesion, AGOSTO, "", "1000", "0", "", ana)
    with pytest.raises(ErrorFinanzas, match="último mes cerrado"):
        reabrir_mes(sesion, JULIO, "Error", ana)
    with pytest.raises(ErrorFinanzas, match="motivo"):
        reabrir_mes(sesion, AGOSTO, " ", ana)


# --- Pantallas ---


def test_pantalla_del_cuadre_y_revisar(cliente, sesion, ana):
    entrar(cliente, "ana.prueba")
    texto = cliente.get(f"/finanzas/cuadre/{JULIO}").text
    assert "Cuadre de julio 2026" in texto and "primer cierre" in texto
    texto = cliente.get(f"/finanzas/cuadre/{JULIO}", params={"saldo_anterior": "100", "bancos": "60", "efectivo": "40"}).text
    assert "Cuadra al centavo" in texto
    texto = cliente.get(f"/finanzas/cuadre/{JULIO}", params={"saldo_anterior": "100", "bancos": "60", "efectivo": "30"}).text
    assert "No cuadra: diferencia de Q10.00" in texto


def test_finanzas_cierra_desde_la_pantalla(cliente, sesion, ana):
    entrar(cliente, "ana.prueba")
    respuesta = cliente.post(f"/finanzas/cuadre/{JULIO}/cerrar", data={"saldo_anterior": "100", "bancos": "100", "efectivo": "0"})
    assert "Mes cerrado." in respuesta.text
    pdf = cliente.get(f"/finanzas/cuadre/{JULIO}/pdf")
    assert pdf.headers["content-type"] == "application/pdf" and pdf.content.startswith(b"%PDF")
    # Finanzas no reabre
    respuesta = cliente.post(f"/finanzas/cuadre/{JULIO}/reabrir", data={"motivo": "Error"})
    assert "Solo un coordinador" in respuesta.text
    assert mes_cerrado(sesion, JULIO)


def test_coordinacion_reabre(cliente, sesion, ana):
    cerrar(sesion, ana)
    crear(sesion, "coordi.prueba", coordinador=True)
    entrar(cliente, "coordi.prueba")
    respuesta = cliente.post(f"/finanzas/cuadre/{JULIO}/reabrir", data={"motivo": "Faltó una factura"})
    assert "Mes reabierto." in respuesta.text
    sesion.expire_all()
    assert not mes_cerrado(sesion, JULIO)


def test_borrador_en_pdf(cliente, sesion, ana):
    entrar(cliente, "ana.prueba")
    pdf = cliente.get(f"/finanzas/cuadre/{JULIO}/pdf", params={"saldo_anterior": "100", "bancos": "100", "efectivo": "0"})
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    assert "borrador" in pdf.headers["content-disposition"]


def test_otra_comision_no_ve_el_cuadre(cliente, sesion, ana):
    crear(sesion, "luis.prueba", ["Proyectos"])
    entrar(cliente, "luis.prueba")
    assert cliente.get(f"/finanzas/cuadre/{JULIO}").status_code == 403
    assert cliente.post(f"/finanzas/cuadre/{JULIO}/cerrar", data={"bancos": "0", "efectivo": "0"}).status_code == 403


def test_avisos_flotantes(cliente, sesion, ana):
    entrar(cliente, "ana.prueba")
    assert 'id="avisos"' in cliente.get(f"/finanzas/cuadre/{JULIO}").text
