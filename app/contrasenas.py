"""Asignar contraseñas desde la terminal (solo el técnico).

La contraseña se escribe al momento y no se muestra: nunca queda en el
código, en Git ni en el historial de la terminal.

Uso:
    # Contraseña inicial igual para todos los que aún no tienen una
    .venv\\Scripts\\python -m app.contrasenas --todos

    # Restablecer la de una persona que la olvidó
    .venv\\Scripts\\python -m app.contrasenas --usuario silvia.lopez

Cada quien puede cambiarla después, cuando quiera, en "Mi perfil".
"""

import argparse
import getpass
import sys

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modelos import Bitacora, Integrante
from app.seguridad import cifrar, problema_con_contrasena


def asignar_a_todos(sesion: Session, contrasena: str) -> int:
    """Pone la contraseña a los integrantes activos que todavía no tienen una.

    No toca a quien ya tiene contraseña, para no deshacer los cambios que
    cada persona haya hecho en su perfil.
    """
    pendientes = sesion.scalars(
        select(Integrante).where(Integrante.activo.is_(True), Integrante.contrasena_hash.is_(None))
    ).all()
    for integrante in pendientes:
        integrante.contrasena_hash = cifrar(contrasena)
        sesion.add(
            Bitacora(
                accion="contrasena_inicial",
                tabla="integrantes",
                registro_id=integrante.id,
                detalle="Contraseña inicial asignada por el técnico",
            )
        )
    sesion.commit()
    return len(pendientes)


def restablecer(sesion: Session, usuario: str, contrasena: str) -> bool:
    integrante = sesion.scalars(select(Integrante).where(Integrante.usuario == usuario)).first()
    if integrante is None:
        return False
    integrante.contrasena_hash = cifrar(contrasena)
    sesion.add(
        Bitacora(
            accion="restablecer_contrasena",
            tabla="integrantes",
            registro_id=integrante.id,
            detalle="Contraseña restablecida por el técnico",
        )
    )
    sesion.commit()
    return True


def pedir_contrasena() -> str | None:
    contrasena = getpass.getpass("Contraseña (no se ve al escribir): ")
    problema = problema_con_contrasena(contrasena)
    if problema:
        print(problema)
        return None
    if getpass.getpass("Repítela: ") != contrasena:
        print("No coinciden.")
        return None
    return contrasena


def main(argumentos: list[str] | None = None) -> int:
    analizador = argparse.ArgumentParser(description="Asigna contraseñas a los integrantes.")
    grupo = analizador.add_mutually_exclusive_group(required=True)
    grupo.add_argument("--todos", action="store_true", help="Contraseña inicial para quien no tiene")
    grupo.add_argument("--usuario", help="Restablece la contraseña de este usuario")
    opciones = analizador.parse_args(argumentos)

    contrasena = pedir_contrasena()
    if contrasena is None:
        return 1

    from app.db import SesionLocal

    with SesionLocal() as sesion:
        if opciones.todos:
            cantidad = asignar_a_todos(sesion, contrasena)
            print(f"Contraseña inicial asignada a {cantidad} integrante(s).")
        elif restablecer(sesion, opciones.usuario.strip().lower(), contrasena):
            print(f"Contraseña de {opciones.usuario} restablecida.")
        else:
            print(f"No existe el usuario {opciones.usuario}.")
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
