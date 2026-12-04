"""Configuración leída desde el archivo .env (o variables de entorno)."""

import os
from pathlib import Path

from dotenv import load_dotenv

# Carpeta raíz del proyecto (donde están PRD.md y .env)
RAIZ = Path(__file__).resolve().parent.parent

load_dotenv(RAIZ / ".env")

# Si no hay .env, se usa colectivo.db en la raíz del proyecto
DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{RAIZ / 'colectivo.db'}")
