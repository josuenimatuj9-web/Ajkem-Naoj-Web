"""Montos en letras para los recibos.

260.00 -> 'Doscientos sesenta quetzales exactos'
350.50 -> 'Trescientos cincuenta quetzales con cincuenta centavos'
"""

from decimal import ROUND_HALF_UP, Decimal

UNIDADES = [
    "cero", "uno", "dos", "tres", "cuatro", "cinco", "seis", "siete", "ocho", "nueve",
    "diez", "once", "doce", "trece", "catorce", "quince", "dieciséis", "diecisiete",
    "dieciocho", "diecinueve", "veinte", "veintiuno", "veintidós", "veintitrés",
    "veinticuatro", "veinticinco", "veintiséis", "veintisiete", "veintiocho", "veintinueve",
]
DECENAS = ["", "", "", "treinta", "cuarenta", "cincuenta", "sesenta", "setenta", "ochenta", "noventa"]
CENTENAS = [
    "", "ciento", "doscientos", "trescientos", "cuatrocientos", "quinientos",
    "seiscientos", "setecientos", "ochocientos", "novecientos",
]


def _hasta_999(n: int) -> str:
    if n == 100:
        return "cien"
    centena, resto = divmod(n, 100)
    partes = [CENTENAS[centena]] if centena else []
    if resto < 30:
        if resto:
            partes.append(UNIDADES[resto])
    else:
        decena, unidad = divmod(resto, 10)
        partes.append(DECENAS[decena] + (f" y {UNIDADES[unidad]}" if unidad else ""))
    return " ".join(partes)


def _apocope(texto: str) -> str:
    """'uno' -> 'un' delante de un sustantivo (un quetzal, veintiún mil)."""
    if texto.endswith("veintiuno"):
        return texto[:-len("veintiuno")] + "veintiún"
    if texto.endswith("uno"):
        return texto[:-1]
    return texto


def entero_en_letras(n: int) -> str:
    """Número entero (0 a 999 999 999) en letras, en minúscula."""
    if n < 0 or n > 999_999_999:
        raise ValueError("Número fuera de rango para escribirlo en letras.")
    if n == 0:
        return "cero"
    millones, resto = divmod(n, 1_000_000)
    miles, unidades = divmod(resto, 1000)
    partes = []
    if millones:
        partes.append("un millón" if millones == 1 else f"{_apocope(_hasta_999(millones))} millones")
    if miles:
        partes.append("mil" if miles == 1 else f"{_apocope(_hasta_999(miles))} mil")
    if unidades:
        partes.append(_hasta_999(unidades))
    return " ".join(partes)


def monto_en_letras(monto: Decimal) -> str:
    """Decimal('260.00') -> 'Doscientos sesenta quetzales exactos'."""
    monto = Decimal(monto).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if monto < 0:
        raise ValueError("El monto no puede ser negativo.")
    enteros = int(monto)
    centavos = int((monto - enteros) * 100)
    palabras = _apocope(entero_en_letras(enteros))
    # "un millón de quetzales", "dos millones de quetzales"
    if palabras.endswith(("millón", "millones")):
        palabras += " de"
    moneda = "quetzal" if enteros == 1 else "quetzales"
    if centavos == 0:
        texto = f"{palabras} {moneda} {'exacto' if enteros == 1 else 'exactos'}"
    else:
        nombre_centavos = "centavo" if centavos == 1 else "centavos"
        texto = f"{palabras} {moneda} con {_apocope(entero_en_letras(centavos))} {nombre_centavos}"
    return texto[0].upper() + texto[1:]
