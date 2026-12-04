"""La aplicación arranca y muestra la página de inicio."""

from fastapi.testclient import TestClient

from app.main import app


def test_pagina_de_inicio_responde():
    cliente = TestClient(app)
    respuesta = cliente.get("/")
    assert respuesta.status_code == 200
    assert "Colectivo Ajkem Na'oj" in respuesta.text
