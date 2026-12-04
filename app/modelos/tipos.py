"""Tipos y valores comunes a todos los modelos."""

from datetime import datetime
from decimal import Decimal
from typing import Annotated

from sqlalchemy import Numeric, String
from sqlalchemy.orm import mapped_column

# Montos en quetzales: 2 decimales y siempre Decimal, nunca float.
# Las sumas se hacen en Python con Decimal, no con SUM() de SQL.
Monto = Annotated[Decimal, mapped_column(Numeric(12, 2, asdecimal=True))]

# Mes en formato AAAA-MM, por ejemplo "2026-07"
Mes = Annotated[str, mapped_column(String(7))]


def ahora() -> datetime:
    """Fecha y hora actual (para valores por defecto)."""
    return datetime.now()
