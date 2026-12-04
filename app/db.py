"""Conexión a la base de datos y clase base de los modelos."""

from sqlalchemy import MetaData, create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.config import DATABASE_URL

# Nombres fijos para índices y restricciones. Alembic los necesita
# para poder modificar tablas en SQLite más adelante.
CONVENCION_NOMBRES = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    """Clase base de todas las tablas."""

    metadata = MetaData(naming_convention=CONVENCION_NOMBRES)


def crear_motor(url: str = DATABASE_URL):
    """Crea el motor de base de datos con las claves foráneas activadas en SQLite."""
    argumentos = {"check_same_thread": False} if url.startswith("sqlite") else {}
    motor = create_engine(url, connect_args=argumentos)

    if url.startswith("sqlite"):
        @event.listens_for(motor, "connect")
        def _activar_claves_foraneas(conexion, _registro):
            # SQLite trae las claves foráneas apagadas por defecto
            cursor = conexion.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

    return motor


motor = crear_motor()
SesionLocal = sessionmaker(bind=motor, autoflush=False, expire_on_commit=False)


def obtener_sesion():
    """Entrega una sesión por petición y la cierra al terminar (para FastAPI)."""
    sesion = SesionLocal()
    try:
        yield sesion
    finally:
        sesion.close()
