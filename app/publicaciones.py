"""Tablero de Proyectos y páginas básicas de las comisiones (S4-02, HU-13 y HU-14).

- Proyectos (la ven todos): tablero de anuncios y lista de proyectos.
- Infraestructura: reportes de reparación.
- Asuntos internos: avisos. El reglamento en PDF lo leen todos.

Publican y editan los miembros de la comisión y la coordinación.
Nada se borra: lo que ya no sirve se archiva.
"""

from dataclasses import dataclass, field
from datetime import date, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.finanzas_mes import ErrorFinanzas
from app.modelos import Bitacora, Comision, Integrante, Publicacion, Reglamento
from app.permisos import Acceso

TAMANO_MAXIMO_PDF = 10 * 1024 * 1024
LARGO_TITULO = 200


class ErrorPublicacion(ErrorFinanzas):
    """Algo no se puede publicar o cambiar; el mensaje se muestra tal cual."""


@dataclass(frozen=True)
class Tipo:
    clave: str
    singular: str
    plural: str
    # Estados en orden; el primero es el de una publicación nueva. Vacío = sin estado.
    estados: dict[str, str] = field(default_factory=dict)
    con_responsable: bool = False
    con_lugar: bool = False
    con_fecha_meta: bool = False


TIPOS = {
    "anuncio": Tipo("anuncio", "anuncio", "Tablero de anuncios"),
    "proyecto": Tipo(
        "proyecto", "proyecto", "Proyectos",
        estados={
            "propuesta": "Propuesta",
            "planificacion": "En planificación",
            "en_marcha": "En marcha",
            "terminado": "Terminado",
            "cancelado": "Cancelado",
        },
        con_responsable=True, con_fecha_meta=True,
    ),
    "reporte": Tipo(
        "reporte", "reporte", "Reportes de reparación",
        estados={"pendiente": "Pendiente", "en_proceso": "En proceso", "resuelto": "Resuelto"},
        con_responsable=True, con_lugar=True,
    ),
    "aviso": Tipo("aviso", "aviso", "Avisos"),
}

# Qué publica cada comisión, en el orden en que sale en su página
TIPOS_POR_COMISION = {
    "Proyectos": ["anuncio", "proyecto"],
    "Infraestructura": ["reporte"],
    "Asuntos internos": ["aviso"],
}

# Estados que ya no piden trabajo (se ven en gris)
ESTADOS_CERRADOS = {"terminado", "cancelado", "resuelto"}

# Quién puede cambiar el reglamento además de la coordinación
COMISION_DEL_REGLAMENTO = "Asuntos internos"


def _anotar(sesion: Session, quien: Integrante | None, accion: str, tabla: str, registro_id: int | None, detalle: str):
    sesion.add(
        Bitacora(
            integrante_id=quien.id if quien else None,
            accion=accion,
            tabla=tabla,
            registro_id=registro_id,
            detalle=detalle,
        )
    )


# --- Permisos ---


def puede_publicar(acceso: Acceso, comision: str) -> bool:
    """Los miembros de la comisión y la coordinación (y el técnico)."""
    return acceso.ve_coordinacion or comision in acceso.mis_comisiones


def puede_cambiar_reglamento(acceso: Acceso) -> bool:
    return puede_publicar(acceso, COMISION_DEL_REGLAMENTO)


def _exigir_permiso(acceso: Acceso, comision: str) -> None:
    if not puede_publicar(acceso, comision):
        raise ErrorPublicacion(f"Solo {comision} y la coordinación pueden publicar o cambiar aquí.")


# --- Lectura ---


def _comision(sesion: Session, nombre: str) -> Comision:
    return sesion.scalars(select(Comision).where(Comision.nombre == nombre)).one()


@dataclass
class Lista:
    tipo: Tipo
    vigentes: list[Publicacion]
    archivadas: list[Publicacion]


def _orden(p: Publicacion):
    """Lo pendiente primero; dentro de cada grupo, lo más reciente arriba."""
    cerrada = p.estado in ESTADOS_CERRADOS
    return (cerrada, -p.fecha.timestamp())


def listas_de(sesion: Session, comision: str) -> list[Lista]:
    """Las publicaciones de una comisión, separadas por tipo."""
    listas = []
    for clave in TIPOS_POR_COMISION.get(comision, []):
        todas = sesion.scalars(
            select(Publicacion).where(Publicacion.tipo == clave, Publicacion.comision.has(nombre=comision))
        ).all()
        vigentes = sorted((p for p in todas if not p.archivada), key=_orden)
        archivadas = sorted((p for p in todas if p.archivada), key=lambda p: p.fecha, reverse=True)
        listas.append(Lista(TIPOS[clave], vigentes, archivadas))
    return listas


def ultimos_anuncios(sesion: Session, cuantos: int = 3) -> list[Publicacion]:
    """Para la página de Inicio: los anuncios más recientes del tablero."""
    return list(
        sesion.scalars(
            select(Publicacion)
            .where(Publicacion.tipo == "anuncio", Publicacion.archivada.is_(False))
            .order_by(Publicacion.fecha.desc(), Publicacion.id.desc())
            .limit(cuantos)
        )
    )


def historial(sesion: Session, publicacion_id: int) -> list[Bitacora]:
    """Todo lo que le ha pasado a una publicación (de la bitácora)."""
    return list(
        sesion.scalars(
            select(Bitacora)
            .where(Bitacora.tabla == "publicaciones", Bitacora.registro_id == publicacion_id)
            .order_by(Bitacora.fecha, Bitacora.id)
        )
    )


def integrantes_activos(sesion: Session) -> list[Integrante]:
    return list(sesion.scalars(select(Integrante).where(Integrante.activo.is_(True)).order_by(Integrante.nombre)))


# --- Escritura ---


def _limpiar_titulo(titulo: str) -> str:
    titulo = " ".join((titulo or "").split())
    if not titulo:
        raise ErrorPublicacion("Escribe un título.")
    if len(titulo) > LARGO_TITULO:
        raise ErrorPublicacion(f"El título es muy largo (máximo {LARGO_TITULO} letras).")
    return titulo


def _responsable(sesion: Session, tipo: Tipo, texto_id: str) -> int | None:
    if not tipo.con_responsable or not (texto_id or "").strip():
        return None
    try:
        integrante = sesion.get(Integrante, int(texto_id))
    except ValueError:
        integrante = None
    if integrante is None or not integrante.activo:
        raise ErrorPublicacion("El responsable debe ser un integrante activo.")
    return integrante.id


def _fecha_meta(tipo: Tipo, texto: str) -> date | None:
    if not tipo.con_fecha_meta or not (texto or "").strip():
        return None
    try:
        return date.fromisoformat(texto.strip())
    except ValueError:
        raise ErrorPublicacion("La fecha prevista no es válida.") from None


def _lugar(tipo: Tipo, texto: str) -> str | None:
    if not tipo.con_lugar:
        return None
    lugar = " ".join((texto or "").split())[:120]
    if not lugar:
        raise ErrorPublicacion("Escribe dónde está el daño.")
    return lugar


def publicar(
    sesion: Session,
    acceso: Acceso,
    comision: str,
    clave_tipo: str,
    titulo: str,
    texto: str,
    responsable_id: str,
    lugar: str,
    fecha_meta: str,
    quien: Integrante,
) -> Publicacion:
    if clave_tipo not in TIPOS_POR_COMISION.get(comision, []):
        raise ErrorPublicacion("Esa comisión no publica ese tipo de cosa.")
    _exigir_permiso(acceso, comision)
    tipo = TIPOS[clave_tipo]
    publicacion = Publicacion(
        comision_id=_comision(sesion, comision).id,
        tipo=clave_tipo,
        titulo=_limpiar_titulo(titulo),
        texto=(texto or "").strip() or None,
        estado=next(iter(tipo.estados), None),
        responsable_id=_responsable(sesion, tipo, responsable_id),
        lugar=_lugar(tipo, lugar),
        fecha_meta=_fecha_meta(tipo, fecha_meta),
        autor_id=quien.id,
        fecha=datetime.now(),
    )
    sesion.add(publicacion)
    sesion.flush()
    _anotar(sesion, quien, "publicar", "publicaciones", publicacion.id, f"{tipo.singular.capitalize()} «{publicacion.titulo}»")
    sesion.commit()
    return publicacion


def _buscar(sesion: Session, acceso: Acceso, publicacion_id: int) -> tuple[Publicacion, Tipo]:
    publicacion = sesion.get(Publicacion, publicacion_id)
    if publicacion is None:
        raise ErrorPublicacion("Esa publicación no existe.")
    _exigir_permiso(acceso, publicacion.comision.nombre)
    return publicacion, TIPOS[publicacion.tipo]


def editar(
    sesion: Session,
    acceso: Acceso,
    publicacion_id: int,
    titulo: str,
    texto: str,
    responsable_id: str,
    lugar: str,
    fecha_meta: str,
    quien: Integrante,
) -> Publicacion:
    publicacion, tipo = _buscar(sesion, acceso, publicacion_id)
    if publicacion.archivada:
        raise ErrorPublicacion("Está archivada: vuelve a mostrarla para editarla.")
    nuevos = {
        "titulo": _limpiar_titulo(titulo),
        "texto": (texto or "").strip() or None,
        "responsable_id": _responsable(sesion, tipo, responsable_id),
        "lugar": _lugar(tipo, lugar),
        "fecha_meta": _fecha_meta(tipo, fecha_meta),
    }
    cambios = [campo for campo, valor in nuevos.items() if getattr(publicacion, campo) != valor]
    if not cambios:
        raise ErrorPublicacion("No hay cambios que guardar.")
    nombres = {"titulo": "título", "texto": "descripción", "responsable_id": "responsable", "lugar": "lugar", "fecha_meta": "fecha prevista"}
    for campo in cambios:
        setattr(publicacion, campo, nuevos[campo])
    publicacion.actualizada = datetime.now()
    _anotar(sesion, quien, "editar_publicacion", "publicaciones", publicacion.id,
            "Cambió " + ", ".join(nombres[c] for c in cambios))
    sesion.commit()
    return publicacion


def cambiar_estado(
    sesion: Session, acceso: Acceso, publicacion_id: int, estado: str, nota: str, quien: Integrante
) -> Publicacion:
    publicacion, tipo = _buscar(sesion, acceso, publicacion_id)
    if not tipo.estados:
        raise ErrorPublicacion(f"Un {tipo.singular} no tiene estado.")
    if estado not in tipo.estados:
        raise ErrorPublicacion("Ese estado no existe.")
    if publicacion.archivada:
        raise ErrorPublicacion("Está archivada: vuelve a mostrarla para cambiarle el estado.")
    if estado == publicacion.estado:
        raise ErrorPublicacion(f"Ya está en «{tipo.estados[estado]}».")
    detalle = f"{tipo.estados.get(publicacion.estado, '—')} → {tipo.estados[estado]}"
    nota = " ".join((nota or "").split())
    if nota:
        detalle += f". {nota}"
    publicacion.estado = estado
    publicacion.actualizada = datetime.now()
    _anotar(sesion, quien, "cambiar_estado", "publicaciones", publicacion.id, detalle)
    sesion.commit()
    return publicacion


def archivar(sesion: Session, acceso: Acceso, publicacion_id: int, quien: Integrante) -> Publicacion:
    publicacion, _tipo = _buscar(sesion, acceso, publicacion_id)
    if publicacion.archivada:
        raise ErrorPublicacion("Ya está archivada.")
    publicacion.archivada = True
    _anotar(sesion, quien, "archivar_publicacion", "publicaciones", publicacion.id, f"«{publicacion.titulo}»")
    sesion.commit()
    return publicacion


def restaurar(sesion: Session, acceso: Acceso, publicacion_id: int, quien: Integrante) -> Publicacion:
    publicacion, _tipo = _buscar(sesion, acceso, publicacion_id)
    if not publicacion.archivada:
        raise ErrorPublicacion("No está archivada.")
    publicacion.archivada = False
    _anotar(sesion, quien, "restaurar_publicacion", "publicaciones", publicacion.id, f"«{publicacion.titulo}»")
    sesion.commit()
    return publicacion


# --- Reglamento ---


def reglamento_vigente(sesion: Session) -> Reglamento | None:
    return sesion.scalars(select(Reglamento).order_by(Reglamento.fecha.desc(), Reglamento.id.desc())).first()


def versiones_del_reglamento(sesion: Session) -> list[Reglamento]:
    return list(sesion.scalars(select(Reglamento).order_by(Reglamento.fecha.desc(), Reglamento.id.desc())))


def subir_reglamento(sesion: Session, acceso: Acceso, datos: bytes, nota: str, quien: Integrante) -> Reglamento:
    if not puede_cambiar_reglamento(acceso):
        raise ErrorPublicacion(f"Solo {COMISION_DEL_REGLAMENTO} y la coordinación pueden cambiar el reglamento.")
    if not datos:
        raise ErrorPublicacion("Elige el archivo PDF del reglamento.")
    if datos[:5] != b"%PDF-":
        raise ErrorPublicacion("El reglamento debe ser un archivo PDF.")
    if len(datos) > TAMANO_MAXIMO_PDF:
        raise ErrorPublicacion("El PDF pesa más de 10 MB.")
    nota = " ".join((nota or "").split()) or None
    primera = reglamento_vigente(sesion) is None
    if not primera and not nota:
        raise ErrorPublicacion("Escribe qué cambió en esta versión (por ejemplo: «artículo 5 aprobado en reunión del 3 de diciembre»).")
    reglamento = Reglamento(pdf=datos, nota=nota, subido_por_id=quien.id, fecha=datetime.now())
    sesion.add(reglamento)
    sesion.flush()
    _anotar(sesion, quien, "subir_reglamento", "reglamentos", reglamento.id, nota or "Primera versión")
    sesion.commit()
    return reglamento
