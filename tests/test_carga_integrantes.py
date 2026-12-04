"""Carga inicial de integrantes y comisiones (S1-03). Solo datos de ejemplo."""

from datetime import date
from pathlib import Path

import pytest
from sqlalchemy import select

from app.carga_integrantes import (
    ErrorDeCarga,
    cargar_integrantes,
    leer_csv,
    limpiar_telefono,
    proponer_usuario,
    separar_comisiones,
)
from app.modelos import Bitacora, Comision, Integrante, Membresia, PeriodoCoordinacion

RAIZ = Path(__file__).resolve().parent.parent
EJEMPLO = RAIZ / "datos" / "integrantes.ejemplo.csv"
DESDE = date(2026, 12, 1)


def fila(nombre, comisiones, **otros):
    return {"nombre": nombre, "comisiones": comisiones, **otros}


def test_migracion_crea_las_4_comisiones(sesion):
    nombres = set(sesion.scalars(select(Comision.nombre)))
    assert nombres == {"Finanzas", "Infraestructura", "Asuntos internos", "Proyectos"}


def test_carga_el_archivo_de_ejemplo(sesion):
    resultado = cargar_integrantes(sesion, leer_csv(EJEMPLO), DESDE)

    assert resultado.creados == 3
    ana = sesion.scalars(select(Integrante).where(Integrante.usuario == "ana.perez")).one()
    assert ana.telefono == "55550001"
    assert [m.comision.nombre for m in ana.membresias] == ["Finanzas"]
    assert ana.contrasena_hash is None  # la contraseña se define en S1-04

    luis = sesion.scalars(select(Integrante).where(Integrante.usuario == "luis.toj")).one()
    assert luis.correo is None  # "Null" en la hoja = sin dato
    assert luis.es_tecnico
    assert {m.comision.nombre for m in luis.membresias} == {"Infraestructura", "Asuntos internos"}

    assert sesion.scalars(select(Integrante).where(Integrante.usuario == "rosa.muj")).one()


def test_coordinacion_no_es_comision_sino_periodo(sesion):
    cargar_integrantes(sesion, leer_csv(EJEMPLO), DESDE)
    periodos = sesion.scalars(select(PeriodoCoordinacion)).all()
    assert [p.integrante.usuario for p in periodos] == ["ana.perez"]
    assert periodos[0].desde == DESDE and periodos[0].hasta is None


def test_avisa_si_hay_menos_de_2_coordinadores(sesion):
    resultado = cargar_integrantes(sesion, leer_csv(EJEMPLO), DESDE)
    assert any("coordinador" in aviso for aviso in resultado.avisos)


def test_cargar_dos_veces_no_duplica(sesion):
    cargar_integrantes(sesion, leer_csv(EJEMPLO), DESDE)
    segundo = cargar_integrantes(sesion, leer_csv(EJEMPLO), DESDE)

    assert segundo.creados == 0 and segundo.ya_existian == 3
    assert segundo.membresias_nuevas == 0 and segundo.coordinadores_nuevos == 0
    assert len(sesion.scalars(select(Integrante)).all()) == 3
    assert len(sesion.scalars(select(Membresia)).all()) == 4
    assert len(sesion.scalars(select(PeriodoCoordinacion)).all()) == 1


def test_segunda_carga_agrega_comision_nueva(sesion):
    cargar_integrantes(sesion, [fila("Rosa Ejemplo Muj", "Proyectos")], DESDE)
    resultado = cargar_integrantes(sesion, [fila("Rosa Ejemplo Muj", "Proyectos; Finanzas")], DESDE)
    assert resultado.membresias_nuevas == 1


def test_queda_en_la_bitacora(sesion):
    cargar_integrantes(sesion, leer_csv(EJEMPLO), DESDE)
    acciones = sesion.scalars(select(Bitacora.accion)).all()
    assert acciones == ["carga_inicial"] * 3


def test_si_una_fila_falla_no_se_guarda_nada(sesion):
    filas = [
        fila("Ana Ejemplo Pérez", "Finanzas"),
        fila("Luis Ejemplo Toj", "Cocina"),
    ]
    with pytest.raises(ErrorDeCarga) as error:
        cargar_integrantes(sesion, filas, DESDE)
    assert "Cocina" in str(error.value)
    assert sesion.scalars(select(Integrante)).all() == []


def test_sin_comision_es_error(sesion):
    with pytest.raises(ErrorDeCarga):
        cargar_integrantes(sesion, [fila("Ana Ejemplo Pérez", "Coordinación")], DESDE)


def test_usuario_repetido_en_el_archivo_es_error(sesion):
    filas = [fila("Ana Ejemplo Pérez", "Finanzas"), fila("Ana Otra Pérez", "Proyectos")]
    with pytest.raises(ErrorDeCarga) as error:
        cargar_integrantes(sesion, filas, DESDE)
    assert "ana.perez" in str(error.value)


def test_comisiones_con_errores_de_escritura_comunes():
    assert separar_comisiones("Asuntos Internos y Finanzas") == ["asuntos internos", "finanzas"]
    assert separar_comisiones("Finanzas  y Coordinación") == ["finanzas", "coordinacion"]
    assert separar_comisiones("Proyectos; Infraestructura") == ["proyectos", "infraestructura"]


def test_telefono_y_usuario():
    assert limpiar_telefono("4757-4839") == "47574839"
    assert limpiar_telefono("+502 5555 0001") == "55550001"
    assert limpiar_telefono("Null") is None
    assert proponer_usuario("Ána María de León Tój") == "ana.toj"
