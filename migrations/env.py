"""Configuración de Alembic: usa la misma base de datos y modelos que la aplicación."""

from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine

import app.modelos  # noqa: F401  (registra todas las tablas en Base.metadata)
from app.config import DATABASE_URL
from app.db import Base

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name, disable_existing_loggers=False)

target_metadata = Base.metadata

# Las pruebas pueden indicar otra base de datos; si no, se usa la del .env
URL = config.get_main_option("sqlalchemy.url") or DATABASE_URL


def run_migrations_offline() -> None:
    """Genera el SQL sin conectarse a la base de datos."""
    context.configure(
        url=URL,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        render_as_batch=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Aplica las migraciones conectándose a la base de datos."""
    # Sin activar claves foráneas: en SQLite, modificar una tabla implica
    # recrearla, y con las claves activas eso puede fallar.
    motor = create_engine(URL)

    with motor.connect() as conexion:
        context.configure(
            connection=conexion,
            target_metadata=target_metadata,
            # Necesario en SQLite para poder modificar tablas existentes
            render_as_batch=True,
        )

        with context.begin_transaction():
            context.run_migrations()

    motor.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
