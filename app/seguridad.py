"""Cifrado y verificación de contraseñas (Argon2). Nunca se guardan en texto."""

from pwdlib import PasswordHash

LARGO_MINIMO = 8

_cifrador = PasswordHash.recommended()

# Se usa cuando el usuario no existe, para que la respuesta tarde lo mismo
# y no se pueda adivinar qué usuarios existen midiendo el tiempo.
_CIFRADO_FALSO = _cifrador.hash("contraseña-que-no-es-de-nadie")


def cifrar(contrasena: str) -> str:
    return _cifrador.hash(contrasena)


def verificar(contrasena: str, cifrado: str | None) -> bool:
    if not cifrado:
        _cifrador.verify(contrasena, _CIFRADO_FALSO)
        return False
    return _cifrador.verify(contrasena, cifrado)


def problema_con_contrasena(contrasena: str) -> str | None:
    """Devuelve el motivo si la contraseña no sirve, o None si está bien."""
    if len(contrasena) < LARGO_MINIMO:
        return f"La contraseña debe tener al menos {LARGO_MINIMO} caracteres."
    return None
