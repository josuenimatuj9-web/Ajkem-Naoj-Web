"""Egresos por categoría y depósitos (S3-01, HU-08). Solo datos de ejemplo,
salvo los montos del acta de julio 2026 (PRD, sección 6)."""

from decimal import Decimal
from io import BytesIO

import pytest
from PIL import Image
from sqlalchemy import select

from app.egresos import (
    agregar_egreso,
    anular_deposito,
    anular_egreso,
    depositos_del_mes,
    devolver_deposito,
    registrar_deposito,
    resumen_depositos,
    resumen_egresos,
)
from app.finanzas_mes import ErrorFinanzas
from app.modelos import Bitacora, CierreMes, Comprobante, Deposito, Egreso, Integrante
from tests.test_login import crear, entrar

JULIO = "2026-07"


@pytest.fixture
def ana(sesion):
    return crear(sesion, "ana.prueba", ["Finanzas"])


def egreso(sesion, quien, categoria="infraestructura", servicio=None, concepto="Materiales",
           monto="67.25", fecha="2026-07-15", archivo=None, mes=JULIO):
    return agregar_egreso(sesion, mes, categoria, servicio, concepto, monto, fecha, archivo, quien)


def ex_integrante(sesion, nombre, usuario):
    persona = Integrante(nombre=nombre, usuario=usuario, activo=False)
    sesion.add(persona)
    sesion.commit()
    return persona


# --- Egresos ---


def test_agregar_egreso(sesion, ana):
    e = egreso(sesion, ana)
    assert e.categoria == "infraestructura" and e.monto == Decimal("67.25")
    assert e.registrado_por_id == ana.id and e.mes == JULIO


def test_servicio_usa_el_nombre_del_acta_si_no_hay_concepto(sesion, ana):
    e = egreso(sesion, ana, categoria="servicios", servicio="tarjeta_debito", concepto="", monto="15")
    assert e.concepto == "Tarjeta de débito"


def test_servicios_pide_cual_servicio(sesion, ana):
    with pytest.raises(ErrorFinanzas, match="servicio"):
        egreso(sesion, ana, categoria="servicios", servicio="telefono")


def test_otras_categorias_piden_concepto(sesion, ana):
    with pytest.raises(ErrorFinanzas, match="concepto"):
        egreso(sesion, ana, concepto="  ")


def test_devolucion_no_se_registra_a_mano(sesion, ana):
    with pytest.raises(ErrorFinanzas, match="categoría"):
        egreso(sesion, ana, categoria="devolucion_deposito")


@pytest.mark.parametrize("monto, fecha, mensaje", [
    ("0", "2026-07-15", "mayor que cero"),
    ("abc", "2026-07-15", "números"),
    ("10", "", "fecha"),
])
def test_egreso_con_datos_invalidos(sesion, ana, monto, fecha, mensaje):
    with pytest.raises(ErrorFinanzas, match=mensaje):
        egreso(sesion, ana, monto=monto, fecha=fecha)


def test_comprobante_en_pdf_o_foto(sesion, ana):
    pdf = egreso(sesion, ana, archivo=b"%PDF-1.4 factura de prueba %%EOF")
    assert sesion.get(Comprobante, pdf.comprobante_id).tipo == "application/pdf"

    salida = BytesIO()
    Image.new("RGB", (800, 600), "white").save(salida, format="PNG")
    foto = egreso(sesion, ana, archivo=salida.getvalue())
    assert sesion.get(Comprobante, foto.comprobante_id).tipo == "image/jpeg"


def test_comprobante_que_no_es_foto_ni_pdf(sesion, ana):
    with pytest.raises(ErrorFinanzas, match="o PDF"):
        egreso(sesion, ana, archivo=b"MZ esto es un programa")


def test_anular_egreso(sesion, ana):
    e = egreso(sesion, ana)
    anular_egreso(sesion, e.id, "Se registró dos veces", ana)
    assert e.anulado and e.anulado_por_id == ana.id
    assert resumen_egresos(sesion, JULIO).total == Decimal("0.00")
    with pytest.raises(ErrorFinanzas, match="ya estaba"):
        anular_egreso(sesion, e.id, "otra vez", ana)


def test_mes_cerrado_no_acepta_egresos(sesion, ana):
    sesion.add(CierreMes(
        mes=JULIO, saldo_anterior=Decimal("0"), ingresos=Decimal("0"), egresos=Decimal("0"),
        saldo=Decimal("0"), bancos=Decimal("0"), efectivo=Decimal("0"),
    ))
    sesion.commit()
    with pytest.raises(ErrorFinanzas, match="cerrado"):
        egreso(sesion, ana)


# --- Depósitos ---


def test_deposito_cuenta_como_ingreso_del_mes_de_pago(sesion, ana):
    d = registrar_deposito(sesion, ana.id, "ingreso", "200", "2026-08-03", "efectivo", ana)
    assert d.mes == "2026-08"
    assert depositos_del_mes(sesion, "2026-08") == [d]
    assert depositos_del_mes(sesion, JULIO) == []


def test_deposito_pide_datos(sesion, ana):
    with pytest.raises(ErrorFinanzas, match="integrante"):
        registrar_deposito(sesion, 0, "ingreso", "200", "2026-07-01", "efectivo", ana)
    with pytest.raises(ErrorFinanzas, match="ingreso o de llaves"):
        registrar_deposito(sesion, ana.id, "otro", "200", "2026-07-01", "efectivo", ana)
    with pytest.raises(ErrorFinanzas, match="método"):
        registrar_deposito(sesion, ana.id, "ingreso", "200", "2026-07-01", "", ana)


def test_devolver_crea_el_egreso_en_el_mes_de_la_devolucion(sesion, ana):
    claudia = ex_integrante(sesion, "Claudia Ejemplo", "claudia.ejemplo")
    d = registrar_deposito(sesion, claudia.id, "llaves", "30", "2026-01-10", "efectivo", ana)
    e = devolver_deposito(sesion, d.id, "30", "2026-07-20", ana)

    assert d.devuelto and d.monto_devuelto == Decimal("30.00")
    assert e.mes == JULIO and e.categoria == "devolucion_deposito"
    assert e.concepto == "Claudia Ejemplo (llaves)"
    assert e.deposito_id == d.id


def test_devolver_una_parte(sesion, ana):
    d = registrar_deposito(sesion, ana.id, "ingreso", "200", "2026-01-10", "efectivo", ana)
    e = devolver_deposito(sesion, d.id, "100", "2026-07-20", ana)
    assert e.monto == Decimal("100.00") and d.monto_devuelto == Decimal("100.00")


def test_no_se_devuelve_mas_ni_dos_veces(sesion, ana):
    d = registrar_deposito(sesion, ana.id, "ingreso", "200", "2026-01-10", "efectivo", ana)
    with pytest.raises(ErrorFinanzas, match="más de lo depositado"):
        devolver_deposito(sesion, d.id, "250", "2026-07-20", ana)
    devolver_deposito(sesion, d.id, "200", "2026-07-20", ana)
    with pytest.raises(ErrorFinanzas, match="ya se devolvió"):
        devolver_deposito(sesion, d.id, "200", "2026-07-21", ana)


def test_anular_la_devolucion_deja_vigente_el_deposito(sesion, ana):
    d = registrar_deposito(sesion, ana.id, "ingreso", "200", "2026-01-10", "efectivo", ana)
    e = devolver_deposito(sesion, d.id, "200", "2026-07-20", ana)
    anular_egreso(sesion, e.id, "Todavía no se fue", ana)
    assert not d.devuelto and d.monto_devuelto is None
    assert resumen_depositos(sesion).vigentes == [d]


def test_anular_deposito(sesion, ana):
    d = registrar_deposito(sesion, ana.id, "ingreso", "200", "2026-07-10", "efectivo", ana)
    anular_deposito(sesion, d.id, "Error", ana)
    assert d.anulado
    assert depositos_del_mes(sesion, JULIO) == []
    assert resumen_depositos(sesion).total_vigente == Decimal("0.00")


def test_deposito_devuelto_no_se_anula(sesion, ana):
    d = registrar_deposito(sesion, ana.id, "ingreso", "200", "2026-01-10", "efectivo", ana)
    devolver_deposito(sesion, d.id, "200", "2026-07-20", ana)
    with pytest.raises(ErrorFinanzas, match="primero anula"):
        anular_deposito(sesion, d.id, "Error", ana)


def test_total_por_devolver(sesion, ana):
    registrar_deposito(sesion, ana.id, "ingreso", "200", "2026-07-10", "efectivo", ana)
    registrar_deposito(sesion, ana.id, "llaves", "30", "2026-07-10", "efectivo", ana)
    assert resumen_depositos(sesion).total_vigente == Decimal("230.00")


def test_bitacora_de_egresos_y_depositos(sesion, ana):
    d = registrar_deposito(sesion, ana.id, "ingreso", "200", "2026-01-10", "efectivo", ana)
    devolver_deposito(sesion, d.id, "100", "2026-07-20", ana)
    egreso(sesion, ana)
    acciones = sesion.scalars(select(Bitacora.accion).where(Bitacora.integrante_id == ana.id).order_by(Bitacora.id)).all()
    assert acciones == ["registrar_deposito", "devolver_deposito", "agregar_egreso"]


# --- Acta de julio 2026 ---


def test_egresos_del_acta_de_julio_al_centavo(sesion, ana):
    servicios = [
        ("energia", "1017.85"), ("agua", "414.83"), ("basura", "75.00"),
        ("internet", "409.75"), ("tarjeta_debito", "15.00"),
    ]
    for servicio, monto in servicios:
        egreso(sesion, ana, categoria="servicios", servicio=servicio, concepto="", monto=monto)
    egreso(sesion, ana, categoria="infraestructura", concepto="Materiales para reparación", monto="67.25")
    egreso(sesion, ana, categoria="proyectos", concepto="Despedida de integrantes", monto="50.00")

    # Devoluciones de depósito (personas de ejemplo que ya salieron)
    claudia = ex_integrante(sesion, "Claudia Ejemplo", "claudia.ejemplo")
    otra = ex_integrante(sesion, "Otra Ejemplo", "otra.ejemplo")
    tercera = ex_integrante(sesion, "Tercera Ejemplo", "tercera.ejemplo")
    for persona, concepto, deposito, devuelto in [
        (claudia, "ingreso", "200", "100"),
        (claudia, "llaves", "30", "30"),
        (otra, "ingreso", "200", "200"),
        (tercera, "ingreso", "200", "200"),
    ]:
        d = registrar_deposito(sesion, persona.id, concepto, deposito, "2026-01-05", "efectivo", ana)
        devolver_deposito(sesion, d.id, devuelto, "2026-07-25", ana)

    resumen = resumen_egresos(sesion, JULIO)
    totales = {g.clave: g.total for g in resumen.grupos}
    assert totales == {
        "servicios": Decimal("1932.43"),
        "infraestructura": Decimal("67.25"),
        "proyectos": Decimal("50.00"),
        "devolucion_deposito": Decimal("530.00"),
    }
    assert resumen.total == Decimal("2579.68")
    assert isinstance(resumen.total, Decimal)
    # Servicios en el mismo orden que el acta
    assert [e.concepto for e in resumen.grupos[0].egresos] == [
        "Energía eléctrica", "Agua potable", "Basura", "Internet", "Tarjeta de débito",
    ]


# --- Pantallas ---


def test_pestanas_y_pantalla_de_egresos(cliente, sesion, ana):
    entrar(cliente, "ana.prueba")
    texto = cliente.get(f"/finanzas/egresos/{JULIO}").text
    assert "Egresos de julio 2026" in texto
    assert 'href="/finanzas/depositos"' in texto
    assert "Suma de egresos" in texto


def test_agregar_egreso_desde_la_pantalla(cliente, sesion, ana):
    entrar(cliente, "ana.prueba")
    respuesta = cliente.post(
        f"/finanzas/egresos/{JULIO}/nuevo",
        data={"categoria": "servicios", "servicio": "agua", "concepto": "", "monto": "414.83", "fecha": "2026-07-10"},
        files={"imagen": ("factura.pdf", b"%PDF-1.4 prueba", "application/pdf")},
    )
    assert "Egreso agregado." in respuesta.text
    assert "Agua potable" in respuesta.text and "Q414.83" in respuesta.text
    assert "Ver comprobante" in respuesta.text


def test_error_en_egreso_se_muestra(cliente, sesion, ana):
    entrar(cliente, "ana.prueba")
    respuesta = cliente.post(
        f"/finanzas/egresos/{JULIO}/nuevo",
        data={"categoria": "proyectos", "concepto": "", "monto": "10", "fecha": "2026-07-10"},
    )
    assert respuesta.status_code == 400 and "concepto" in respuesta.text


def test_depositos_desde_la_pantalla(cliente, sesion, ana):
    entrar(cliente, "ana.prueba")
    respuesta = cliente.post(
        "/finanzas/depositos/nuevo",
        data={"integrante_id": str(ana.id), "concepto": "ingreso", "monto": "200", "fecha": "2026-07-01", "metodo": "efectivo"},
    )
    assert "Depósito registrado." in respuesta.text
    deposito_id = sesion.scalars(select(Deposito.id)).one()
    respuesta = cliente.post(f"/finanzas/depositos/{deposito_id}/devolver", data={"monto": "200", "fecha": "2026-07-30"})
    assert "Depósito devuelto." in respuesta.text
    texto = cliente.get(f"/finanzas/egresos/{JULIO}").text
    assert "Persona ana.prueba" in texto  # el egreso de devolución


def test_otra_comision_no_entra(cliente, sesion, ana):
    crear(sesion, "luis.prueba", ["Proyectos"])
    entrar(cliente, "luis.prueba")
    assert cliente.get(f"/finanzas/egresos/{JULIO}").status_code == 403
    assert cliente.get("/finanzas/depositos").status_code == 403
    assert cliente.post(f"/finanzas/egresos/{JULIO}/nuevo", data={"categoria": "proyectos"}).status_code == 403
    assert sesion.scalars(select(Egreso)).all() == []
