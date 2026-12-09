"""Panel de coordinación (S4-01, HU-02, HU-03 y HU-11). Solo datos de ejemplo."""

from datetime import date, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.coordinacion import (
    ErrorCoordinacion,
    asignar_comision,
    buscar_bitacora,
    coordinadores_actuales,
    crear_integrante,
    desactivar,
    editar_integrante,
    fin_previsto,
    nueva_tarifa,
    quitar_comision,
    reactivar,
    relevar,
    restablecer_contrasena,
    toca_relevo,
)
from app.egresos import registrar_deposito
from app.finanzas_mes import abrir_mes, mes_actual, mover_mes, resumen_mes, tarifa_vigente
from app.modelos import Bitacora, Comision, Integrante, Membresia, PeriodoCoordinacion
from app.seguridad import verificar
from tests.test_login import INICIO, crear, entrar

COMUN = "contrasena-comun"
HOY = date.today()


def comision(sesion, nombre):
    return sesion.scalars(select(Comision).where(Comision.nombre == nombre)).one()


@pytest.fixture
def coordis(sesion):
    """Dos coordinadores en funciones (como la coordinación real)."""
    return [crear(sesion, u, ["Finanzas"], coordinador=True) for u in ("coordi.uno", "coordi.dos")]


def nuevo(sesion, quien, usuario="nuevo.ejemplo", comisiones=("Proyectos",), contrasena=COMUN, telefono="4757 4839"):
    ids = [comision(sesion, c).id for c in comisiones]
    return crear_integrante(sesion, "Nuevo Ejemplo", usuario, telefono, "Agronomía", "", ids, contrasena, quien)


# --- Integrantes ---


def test_crear_integrante(sesion, coordis):
    i = nuevo(sesion, coordis[0])
    assert i.activo and i.telefono == "47574839" and i.fecha_ingreso == HOY
    assert verificar(COMUN, i.contrasena_hash)
    assert [m.comision.nombre for m in i.membresias] == ["Proyectos"]


@pytest.mark.parametrize("usuario, comisiones, contrasena, mensaje", [
    ("Con Espacio", ("Proyectos",), COMUN, "El usuario debe"),
    ("coordi.uno", ("Proyectos",), COMUN, "Ya existe"),
    ("otro.ejemplo", (), COMUN, "al menos una comisión"),
    ("otro.ejemplo", ("Proyectos",), "corta", "al menos 8"),
])
def test_crear_con_datos_invalidos(sesion, coordis, usuario, comisiones, contrasena, mensaje):
    with pytest.raises(ErrorCoordinacion, match=mensaje):
        nuevo(sesion, coordis[0], usuario=usuario, comisiones=comisiones, contrasena=contrasena)


def test_telefono_invalido(sesion, coordis):
    with pytest.raises(ErrorCoordinacion, match="8 dígitos"):
        nuevo(sesion, coordis[0], telefono="123")


def test_editar(sesion, coordis):
    i = nuevo(sesion, coordis[0])
    editar_integrante(sesion, i.id, "Nuevo Ejemplo López", "", "Agronomía", "", coordis[0])
    assert i.nombre == "Nuevo Ejemplo López" and i.telefono is None
    with pytest.raises(ErrorCoordinacion, match="No hay cambios"):
        editar_integrante(sesion, i.id, "Nuevo Ejemplo López", "", "Agronomía", "", coordis[0])


def test_asignar_y_quitar_comision_sin_borrar(sesion, coordis):
    i = nuevo(sesion, coordis[0])
    m = asignar_comision(sesion, i.id, comision(sesion, "Finanzas").id, coordis[0])
    with pytest.raises(ErrorCoordinacion, match="ya está en Finanzas"):
        asignar_comision(sesion, i.id, comision(sesion, "Finanzas").id, coordis[0])
    quitar_comision(sesion, m.id, coordis[0])
    assert m.hasta == HOY - timedelta(days=1)  # queda en su historial
    assert len(sesion.scalars(select(Membresia).where(Membresia.integrante_id == i.id)).all()) == 2


def test_no_se_quita_la_ultima_comision(sesion, coordis):
    i = nuevo(sesion, coordis[0])
    with pytest.raises(ErrorCoordinacion, match="Norma 2"):
        quitar_comision(sesion, i.membresias[0].id, coordis[0])


def test_desactivar_y_reactivar(sesion, coordis):
    i = nuevo(sesion, coordis[0])
    registrar_deposito(sesion, i.id, "ingreso", "200", HOY.isoformat(), "efectivo", coordis[0])
    pendiente = desactivar(sesion, i.id, "Se retiró", coordis[0])
    assert not i.activo and pendiente == Decimal("200.00")
    reactivar(sesion, i.id, coordis[0])
    assert i.activo


def test_desactivado_no_entra_ni_recibe_cuota(cliente, sesion, coordis):
    i = nuevo(sesion, coordis[0])
    desactivar(sesion, i.id, "Se retiró", coordis[0])
    assert entrar(cliente, "nuevo.ejemplo", COMUN).status_code != 303
    abrir_mes(sesion, mover_mes(mes_actual(), 1), coordis[0])
    filas = resumen_mes(sesion, mover_mes(mes_actual(), 1)).filas
    assert i.id not in {f.integrante.id for f in filas}


def test_no_se_desactiva_a_un_coordinador(sesion, coordis):
    with pytest.raises(ErrorCoordinacion, match="primero haz el relevo"):
        desactivar(sesion, coordis[1].id, "Se retiró", coordis[0])


def test_desactivar_pide_motivo(sesion, coordis):
    i = nuevo(sesion, coordis[0])
    with pytest.raises(ErrorCoordinacion, match="motivo"):
        desactivar(sesion, i.id, " ", coordis[0])


def test_restablecer_contrasena(sesion, coordis):
    i = nuevo(sesion, coordis[0])
    restablecer_contrasena(sesion, i.id, "otra-comun-2027", coordis[0])
    assert verificar("otra-comun-2027", i.contrasena_hash)


def test_coordinador_no_cambia_la_del_tecnico(sesion, coordis):
    tecnico = crear(sesion, "tecnico.prueba", ["Proyectos"], tecnico=True)
    with pytest.raises(ErrorCoordinacion, match="solo la cambia el técnico"):
        restablecer_contrasena(sesion, tecnico.id, "nueva-clave-123", coordis[0])
    restablecer_contrasena(sesion, tecnico.id, "nueva-clave-123", tecnico)


# --- Relevo ---


def test_relevo_de_los_dos(sesion, coordis):
    entrantes = [nuevo(sesion, coordis[0], usuario=u) for u in ("entra.uno", "entra.dos")]
    relevar(sesion, [c.id for c in coordis], [e.id for e in entrantes], HOY.isoformat(), coordis[0])
    actuales = {p.integrante_id for p in coordinadores_actuales(sesion)}
    assert actuales == {e.id for e in entrantes}
    # Los salientes siguen en su comisión
    assert all(m.hasta is None for c in coordis for m in c.membresias)
    salientes = sesion.scalars(select(PeriodoCoordinacion).where(PeriodoCoordinacion.integrante_id.in_([c.id for c in coordis]))).all()
    assert all(p.hasta == HOY - timedelta(days=1) for p in salientes)


def test_relevo_de_uno_por_retiro(sesion, coordis):
    entra = nuevo(sesion, coordis[0], usuario="entra.uno")
    relevar(sesion, [coordis[1].id], [entra.id], "", coordis[0])
    assert {p.integrante_id for p in coordinadores_actuales(sesion)} == {coordis[0].id, entra.id}
    desactivar(sesion, coordis[1].id, "Se retiró", coordis[0])  # ya se puede


@pytest.mark.parametrize("caso, mensaje", [
    ("sin_salientes", "Marca a quién"),
    ("faltan_entrantes", "Elige 2 entrante"),
    ("entrante_es_coordinador", "Solo se puede reemplazar|ya es coordinador|Elige"),
    ("fecha_futura", "hoy o una fecha pasada"),
])
def test_relevo_invalido(sesion, coordis, caso, mensaje):
    e1 = nuevo(sesion, coordis[0], usuario="entra.uno")
    e2 = nuevo(sesion, coordis[0], usuario="entra.dos")
    salientes, entrantes, inicio = [c.id for c in coordis], [e1.id, e2.id], ""
    if caso == "sin_salientes":
        salientes = []
    elif caso == "faltan_entrantes":
        entrantes = [e1.id]
    elif caso == "entrante_es_coordinador":
        salientes, entrantes = [coordis[0].id], [coordis[1].id]
    elif caso == "fecha_futura":
        inicio = (HOY + timedelta(days=3)).isoformat()
    with pytest.raises(ErrorCoordinacion, match=mensaje):
        relevar(sesion, salientes, entrantes, inicio, coordis[0])
    assert len(coordinadores_actuales(sesion)) == 2


def test_entrante_desactivado_no_vale(sesion, coordis):
    e = nuevo(sesion, coordis[0], usuario="entra.uno")
    desactivar(sesion, e.id, "Se retiró", coordis[0])
    with pytest.raises(ErrorCoordinacion, match="activos"):
        relevar(sesion, [coordis[0].id], [e.id], "", coordis[0])


def test_fin_previsto_y_aviso(sesion, coordis):
    periodo = coordinadores_actuales(sesion)[0]
    assert periodo.desde == INICIO and fin_previsto(periodo) == date(2027, 6, 4)
    assert toca_relevo([periodo], date(2027, 5, 1)) is None
    assert toca_relevo([periodo], date(2027, 5, 25)) == date(2027, 6, 4)
    agosto = PeriodoCoordinacion(integrante_id=coordis[0].id, desde=date(2026, 8, 31))
    assert fin_previsto(agosto) == date(2027, 2, 28)  # febrero no tiene 31


# --- Tarifas ---


def test_nueva_tarifa_desde_un_mes_sin_abrir(sesion, coordis):
    siguiente = mover_mes(mes_actual(), 1)
    nueva_tarifa(sesion, "cuota", "250", siguiente, coordis[0])
    assert tarifa_vigente(sesion, "cuota", siguiente) == Decimal("250.00")
    assert tarifa_vigente(sesion, "cuota", mes_actual()) == Decimal("200.00")
    # Corregir el monto antes de abrir ese mes
    nueva_tarifa(sesion, "cuota", "225", siguiente, coordis[0])
    assert tarifa_vigente(sesion, "cuota", siguiente) == Decimal("225.00")


def test_tarifa_no_cambia_un_mes_abierto(sesion, coordis):
    abrir_mes(sesion, mes_actual(), coordis[0])
    with pytest.raises(ErrorCoordinacion, match="ya está abierto"):
        nueva_tarifa(sesion, "cuota", "250", mes_actual(), coordis[0])
    with pytest.raises(ErrorCoordinacion, match="mayor que cero"):
        nueva_tarifa(sesion, "mora", "0", mover_mes(mes_actual(), 1), coordis[0])


# --- Bitácora ---


def test_bitacora_con_filtros(sesion, coordis):
    nuevo(sesion, coordis[0])
    nueva_tarifa(sesion, "mora", "60", mover_mes(mes_actual(), 1), coordis[0])
    todo = buscar_bitacora(sesion)
    assert [r.accion for r in todo.registros][:2] == ["cambiar_tarifa", "crear_integrante"]
    assert buscar_bitacora(sesion, accion="cambiar_tarifa").total == 1
    assert buscar_bitacora(sesion, mes=mes_actual()).total == todo.total
    assert buscar_bitacora(sesion, mes="2020-01").total == 0


def test_bitacora_por_paginas(sesion, coordis):
    sesion.add_all([Bitacora(accion="entrada", tabla="integrantes", registro_id=1) for _ in range(120)])
    sesion.commit()
    pagina = buscar_bitacora(sesion, pagina=3)
    assert pagina.paginas == 3 and len(pagina.registros) == 20


# --- Pantallas y permisos ---


def test_pantallas_del_panel(cliente, sesion, coordis):
    entrar(cliente, "coordi.uno")
    assert "Agregar integrante" in cliente.get("/coordinacion/integrantes").text
    texto = cliente.get("/coordinacion/relevo").text
    assert "Coordinadores en funciones" in texto and "04/06/2027" in texto
    assert "Cuota mensual" in cliente.get("/coordinacion/tarifas").text
    assert "Bitácora" in cliente.get("/coordinacion/bitacora", params={"accion": "entrada", "pagina": 1}).text
    assert cliente.get("/coordinacion", follow_redirects=False).headers["location"] == "/coordinacion/integrantes"


def test_crear_desde_la_pantalla(cliente, sesion, coordis):
    entrar(cliente, "coordi.uno")
    respuesta = cliente.post("/coordinacion/integrantes/nuevo", data={
        "nombre": "Nueva Ejemplo", "usuario": "nueva.ejemplo", "telefono": "", "carrera": "",
        "fecha_ingreso": "", "comisiones": [str(comision(sesion, "Proyectos").id), str(comision(sesion, "Finanzas").id)],
        "contrasena": COMUN,
    })
    assert "Integrante creado." in respuesta.text
    nueva = sesion.scalars(select(Integrante).where(Integrante.usuario == "nueva.ejemplo")).one()
    assert len(nueva.membresias) == 2
    cliente.post("/salir")
    assert entrar(cliente, "nueva.ejemplo", COMUN).status_code == 303


def test_desactivar_avisa_deposito(cliente, sesion, coordis):
    i = nuevo(sesion, coordis[0])
    registrar_deposito(sesion, i.id, "llaves", "30", HOY.isoformat(), "efectivo", coordis[0])
    entrar(cliente, "coordi.uno")
    respuesta = cliente.post(f"/coordinacion/integrantes/{i.id}/desactivar", data={"motivo": "Se retiró"})
    assert "depósito sin devolver de Q30.00" in respuesta.text


def test_relevo_desde_la_pantalla(cliente, sesion, coordis):
    entra = nuevo(sesion, coordis[0], usuario="entra.uno")
    entrar(cliente, "coordi.uno")
    respuesta = cliente.post("/coordinacion/relevo", data={"salientes": [str(coordis[1].id)], "entrantes": [str(entra.id), ""], "inicio": HOY.isoformat()})
    assert "Relevo registrado." in respuesta.text
    # El entrante ya ve el panel; el saliente ya no
    cliente.post("/salir")
    entrar(cliente, "entra.uno", COMUN)
    assert cliente.get("/coordinacion/integrantes").status_code == 200
    cliente.post("/salir")
    entrar(cliente, "coordi.dos")
    assert cliente.get("/coordinacion/integrantes").status_code == 403


def test_finanzas_no_entra_al_panel(cliente, sesion, coordis):
    crear(sesion, "ana.prueba", ["Finanzas"])
    entrar(cliente, "ana.prueba")
    for direccion in ("/coordinacion/integrantes", "/coordinacion/relevo", "/coordinacion/tarifas", "/coordinacion/bitacora"):
        assert cliente.get(direccion).status_code == 403
    assert cliente.post("/coordinacion/tarifas", data={"tipo": "cuota", "monto": "1", "desde": "2030-01"}).status_code == 403


def test_tecnico_entra_al_panel(cliente, sesion, coordis):
    crear(sesion, "tecnico.prueba", ["Proyectos"], tecnico=True)
    entrar(cliente, "tecnico.prueba")
    assert cliente.get("/coordinacion/integrantes").status_code == 200
