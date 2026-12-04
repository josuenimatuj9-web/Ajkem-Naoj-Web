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
