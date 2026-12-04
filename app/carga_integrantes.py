"""Carga inicial de integrantes desde un archivo CSV (tarea S1-03).

Los datos personales nunca van en el código ni en Git: viven en
datos/integrantes.csv (ignorado por Git). El formato está en
datos/integrantes.ejemplo.csv.

Uso:
    .venv\\Scripts\\python -m app.carga_integrantes datos/integrantes.csv
    .venv\\Scripts\\python -m app.carga_integrantes datos/integrantes.csv --desde 2026-01-01

Se puede correr varias veces: quien ya existe (mismo usuario) no se duplica
y solo se le agregan las comisiones que le falten. Nada se borra.
Si alguna fila tiene un error, no se guarda nada.
"""

import argparse
import csv
import re
import sys
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modelos import Bitacora, Comision, Integrante, Membresia, PeriodoCoordinacion

COLUMNAS_OBLIGATORIAS = {"nombre", "comisiones"}

# "Coordinación" no es una comisión: es el periodo de coordinador-administrador
COORDINACION = "coordinacion"

# Valores que en la hoja significan "sin dato"
VACIOS = {"", "null", "none", "n/a", "-"}


class ErrorDeCarga(Exception):
    """El archivo tiene errores; no se guardó nada."""

    def __init__(self, errores: list[str]):
        self.errores = errores
        super().__init__("\n".join(errores))


@dataclass
class Resultado:
    creados: int = 0
    ya_existian: int = 0
    membresias_nuevas: int = 0
    coordinadores_nuevos: int = 0
    avisos: list[str] = field(default_factory=list)


def sin_acentos(texto: str) -> str:
    """'Asuntos Internos' -> 'asuntos internos', 'Coordinación' -> 'coordinacion'."""
    descompuesto = unicodedata.normalize("NFKD", texto)
    return "".join(c for c in descompuesto if not unicodedata.combining(c)).lower().strip()


def limpiar(valor: str | None) -> str | None:
    """Quita espacios repetidos; convierte 'Null' y vacíos en None."""
    if valor is None:
        return None
    valor = re.sub(r"\s+", " ", valor).strip()
    return None if valor.lower() in VACIOS else valor


def limpiar_telefono(valor: str | None) -> str | None:
    """Deja solo los dígitos: '4757-4839' -> '47574839'. Sin +502."""
    valor = limpiar(valor)
    if valor is None:
        return None
    digitos = re.sub(r"\D", "", valor)
    if len(digitos) == 11 and digitos.startswith("502"):
        digitos = digitos[3:]
    return digitos


def separar_comisiones(texto: str) -> list[str]:
    """'Infraestructura y Asuntos Internos' -> ['infraestructura', 'asuntos internos']."""
    partes = re.split(r"\s*(?:;|,|\by\b)\s*", sin_acentos(texto))
    return [p for p in (re.sub(r"\s+", " ", p).strip() for p in partes) if p]


def proponer_usuario(nombre: str) -> str:
    """Primer nombre y último apellido: 'Ana María López Toj' -> 'ana.toj'."""
    palabras = re.sub(r"[^a-z ]", "", sin_acentos(nombre)).split()
    if len(palabras) == 1:
        return palabras[0]
    return f"{palabras[0]}.{palabras[-1]}"


def es_si(valor: str | None) -> bool:
    return sin_acentos(valor or "") in {"si", "s", "x", "1", "true"}


def leer_csv(ruta: Path) -> list[dict[str, str]]:
    # utf-8-sig acepta archivos guardados desde Excel (con BOM)
    with ruta.open(encoding="utf-8-sig", newline="") as archivo:
        lector = csv.DictReader(archivo)
        columnas = {sin_acentos(c) for c in (lector.fieldnames or [])}
        faltan = COLUMNAS_OBLIGATORIAS - columnas
        if faltan:
            raise ErrorDeCarga([f"Faltan columnas en el CSV: {', '.join(sorted(faltan))}"])
        return [{sin_acentos(k): v for k, v in fila.items() if k} for fila in lector]


def cargar_integrantes(sesion: Session, filas: list[dict[str, str]], desde: date) -> Resultado:
    """Valida todas las filas y, si no hay errores, guarda en una sola transacción."""
    comisiones = {sin_acentos(c.nombre): c for c in sesion.scalars(select(Comision))}
    if not comisiones:
        raise ErrorDeCarga(["No hay comisiones en la base: corre primero 'alembic upgrade head'."])

    resultado = Resultado()
    errores: list[str] = []
    usuarios_del_archivo: set[str] = set()

    for numero, fila in enumerate(filas, start=2):  # la fila 1 son los encabezados
        nombre = limpiar(fila.get("nombre"))
        if nombre is None:
            errores.append(f"Fila {numero}: falta el nombre.")
            continue

        nombres_comision = separar_comisiones(fila.get("comisiones") or "")
        es_coordinador = COORDINACION in nombres_comision
        nombres_comision = [c for c in nombres_comision if c != COORDINACION]
        desconocidas = [c for c in nombres_comision if c not in comisiones]
        if desconocidas:
            errores.append(
                f"Fila {numero} ({nombre}): comisión desconocida «{', '.join(desconocidas)}» "
                f"en «{limpiar(fila.get('comisiones'))}». "
                f"Válidas: {', '.join(c.nombre for c in comisiones.values())} y Coordinación."
            )
            continue
        if not nombres_comision:
            # Norma 2: todo integrante está en al menos una comisión
            errores.append(f"Fila {numero} ({nombre}): debe tener al menos una comisión.")
            continue

        usuario = limpiar(fila.get("usuario")) or proponer_usuario(nombre)
        usuario = sin_acentos(usuario)
        if usuario in usuarios_del_archivo:
            errores.append(
                f"Fila {numero} ({nombre}): el usuario «{usuario}» se repite en el archivo; "
                "escribe otro en la columna 'usuario'."
            )
            continue
        usuarios_del_archivo.add(usuario)

        telefono = limpiar_telefono(fila.get("telefono"))
        if telefono is not None and len(telefono) != 8:
            resultado.avisos.append(
                f"Fila {numero} ({nombre}): el teléfono «{telefono}» no tiene 8 dígitos."
            )

        integrante = sesion.scalars(select(Integrante).where(Integrante.usuario == usuario)).first()
        if integrante is None:
            integrante = Integrante(
                nombre=nombre,
                telefono=telefono,
                correo=limpiar(fila.get("correo")),
                carrera=limpiar(fila.get("carrera")),
                fecha_ingreso=None,
                usuario=usuario,
                es_tecnico=es_si(fila.get("tecnico")),
            )
            sesion.add(integrante)
            sesion.flush()
            sesion.add(
                Bitacora(
                    accion="carga_inicial",
                    tabla="integrantes",
                    registro_id=integrante.id,
                    detalle=f"Cargado desde CSV con usuario {usuario}",
                )
            )
            resultado.creados += 1
        else:
            if integrante.nombre != nombre:
                errores.append(
                    f"Fila {numero} ({nombre}): el usuario «{usuario}» ya es de "
                    f"«{integrante.nombre}»; escribe otro en la columna 'usuario'."
                )
                continue
            resultado.ya_existian += 1

        vigentes = {m.comision_id for m in integrante.membresias if m.hasta is None}
        for nombre_comision in nombres_comision:
            comision = comisiones[nombre_comision]
            if comision.id not in vigentes:
                sesion.add(Membresia(integrante=integrante, comision=comision, desde=desde))
                vigentes.add(comision.id)
                resultado.membresias_nuevas += 1

        if es_coordinador:
            ya_coordina = sesion.scalars(
                select(PeriodoCoordinacion).where(
                    PeriodoCoordinacion.integrante_id == integrante.id,
                    PeriodoCoordinacion.hasta.is_(None),
                )
            ).first()
            if ya_coordina is None:
                sesion.add(PeriodoCoordinacion(integrante=integrante, desde=desde))
                resultado.coordinadores_nuevos += 1

    if errores:
        sesion.rollback()
        raise ErrorDeCarga(errores)

    sesion.flush()
    total_coordinadores = len(
        sesion.scalars(select(PeriodoCoordinacion).where(PeriodoCoordinacion.hasta.is_(None))).all()
    )
    if total_coordinadores < 2:
        # Norma 1a: siempre debe haber al menos 2 coordinadores activos
        resultado.avisos.append(
            f"Solo hay {total_coordinadores} coordinador(es) vigente(s); el reglamento pide 2."
        )

    sesion.commit()
    return resultado


def main(argumentos: list[str] | None = None) -> int:
    analizador = argparse.ArgumentParser(description="Carga los integrantes desde un CSV.")
    analizador.add_argument("archivo", type=Path, help="Ruta del CSV, por ejemplo datos/integrantes.csv")
    analizador.add_argument(
        "--desde",
        type=date.fromisoformat,
        default=date.today(),
        help="Fecha desde la que valen las comisiones y la coordinación (AAAA-MM-DD). Por defecto, hoy.",
    )
    opciones = analizador.parse_args(argumentos)

    from app.db import SesionLocal

    try:
        filas = leer_csv(opciones.archivo)
        with SesionLocal() as sesion:
            resultado = cargar_integrantes(sesion, filas, opciones.desde)
    except FileNotFoundError:
        print(f"No encontré el archivo {opciones.archivo}")
        return 1
    except ErrorDeCarga as error:
        print("No se guardó nada. Corrige estos errores y vuelve a intentar:")
        for linea in error.errores:
            print(f"  - {linea}")
        return 1

    print(f"Integrantes nuevos: {resultado.creados}")
    print(f"Ya existían: {resultado.ya_existian}")
    print(f"Membresías nuevas: {resultado.membresias_nuevas}")
    print(f"Coordinadores nuevos: {resultado.coordinadores_nuevos}")
    for aviso in resultado.avisos:
        print(f"Aviso: {aviso}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
