"""Preparación común de las pruebas: una base de datos temporal por prueba."""

from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy.orm import Session

from app.db import crear_motor

RAIZ = Path(__file__).resolve().parent.parent


@pytest.fixture
def url_bd(tmp_path):
    """Base SQLite temporal con todas las migraciones aplicadas."""
    url = f"sqlite:///{tmp_path / 'prueba.db'}"
    configuracion = Config(str(RAIZ / "alembic.ini"))
    configuracion.set_main_option("script_location", str(RAIZ / "migrations"))
    configuracion.set_main_option("sqlalchemy.url", url)
    command.upgrade(configuracion, "head")
    return url


@pytest.fixture
def sesion(url_bd):
    """Sesión conectada a la base temporal (con claves foráneas activas)."""
    motor = crear_motor(url_bd)
    with Session(motor) as s:
        yield s
    motor.dispose()


@pytest.fixture
def cliente(url_bd):
    """Navegador de prueba conectado a la base temporal."""
    from fastapi.testclient import TestClient
    from sqlalchemy.orm import sessionmaker

    from app.db import obtener_sesion
    from app.main import app

    motor = crear_motor(url_bd)
    fabrica = sessionmaker(bind=motor, autoflush=False, expire_on_commit=False)

    def sesion_de_prueba():
        with fabrica() as s:
            yield s

    app.dependency_overrides[obtener_sesion] = sesion_de_prueba
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()
    motor.dispose()
