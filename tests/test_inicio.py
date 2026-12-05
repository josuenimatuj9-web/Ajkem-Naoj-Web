"""La aplicación arranca y pide iniciar sesión."""


def test_sin_sesion_manda_a_entrar(cliente):
    respuesta = cliente.get("/", follow_redirects=False)
    assert respuesta.status_code == 303
    assert respuesta.headers["location"] == "/entrar"


def test_pagina_de_entrar_responde(cliente):
    respuesta = cliente.get("/entrar")
    assert respuesta.status_code == 200
    assert "Colectivo Ajkem Na'oj" in respuesta.text
    assert 'name="contrasena"' in respuesta.text
