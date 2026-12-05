"""Configuración leída desde el archivo .env (o variables de entorno)."""

import os
import secrets
import warnings
from pathlib import Path

from dotenv import load_dotenv

# Carpeta raíz del proyecto (donde están PRD.md y .env)
RAIZ = Path(__file__).resolve().parent.parent

load_dotenv(RAIZ / ".env")

# Si no hay .env, se usa colectivo.db en la raíz del proyecto
DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{RAIZ / 'colectivo.db'}")

# Clave para firmar la cookie de sesión. Debe estar en .env y nunca en Git.
CLAVE_SECRETA = os.getenv("CLAVE_SECRETA", "")
if not CLAVE_SECRETA:
    # Sin clave fija, las sesiones se pierden cada vez que se reinicia el sistema
    warnings.warn("Falta CLAVE_SECRETA en .env; se usa una clave temporal.", stacklevel=1)
    CLAVE_SECRETA = secrets.token_urlsafe(48)

# En el servidor con HTTPS debe ser "si" para que la cookie solo viaje cifrada
SESION_SOLO_HTTPS = os.getenv("SESION_SOLO_HTTPS", "no").lower() in {"si", "sí", "1", "true"}

# Minutos sin usar el sistema antes de que la sesión venza
MINUTOS_SESION = int(os.getenv("MINUTOS_SESION", "480"))
