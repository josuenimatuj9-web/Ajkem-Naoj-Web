"""Inicio de sesión, roles y menú según comisión (S1-04, HU-01). Solo datos de ejemplo."""

from datetime import date

import pytest
from sqlalchemy import select

from app.contrasenas import asignar_a_todos, restablecer
from app.modelos import Bitacora, Comision, Integrante, Membresia, PeriodoCoordinacion
from app.permisos import calcular_acceso
from app.seguridad import cifrar

CONTRASENA = "clave-de-prueba"
INICIO = date(2026, 12, 4)


def crear(sesion, usuario, comisiones=(), coordinador=False, tecnico=False, activo=True, hasta=None):
    integrante = Integrante(
        nombre=f"Persona {usuario}",
        usuario=usuario,
        contrasena_hash=cifrar(CONTRASENA),
        es_tecnico=tecnico,
        activo=activo,
    )
    sesion.add(integrante)
    sesion.flush()
    for nombre in comisiones:
        comision = sesion.scalars(select(Comision).where(Comision.nombre == nombre)).one()
        sesion.add(Membresia(integrante=integrante, comision=comision, desde=INICIO, hasta=hasta))
    if coordinador:
        sesion.add(PeriodoCoordinacion(integrante=integrante, desde=INICIO, hasta=hasta))
    sesion.commit()
    return integrante


def entrar(cliente, usuario, contrasena=CONTRASENA):
    return cliente.post(
        "/entrar", data={"usuario": usuario, "contrasena": contrasena}, follow_redirects=False
    )


# --- Entrar y salir ---


def test_contrasena_correcta_entra(cliente, sesion):
    crear(sesion, "ana.prueba", ["Finanzas"])
    respuesta = entrar(cliente, "ana.prueba")
    assert respuesta.status_code == 303 and respuesta.headers["location"] == "/"
    assert "Hola, Persona ana.prueba" in cliente.get("/").text


def test_usuario_sin_importar_mayusculas_ni_espacios(cliente, sesion):
    crear(sesion, "ana.prueba", ["Finanzas"])
    assert entrar(cliente, "  Ana.Prueba ").status_code == 303


def test_contrasena_incorrecta_no_entra(cliente, sesion):
    crear(sesion, "ana.prueba", ["Finanzas"])
    respuesta = entrar(cliente, "ana.prueba", "otra-cosa")
    assert respuesta.status_code == 401
    assert "Usuario o contraseña incorrectos." in respuesta.text
    assert cliente.get("/", follow_redirects=False).status_code == 303


def test_usuario_que_no_existe_da_el_mismo_mensaje(cliente):
    respuesta = entrar(cliente, "nadie")
    assert respuesta.status_code == 401
    assert "Usuario o contraseña incorrectos." in respuesta.text


def test_usuario_inactivo_no_entra(cliente, sesion):
    crear(sesion, "ana.prueba", ["Finanzas"], activo=False)
    assert entrar(cliente, "ana.prueba").status_code == 401


def test_usuario_sin_contrasena_no_entra(cliente, sesion):
    sesion.add(Integrante(nombre="Sin clave", usuario="sin.clave"))
    sesion.commit()
    assert entrar(cliente, "sin.clave", "").status_code in (401, 422)


def test_desactivado_con_sesion_abierta_pierde_acceso(cliente, sesion):
    ana = crear(sesion, "ana.prueba", ["Finanzas"])
    entrar(cliente, "ana.prueba")
    ana.activo = False
    sesion.commit()
    assert cliente.get("/", follow_redirects=False).headers["location"] == "/entrar"


def test_salir_cierra_la_sesion(cliente, sesion):
    crear(sesion, "ana.prueba", ["Finanzas"])
    entrar(cliente, "ana.prueba")
    cliente.post("/salir")
    assert cliente.get("/", follow_redirects=False).status_code == 303


def test_contrasena_se_guarda_cifrada(sesion):
    sesion.add(Integrante(nombre="Nueva", usuario="nueva"))
    sesion.commit()
    asignar_a_todos(sesion, CONTRASENA)
    guardada = sesion.scalars(select(Integrante.contrasena_hash)).one()
    assert CONTRASENA not in guardada
    assert guardada.startswith("$argon2")


def test_bitacora_anota_entradas_sin_contrasena(cliente, sesion):
    crear(sesion, "ana.prueba", ["Finanzas"])
    entrar(cliente, "ana.prueba", "mala-clave")
    entrar(cliente, "ana.prueba")
    registros = sesion.scalars(select(Bitacora).order_by(Bitacora.id)).all()
    assert [r.accion for r in registros] == ["entrada_fallida", "entrada"]
    assert all("mala-clave" not in (r.detalle or "") for r in registros)


# --- Menú y permisos ---


def menu_de(cliente, usuario):
    entrar(cliente, usuario)
    texto = cliente.get("/").text
    return {c for c in ["Finanzas", "Infraestructura", "Asuntos internos", "Proyectos", "Coordinación"]
            if f">{c}</a>" in texto}


def test_integrante_ve_su_comision_y_proyectos(cliente, sesion):
    crear(sesion, "luis.prueba", ["Infraestructura"])
    assert menu_de(cliente, "luis.prueba") == {"Infraestructura", "Proyectos"}


def test_integrante_de_varias_comisiones(cliente, sesion):
    crear(sesion, "rosa.prueba", ["Infraestructura", "Finanzas"])
    assert menu_de(cliente, "rosa.prueba") == {"Finanzas", "Infraestructura", "Proyectos"}


def test_coordinador_ve_todo(cliente, sesion):
    crear(sesion, "coordi.prueba", ["Proyectos"], coordinador=True)
    assert menu_de(cliente, "coordi.prueba") == {
        "Finanzas", "Infraestructura", "Asuntos internos", "Proyectos", "Coordinación"
    }


def test_tecnico_ve_todo(cliente, sesion):
    crear(sesion, "tecnico.prueba", ["Infraestructura"], tecnico=True)
    assert "Coordinación" in menu_de(cliente, "tecnico.prueba")


def test_coordinacion_terminada_ya_no_cuenta(sesion):
    ex = crear(sesion, "ex.prueba", ["Proyectos"])
    sesion.add(PeriodoCoordinacion(integrante=ex, desde=date(2026, 1, 1), hasta=date(2026, 6, 30)))
    sesion.commit()
    acceso = calcular_acceso(sesion, ex, hoy=INICIO)
    assert not acceso.es_coordinador
    assert acceso.comisiones_visibles == ["Proyectos"]


def test_membresia_terminada_ya_no_da_acceso(sesion):
    ex = crear(sesion, "ex.prueba", ["Finanzas"], hasta=date(2026, 12, 5))
    assert calcular_acceso(sesion, ex, hoy=date(2026, 12, 5)).puede_ver_comision("Finanzas")
    assert not calcular_acceso(sesion, ex, hoy=date(2026, 12, 6)).puede_ver_comision("Finanzas")


@pytest.mark.parametrize("direccion", ["/comision/finanzas", "/coordinacion"])
def test_escribir_la_direccion_a_mano_no_da_permiso(cliente, sesion, direccion):
    crear(sesion, "luis.prueba", ["Proyectos"])
    entrar(cliente, "luis.prueba")
    respuesta = cliente.get(direccion)
    assert respuesta.status_code == 403
    assert "No tienes permiso" in respuesta.text


def test_puede_abrir_su_comision(cliente, sesion):
    crear(sesion, "ana.prueba", ["Finanzas"])
    entrar(cliente, "ana.prueba")
    assert cliente.get("/comision/finanzas").status_code == 200
    assert cliente.get("/comision/proyectos").status_code == 200


def test_comision_que_no_existe(cliente, sesion):
    crear(sesion, "ana.prueba", ["Finanzas"])
    entrar(cliente, "ana.prueba")
    assert cliente.get("/comision/cocina").status_code == 404


def test_sin_sesion_no_se_ve_ninguna_comision(cliente):
    respuesta = cliente.get("/comision/proyectos", follow_redirects=False)
    assert respuesta.headers["location"] == "/entrar"


# --- Contraseñas ---


def cambiar(cliente, actual, nueva, repetida=None):
    return cliente.post(
        "/perfil/contrasena",
        data={"actual": actual, "nueva": nueva, "repetida": repetida or nueva},
    )


def test_cambiar_contrasena_en_mi_perfil(cliente, sesion):
    crear(sesion, "ana.prueba", ["Finanzas"])
    entrar(cliente, "ana.prueba")
    assert "Tu contraseña se cambió." in cambiar(cliente, CONTRASENA, "mi-clave-nueva").text
    cliente.post("/salir")
    assert entrar(cliente, "ana.prueba", CONTRASENA).status_code == 401
    assert entrar(cliente, "ana.prueba", "mi-clave-nueva").status_code == 303


@pytest.mark.parametrize(
    "actual, nueva, repetida, mensaje",
    [
        ("equivocada", "mi-clave-nueva", None, "La contraseña actual no es correcta."),
        (CONTRASENA, "mi-clave-nueva", "otra-distinta", "no coincide"),
        (CONTRASENA, "corta", None, "al menos 8 caracteres"),
    ],
)
def test_cambio_de_contrasena_con_errores(cliente, sesion, actual, nueva, repetida, mensaje):
    crear(sesion, "ana.prueba", ["Finanzas"])
    entrar(cliente, "ana.prueba")
    respuesta = cambiar(cliente, actual, nueva, repetida)
    assert respuesta.status_code == 400
    assert mensaje in respuesta.text


def test_contrasena_inicial_no_pisa_las_ya_cambiadas(sesion):
    crear(sesion, "ya.cambio", ["Finanzas"])  # ya tiene contraseña propia
    sesion.add(Integrante(nombre="Nueva", usuario="nueva"))
    sesion.add(Integrante(nombre="Inactiva", usuario="inactiva", activo=False))
    sesion.commit()

    assert asignar_a_todos(sesion, "inicial-123") == 1
    ya = sesion.scalars(select(Integrante).where(Integrante.usuario == "ya.cambio")).one()
    from app.seguridad import verificar

    assert verificar(CONTRASENA, ya.contrasena_hash)


def test_restablecer_contrasena(cliente, sesion):
    crear(sesion, "ana.prueba", ["Finanzas"])
    assert restablecer(sesion, "ana.prueba", "nueva-clave-1")
    assert not restablecer(sesion, "nadie", "nueva-clave-1")
    assert entrar(cliente, "ana.prueba", "nueva-clave-1").status_code == 303
