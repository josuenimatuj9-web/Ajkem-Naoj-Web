"""Pantalla del mes de Finanzas (S2-01, HU-04). Solo datos de ejemplo."""

from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.finanzas_mes import (
    ErrorFinanzas,
    abrir_mes,
    agregar_huesped,
    ajustar_cuota,
    anular_huesped,
    leer_monto,
    mover_mes,
    nombre_mes,
    resumen_mes,
    tarifa_vigente,
)
from app.modelos import Bitacora, CierreMes, Huesped, Integrante, Pago, Tarifa
from tests.test_login import crear, entrar

JULIO = "2026-07"


@pytest.fixture
def ana(sesion):
    return crear(sesion, "ana.prueba", ["Finanzas"])


@pytest.fixture
def luis(sesion):
    return crear(sesion, "luis.prueba", ["Proyectos"])


def fila(resumen, integrante):
    return next(f for f in resumen.filas if f.integrante.id == integrante.id)


# --- Tarifas ---


def test_tarifas_de_julio_2026(sesion):
    assert tarifa_vigente(sesion, "cuota", JULIO) == Decimal("200.00")
    assert tarifa_vigente(sesion, "huesped", JULIO) == Decimal("30.00")
    assert tarifa_vigente(sesion, "huesped_mes", JULIO) == Decimal("350.00")
    assert tarifa_vigente(sesion, "mora", JULIO) == Decimal("50.00")
    assert isinstance(tarifa_vigente(sesion, "cuota", JULIO), Decimal)


def test_no_hay_tarifa_antes_de_julio(sesion):
    with pytest.raises(ErrorFinanzas):
        tarifa_vigente(sesion, "cuota", "2026-06")


def test_tarifa_nueva_no_cambia_meses_anteriores(sesion):
    sesion.add(Tarifa(tipo="cuota", monto=Decimal("250.00"), vigente_desde="2027-01"))
    sesion.commit()
    assert tarifa_vigente(sesion, "cuota", "2026-12") == Decimal("200.00")
    assert tarifa_vigente(sesion, "cuota", "2027-01") == Decimal("250.00")
    assert tarifa_vigente(sesion, "cuota", "2027-05") == Decimal("250.00")


# --- Abrir el mes ---


def test_abrir_mes_crea_una_cuota_por_integrante_activo(sesion, ana, luis):
    sesion.add(Integrante(nombre="Inactiva", usuario="inactiva", activo=False))
    sesion.commit()

    assert abrir_mes(sesion, JULIO, ana) == 2
    pagos = sesion.scalars(select(Pago)).all()
    assert {p.integrante_id for p in pagos} == {ana.id, luis.id}
    assert all(p.monto_esperado == Decimal("200.00") and p.estado == "pendiente" for p in pagos)


def test_abrir_mes_dos_veces_no_duplica(sesion, ana, luis):
    abrir_mes(sesion, JULIO, ana)
    assert abrir_mes(sesion, JULIO, ana) == 0
    assert len(sesion.scalars(select(Pago)).all()) == 2


def test_abrir_de_nuevo_agrega_solo_al_integrante_nuevo(sesion, ana):
    abrir_mes(sesion, JULIO, ana)
    crear(sesion, "nueva.prueba", ["Proyectos"])
    assert resumen_mes(sesion, JULIO).activos_sin_pago == 1
    assert abrir_mes(sesion, JULIO, ana) == 1


# --- Huéspedes y total ---


def test_total_es_cuota_mas_huespedes(sesion, ana, luis):
    abrir_mes(sesion, JULIO, ana)
    agregar_huesped(sesion, JULIO, "Visita Uno", luis.id, noches=3, mes_completo=False, quien=ana)
    agregar_huesped(sesion, JULIO, "Visita Dos", luis.id, noches=1, mes_completo=False, quien=ana)

    resumen = resumen_mes(sesion, JULIO)
    f = fila(resumen, luis)
    assert f.noches == 4
    assert f.total_huespedes == Decimal("120.00")
    assert f.total == Decimal("320.00")
    assert fila(resumen, ana).total == Decimal("200.00")
    assert resumen.total == Decimal("520.00")
    assert isinstance(resumen.total, Decimal)


def test_huesped_mes_completo_cuesta_350(sesion, ana):
    abrir_mes(sesion, JULIO, ana)
    h = agregar_huesped(sesion, JULIO, "Visita Larga", ana.id, noches=None, mes_completo=True, quien=ana)
    assert h.monto == Decimal("350.00") and h.noches is None


def test_huesped_sin_anfitrion(sesion, ana):
    abrir_mes(sesion, JULIO, ana)
    agregar_huesped(sesion, JULIO, "Visita Directa", None, noches=None, mes_completo=True, quien=ana)
    resumen = resumen_mes(sesion, JULIO)
    assert [h.nombre_huesped for h in resumen.sin_anfitrion] == ["Visita Directa"]
    assert resumen.total_huespedes == Decimal("350.00")
    assert resumen.total == Decimal("550.00")


@pytest.mark.parametrize("nombre, noches, mensaje", [
    ("", 2, "nombre"),
    ("Visita", None, "noches"),
    ("Visita", 0, "noches"),
    ("Visita", 40, "31"),
])
def test_huesped_con_datos_incompletos(sesion, ana, nombre, noches, mensaje):
    abrir_mes(sesion, JULIO, ana)
    with pytest.raises(ErrorFinanzas, match=mensaje):
        agregar_huesped(sesion, JULIO, nombre, ana.id, noches=noches, mes_completo=False, quien=ana)


def test_huesped_anulado_no_suma_pero_se_conserva(sesion, ana):
    abrir_mes(sesion, JULIO, ana)
    h = agregar_huesped(sesion, JULIO, "Repetido", ana.id, noches=2, mes_completo=False, quien=ana)
    anular_huesped(sesion, h.id, "Se registró dos veces", ana)

    f = fila(resumen_mes(sesion, JULIO), ana)
    assert f.total == Decimal("200.00")
    assert [x.nombre_huesped for x in f.huespedes] == ["Repetido"]  # sigue visible
    assert sesion.get(Huesped, h.id).motivo_anulacion == "Se registró dos veces"


def test_anular_pide_motivo(sesion, ana):
    abrir_mes(sesion, JULIO, ana)
    h = agregar_huesped(sesion, JULIO, "Visita", ana.id, noches=2, mes_completo=False, quien=ana)
    with pytest.raises(ErrorFinanzas, match="motivo"):
        anular_huesped(sesion, h.id, "  ", ana)


# --- Cuota distinta ---


def test_cuota_de_la_mitad_con_motivo(sesion, ana, luis):
    abrir_mes(sesion, JULIO, ana)
    pago = fila(resumen_mes(sesion, JULIO), luis).pago
    ajustar_cuota(sesion, pago.id, "100", "Entró a mitad de mes", ana)

    f = fila(resumen_mes(sesion, JULIO), luis)
    assert f.pago.monto_esperado == Decimal("100.00")
    assert f.pago.nota == "Entró a mitad de mes"
    assert f.total == Decimal("100.00")


def test_cuota_distinta_pide_motivo(sesion, ana):
    abrir_mes(sesion, JULIO, ana)
    pago = fila(resumen_mes(sesion, JULIO), ana).pago
    with pytest.raises(ErrorFinanzas, match="motivo"):
        ajustar_cuota(sesion, pago.id, "100", "", ana)


def test_cuota_igual_a_la_actual_se_rechaza(sesion, ana):
    abrir_mes(sesion, JULIO, ana)
    pago = fila(resumen_mes(sesion, JULIO), ana).pago
    with pytest.raises(ErrorFinanzas, match="La cuota nueva es igual a la actual."):
        ajustar_cuota(sesion, pago.id, "200.00", "100", ana)
    assert sesion.scalars(select(Bitacora).where(Bitacora.accion == "ajustar_cuota")).all() == []


def test_cuota_no_se_cambia_si_ya_se_recibio(sesion, ana):
    abrir_mes(sesion, JULIO, ana)
    pago = fila(resumen_mes(sesion, JULIO), ana).pago
    pago.estado = "recibido"
    sesion.commit()
    with pytest.raises(ErrorFinanzas, match="pendiente"):
        ajustar_cuota(sesion, pago.id, "100", "Permiso especial", ana)


@pytest.mark.parametrize("texto, esperado", [
    ("100", Decimal("100.00")),
    ("100.5", Decimal("100.50")),
    ("Q 1,200.00", Decimal("1200.00")),
])
def test_leer_monto(texto, esperado):
    assert leer_monto(texto) == esperado


@pytest.mark.parametrize("texto", ["cien", "-5", "10.123", "NaN", ""])
def test_leer_monto_invalido(texto):
    with pytest.raises(ErrorFinanzas):
        leer_monto(texto)


# --- Mes cerrado y bitácora ---


def test_mes_cerrado_no_acepta_cambios(sesion, ana):
    abrir_mes(sesion, JULIO, ana)
    pago = fila(resumen_mes(sesion, JULIO), ana).pago
    sesion.add(CierreMes(
        mes=JULIO, saldo_anterior=Decimal("0"), ingresos=Decimal("0"), egresos=Decimal("0"),
        saldo=Decimal("0"), bancos=Decimal("0"), efectivo=Decimal("0"),
    ))
    sesion.commit()

    with pytest.raises(ErrorFinanzas, match="cerrado"):
        abrir_mes(sesion, JULIO, ana)
    with pytest.raises(ErrorFinanzas, match="cerrado"):
        agregar_huesped(sesion, JULIO, "Visita", ana.id, noches=1, mes_completo=False, quien=ana)
    with pytest.raises(ErrorFinanzas, match="cerrado"):
        ajustar_cuota(sesion, pago.id, "100", "Permiso", ana)


def test_bitacora_registra_quien_hizo_cada_cambio(sesion, ana):
    abrir_mes(sesion, JULIO, ana)
    h = agregar_huesped(sesion, JULIO, "Visita", ana.id, noches=1, mes_completo=False, quien=ana)
    anular_huesped(sesion, h.id, "Error", ana)
    acciones = sesion.scalars(select(Bitacora.accion).where(Bitacora.integrante_id == ana.id)).all()
    assert acciones == ["abrir_mes", "agregar_huesped", "anular_huesped"]


# --- Meses ---


def test_mover_y_nombrar_meses():
    assert mover_mes("2026-12", 1) == "2027-01"
    assert mover_mes("2026-01", -1) == "2025-12"
    assert nombre_mes("2026-07") == "julio 2026"


# --- Pantalla ---


def test_finanzas_ve_la_pantalla_y_abre_el_mes(cliente, sesion, ana):
    entrar(cliente, "ana.prueba")
    pagina = cliente.get(f"/finanzas/mes/{JULIO}")
    assert pagina.status_code == 200 and "Abrir el mes" in pagina.text

    respuesta = cliente.post(f"/finanzas/mes/{JULIO}/abrir")
    assert respuesta.status_code == 200
    assert "Mes abierto" in respuesta.text
    assert "Persona ana.prueba" in respuesta.text
    assert "Q200.00" in respuesta.text


def test_agregar_huesped_desde_la_pantalla(cliente, sesion, ana):
    entrar(cliente, "ana.prueba")
    cliente.post(f"/finanzas/mes/{JULIO}/abrir")
    respuesta = cliente.post(
        f"/finanzas/mes/{JULIO}/huespedes",
        data={"nombre": "Visita Uno", "anfitrion_id": str(ana.id), "noches": "2"},
    )
    assert "Huésped agregado." in respuesta.text
    assert "Q260.00" in respuesta.text  # 200 + 2 × 30


def test_error_se_muestra_en_la_pantalla(cliente, sesion, ana):
    entrar(cliente, "ana.prueba")
    cliente.post(f"/finanzas/mes/{JULIO}/abrir")
    respuesta = cliente.post(
        f"/finanzas/mes/{JULIO}/huespedes", data={"nombre": "Visita", "anfitrion_id": str(ana.id)}
    )
    assert respuesta.status_code == 400
    assert "cuántas noches" in respuesta.text
    # Con HTMX se responde 200 para que el mensaje sí se muestre
    respuesta = cliente.post(
        f"/finanzas/mes/{JULIO}/huespedes",
        data={"nombre": "Visita", "anfitrion_id": str(ana.id)},
        headers={"HX-Request": "true"},
    )
    assert respuesta.status_code == 200 and "cuántas noches" in respuesta.text


def test_menu_lleva_a_la_pantalla_del_mes(cliente, sesion, ana):
    entrar(cliente, "ana.prueba")
    assert 'href="/finanzas"' in cliente.get("/").text
    respuesta = cliente.get("/finanzas", follow_redirects=False)
    assert respuesta.headers["location"].startswith("/finanzas/mes/")


def test_otra_comision_no_entra_a_finanzas(cliente, sesion, luis):
    entrar(cliente, "luis.prueba")
    assert cliente.get(f"/finanzas/mes/{JULIO}").status_code == 403
    assert cliente.post(f"/finanzas/mes/{JULIO}/abrir").status_code == 403
    assert sesion.scalars(select(Pago)).all() == []


def test_coordinacion_si_entra_a_finanzas(cliente, sesion):
    crear(sesion, "coordi.prueba", ["Proyectos"], coordinador=True)
    entrar(cliente, "coordi.prueba")
    assert cliente.get(f"/finanzas/mes/{JULIO}").status_code == 200


def test_mes_con_formato_invalido(cliente, sesion, ana):
    entrar(cliente, "ana.prueba")
    assert cliente.get("/finanzas/mes/2026-13").status_code == 404
    assert cliente.get("/finanzas/mes/julio").status_code == 404
