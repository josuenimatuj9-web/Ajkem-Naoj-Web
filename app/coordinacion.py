"""Panel de coordinación (S4-01, HU-02, HU-03 y HU-11).

- Integrantes: crear (con la contraseña común), editar, asignar o quitar
  comisiones (siempre al menos una, Norma 2), desactivar y reactivar.
  Nada se borra: las comisiones quitadas quedan con fecha de salida.
- Contraseñas: un coordinador o el técnico la restablece.
- Relevo: se reemplaza a 1 o a los 2 coordinadores; nunca quedan menos de 2
  (Norma 1a). El periodo dura 6 meses; el cambio ocurre solo al hacer el relevo.
- Tarifas: un cambio aplica desde un mes que todavía no se ha abierto, así
  los meses, recibos y cuadres anteriores no cambian.
- Bitácora: solo lectura, con filtros por mes y acción.
"""

import calendar
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.finanzas_mes import (
    CERO,
    ErrorFinanzas,
    _anotar,
    es_mes_valido,
    leer_monto,
    mes_actual,
    mes_cerrado,
    mover_mes,
    nombre_mes,
)
from app.modelos import Bitacora, Comision, Deposito, Integrante, Membresia, Pago, PeriodoCoordinacion, Tarifa
from app.permisos import COMISIONES
from app.seguridad import cifrar, problema_con_contrasena


class ErrorCoordinacion(ErrorFinanzas):
    """Algo no se puede hacer en el panel; el mensaje se muestra tal cual."""


MESES_DE_COORDINACION = 6
DIAS_DE_AVISO = 14
FORMATO_USUARIO = re.compile(r"^[a-z0-9._-]{3,50}$")
NOMBRES_TARIFA = {
    "cuota": "Cuota mensual",
    "huesped": "Huésped por noche",
    "huesped_mes": "Huésped mes completo",
    "mora": "Mora por pago atrasado",
}


def hoy() -> date:
    return date.today()


def _vigente(desde: date, hasta: date | None, dia: date) -> bool:
    return desde <= dia and (hasta is None or hasta >= dia)


def _ayer(dia: date) -> date:
    return dia - timedelta(days=1)


# --- Integrantes ---


@dataclass
class FichaIntegrante:
    integrante: Integrante
    comisiones: list[Membresia]  # vigentes
    anteriores: list[Membresia]  # ya terminadas (historial)
    es_coordinador: bool
    deposito_vigente: Decimal


def _membresias_vigentes(integrante: Integrante, dia: date) -> list[Membresia]:
    orden = [nombre for nombre, _ in COMISIONES]
    vigentes = [m for m in integrante.membresias if _vigente(m.desde, m.hasta, dia)]
    return sorted(vigentes, key=lambda m: orden.index(m.comision.nombre) if m.comision.nombre in orden else 99)


def coordinadores_actuales(sesion: Session, dia: date | None = None) -> list[PeriodoCoordinacion]:
    dia = dia or hoy()
    periodos = sesion.scalars(select(PeriodoCoordinacion).order_by(PeriodoCoordinacion.desde, PeriodoCoordinacion.id)).all()
    return [p for p in periodos if _vigente(p.desde, p.hasta, dia)]


def deposito_vigente_de(sesion: Session, integrante_id: int) -> Decimal:
    montos = sesion.scalars(
        select(Deposito.monto).where(
            Deposito.integrante_id == integrante_id, Deposito.anulado.is_(False), Deposito.devuelto.is_(False)
        )
    ).all()
    return sum(montos, CERO)


def fichas(sesion: Session) -> list[FichaIntegrante]:
    dia = hoy()
    coordinadores = {p.integrante_id for p in coordinadores_actuales(sesion, dia)}
    integrantes = sesion.scalars(select(Integrante).order_by(Integrante.activo.desc(), Integrante.nombre)).all()
    resultado = []
    for i in integrantes:
        vigentes = _membresias_vigentes(i, dia)
        anteriores = [m for m in i.membresias if m not in vigentes]
        resultado.append(
            FichaIntegrante(i, vigentes, anteriores, i.id in coordinadores, deposito_vigente_de(sesion, i.id))
        )
    return resultado


def _limpio(texto: str | None) -> str:
    return " ".join((texto or "").split())


def _leer_telefono(texto: str | None) -> str | None:
    digitos = "".join(c for c in (texto or "") if c.isdigit())
    if not digitos:
        return None
    if len(digitos) == 11 and digitos.startswith("502"):
        digitos = digitos[3:]
    if len(digitos) != 8:
        raise ErrorCoordinacion("El teléfono debe tener 8 dígitos (Guatemala).")
    return digitos


def _leer_fecha_opcional(texto: str | None) -> date | None:
    texto = (texto or "").strip()
    if not texto:
        return None
    try:
        return date.fromisoformat(texto)
    except ValueError:
        raise ErrorCoordinacion("La fecha de ingreso no es válida.") from None


def _datos_basicos(nombre: str, telefono: str | None, carrera: str | None, fecha_ingreso: str | None):
    nombre = _limpio(nombre)
    if not nombre:
        raise ErrorCoordinacion("Escribe el nombre completo.")
    if len(nombre) > 120:
        raise ErrorCoordinacion("El nombre es demasiado largo.")
    carrera = _limpio(carrera) or None
    if carrera and len(carrera) > 120:
        raise ErrorCoordinacion("La carrera es demasiado larga.")
    return nombre, _leer_telefono(telefono), carrera, _leer_fecha_opcional(fecha_ingreso)


def _comisiones_elegidas(sesion: Session, ids: list[int]) -> list[Comision]:
    elegidas = [sesion.get(Comision, i) for i in set(ids)]
    elegidas = [c for c in elegidas if c is not None]
    if not elegidas:
        raise ErrorCoordinacion("Elige al menos una comisión (Norma 2).")
    return elegidas


def crear_integrante(
    sesion: Session,
    nombre: str,
    usuario: str,
    telefono: str | None,
    carrera: str | None,
    fecha_ingreso: str | None,
    comisiones_ids: list[int],
    contrasena: str,
    quien: Integrante | None,
) -> Integrante:
    nombre, telefono, carrera, ingreso = _datos_basicos(nombre, telefono, carrera, fecha_ingreso)
    usuario = (usuario or "").strip().lower()
    if not FORMATO_USUARIO.match(usuario):
        raise ErrorCoordinacion(
            "El usuario debe tener de 3 a 50 caracteres: letras minúsculas sin tilde, números, punto, guion o guion bajo."
        )
    if sesion.scalars(select(Integrante.id).where(func.lower(Integrante.usuario) == usuario)).first():
        raise ErrorCoordinacion(f"Ya existe el usuario «{usuario}».")
    comisiones = _comisiones_elegidas(sesion, comisiones_ids)
    problema = problema_con_contrasena(contrasena or "")
    if problema:
        raise ErrorCoordinacion(problema)

    integrante = Integrante(
        nombre=nombre,
        usuario=usuario,
        telefono=telefono,
        carrera=carrera,
        fecha_ingreso=ingreso or hoy(),
        activo=True,
        contrasena_hash=cifrar(contrasena),
    )
    sesion.add(integrante)
    sesion.flush()
    for comision in comisiones:
        sesion.add(Membresia(integrante_id=integrante.id, comision_id=comision.id, desde=hoy()))
    _anotar(
        sesion, quien, "crear_integrante", "integrantes", integrante.id,
        f"{nombre} ({usuario}) en {', '.join(c.nombre for c in comisiones)}",
    )
    sesion.commit()
    return integrante


def _integrante(sesion: Session, integrante_id: int) -> Integrante:
    integrante = sesion.get(Integrante, integrante_id)
    if integrante is None:
        raise ErrorCoordinacion("Ese integrante no existe.")
    return integrante


def editar_integrante(
    sesion: Session, integrante_id: int, nombre: str, telefono: str | None, carrera: str | None,
    fecha_ingreso: str | None, quien: Integrante | None,
) -> Integrante:
    integrante = _integrante(sesion, integrante_id)
    nombre, telefono, carrera, ingreso = _datos_basicos(nombre, telefono, carrera, fecha_ingreso)
    cambios = []
    for campo, nuevo, texto in (
        ("nombre", nombre, "nombre"),
        ("telefono", telefono, "teléfono"),
        ("carrera", carrera, "carrera"),
        ("fecha_ingreso", ingreso, "fecha de ingreso"),
    ):
        if getattr(integrante, campo) != nuevo:
            setattr(integrante, campo, nuevo)
            cambios.append(texto)
    if not cambios:
        raise ErrorCoordinacion("No hay cambios que guardar.")
    _anotar(sesion, quien, "editar_integrante", "integrantes", integrante.id, f"Cambió: {', '.join(cambios)}")
    sesion.commit()
    return integrante


def asignar_comision(sesion: Session, integrante_id: int, comision_id: int, quien: Integrante | None) -> Membresia:
    integrante = _integrante(sesion, integrante_id)
    comision = sesion.get(Comision, comision_id) if comision_id else None
    if comision is None:
        raise ErrorCoordinacion("Elige la comisión.")
    if any(m.comision_id == comision.id for m in _membresias_vigentes(integrante, hoy())):
        raise ErrorCoordinacion(f"{integrante.nombre} ya está en {comision.nombre}.")
    membresia = Membresia(integrante_id=integrante.id, comision_id=comision.id, desde=hoy())
    sesion.add(membresia)
    sesion.flush()
    _anotar(sesion, quien, "asignar_comision", "membresias", membresia.id, f"{integrante.nombre} entra a {comision.nombre}")
    sesion.commit()
    return membresia


def quitar_comision(sesion: Session, membresia_id: int, quien: Integrante | None) -> Membresia:
    membresia = sesion.get(Membresia, membresia_id)
    if membresia is None or not _vigente(membresia.desde, membresia.hasta, hoy()):
        raise ErrorCoordinacion("Esa comisión ya no está vigente.")
    integrante = membresia.integrante
    if len(_membresias_vigentes(integrante, hoy())) <= 1:
        raise ErrorCoordinacion(
            f"{integrante.nombre} debe estar al menos en una comisión (Norma 2). Asígnale otra antes de quitar esta."
        )
    # No se borra: queda con fecha de salida (ayer, para que hoy ya no cuente)
    membresia.hasta = _ayer(hoy())
    _anotar(sesion, quien, "quitar_comision", "membresias", membresia.id, f"{integrante.nombre} sale de {membresia.comision.nombre}")
    sesion.commit()
    return membresia


def desactivar(sesion: Session, integrante_id: int, motivo: str, quien: Integrante | None) -> Decimal:
    """Ya no puede entrar ni recibe cuota; su historial se conserva.
    Devuelve el depósito que todavía no se le ha devuelto (para avisar)."""
    integrante = _integrante(sesion, integrante_id)
    if not integrante.activo:
        raise ErrorCoordinacion(f"{integrante.nombre} ya estaba desactivado.")
    if integrante.es_tecnico:
        raise ErrorCoordinacion("No se puede desactivar al técnico desde el panel.")
    if any(p.integrante_id == integrante.id for p in coordinadores_actuales(sesion)):
        raise ErrorCoordinacion(
            f"{integrante.nombre} es coordinador en funciones: primero haz el relevo (por retiro) en «Coordinación»."
        )
    motivo = (motivo or "").strip()
    if not motivo:
        raise ErrorCoordinacion("Escribe el motivo, por ejemplo «se retiró del colectivo».")
    integrante.activo = False
    _anotar(sesion, quien, "desactivar_integrante", "integrantes", integrante.id, f"{integrante.nombre}. Motivo: {motivo}")
    sesion.commit()
    return deposito_vigente_de(sesion, integrante.id)


def reactivar(sesion: Session, integrante_id: int, quien: Integrante | None) -> Integrante:
    integrante = _integrante(sesion, integrante_id)
    if integrante.activo:
        raise ErrorCoordinacion(f"{integrante.nombre} ya está activo.")
    if not _membresias_vigentes(integrante, hoy()):
        raise ErrorCoordinacion(f"Asigna primero una comisión a {integrante.nombre} (Norma 2).")
    integrante.activo = True
    _anotar(sesion, quien, "reactivar_integrante", "integrantes", integrante.id, integrante.nombre)
    sesion.commit()
    return integrante


def restablecer_contrasena(
    sesion: Session, integrante_id: int, contrasena: str, quien: Integrante | None
) -> Integrante:
    """Pone la contraseña común (u otra) a quien la olvidó. Luego la cambia en «Mi perfil» si quiere."""
    integrante = _integrante(sesion, integrante_id)
    if integrante.es_tecnico and not (quien and quien.es_tecnico):
        raise ErrorCoordinacion("La contraseña del técnico solo la cambia el técnico.")
    problema = problema_con_contrasena(contrasena or "")
    if problema:
        raise ErrorCoordinacion(problema)
    integrante.contrasena_hash = cifrar(contrasena)
    _anotar(sesion, quien, "restablecer_contrasena", "integrantes", integrante.id, integrante.nombre)
    sesion.commit()
    return integrante


# --- Coordinación y relevo ---


def fin_previsto(periodo: PeriodoCoordinacion) -> date:
    """6 meses después del inicio (el mismo día, o el último del mes si no existe)."""
    mes = mover_mes(mes_actual(periodo.desde), MESES_DE_COORDINACION)
    anio, numero = int(mes[:4]), int(mes[5:])
    ultimo_dia = calendar.monthrange(anio, numero)[1]
    return date(anio, numero, min(periodo.desde.day, ultimo_dia))


def toca_relevo(periodos: list[PeriodoCoordinacion], dia: date | None = None) -> date | None:
    """La fecha prevista si ya faltan 14 días o menos (o ya pasó); si no, None."""
    dia = dia or hoy()
    if not periodos:
        return None
    fin = min(fin_previsto(p) for p in periodos)
    return fin if dia >= fin - timedelta(days=DIAS_DE_AVISO) else None


def relevar(
    sesion: Session,
    salientes_ids: list[int],
    entrantes_ids: list[int],
    texto_inicio: str,
    quien: Integrante | None,
) -> list[PeriodoCoordinacion]:
    """Reemplaza a 1 o a los 2 coordinadores. Los salientes siguen en su comisión."""
    actuales = coordinadores_actuales(sesion)
    por_integrante = {p.integrante_id: p for p in actuales}
    salientes = list(dict.fromkeys(salientes_ids))
    entrantes = list(dict.fromkeys(i for i in entrantes_ids if i))
    if not salientes:
        raise ErrorCoordinacion("Marca a quién se reemplaza.")
    if any(s not in por_integrante for s in salientes):
        raise ErrorCoordinacion("Solo se puede reemplazar a un coordinador en funciones.")
    if len(entrantes) != len(salientes):
        raise ErrorCoordinacion(
            f"Elige {len(salientes)} entrante(s) distinto(s): uno por cada coordinador que sale."
        )
    nuevos = []
    for entrante_id in entrantes:
        persona = sesion.get(Integrante, entrante_id)
        if persona is None or not persona.activo:
            raise ErrorCoordinacion("Los entrantes deben ser integrantes activos.")
        if entrante_id in por_integrante:
            raise ErrorCoordinacion(f"{persona.nombre} ya es coordinador.")
        nuevos.append(persona)

    texto_inicio = (texto_inicio or "").strip()
    try:
        inicio = date.fromisoformat(texto_inicio) if texto_inicio else hoy()
    except ValueError:
        raise ErrorCoordinacion("La fecha de inicio no es válida.") from None
    if inicio > hoy():
        raise ErrorCoordinacion("El relevo se registra el día en que ocurre (hoy o una fecha pasada).")
    for s in salientes:
        if inicio <= por_integrante[s].desde:
            raise ErrorCoordinacion("La fecha de inicio debe ser posterior al inicio de los coordinadores que salen.")

    for s in salientes:
        por_integrante[s].hasta = _ayer(inicio)
    periodos = [PeriodoCoordinacion(integrante_id=p.id, desde=inicio) for p in nuevos]
    sesion.add_all(periodos)
    sesion.flush()

    # Norma 1a: siempre al menos 2 coordinadores
    if len(coordinadores_actuales(sesion)) < 2:
        raise ErrorCoordinacion("Siempre debe haber al menos 2 coordinadores (Norma 1a).")
    salen = ", ".join(por_integrante[s].integrante.nombre for s in salientes)
    entran = ", ".join(p.nombre for p in nuevos)
    _anotar(sesion, quien, "relevo_coordinacion", "periodos_coordinacion", periodos[0].id,
            f"Desde {inicio.strftime('%d/%m/%Y')}: salen {salen}; entran {entran}")
    sesion.commit()
    return periodos


def historial_coordinacion(sesion: Session) -> list[PeriodoCoordinacion]:
    return sesion.scalars(
        select(PeriodoCoordinacion).order_by(PeriodoCoordinacion.desde.desc(), PeriodoCoordinacion.id)
    ).all()


# --- Tarifas ---


@dataclass
class LineaTarifa:
    tarifa: Tarifa
    vigente: bool  # la que aplica este mes


def tarifas_por_tipo(sesion: Session, mes: str | None = None) -> dict[str, list[LineaTarifa]]:
    mes = mes or mes_actual()
    resultado = {}
    for tipo in NOMBRES_TARIFA:
        todas = sesion.scalars(select(Tarifa).where(Tarifa.tipo == tipo).order_by(Tarifa.vigente_desde.desc())).all()
        actual = next((t for t in todas if t.vigente_desde <= mes), None)
        resultado[tipo] = [LineaTarifa(t, t is actual) for t in todas]
    return resultado


def mes_abierto(sesion: Session, mes: str) -> bool:
    return sesion.scalars(select(Pago.id).where(Pago.mes == mes, Pago.concepto == "cuota")).first() is not None


def nueva_tarifa(sesion: Session, tipo: str, texto_monto: str, desde: str, quien: Integrante | None) -> Tarifa:
    if tipo not in NOMBRES_TARIFA:
        raise ErrorCoordinacion("Elige qué tarifa cambia.")
    monto = leer_monto(texto_monto)
    if monto <= 0:
        raise ErrorCoordinacion("El monto debe ser mayor que cero.")
    desde = (desde or "").strip()
    if not es_mes_valido(desde):
        raise ErrorCoordinacion("Elige el mes desde el que aplica.")
    if mes_cerrado(sesion, desde) or mes_abierto(sesion, desde):
        raise ErrorCoordinacion(
            f"{nombre_mes(desde).capitalize()} ya está abierto: el cambio debe aplicar desde un mes que todavía no se ha abierto."
        )
    existente = sesion.scalars(select(Tarifa).where(Tarifa.tipo == tipo, Tarifa.vigente_desde == desde)).first()
    if existente is not None:
        # Ese mes aún no se abrió: nada la ha usado, se corrige el monto
        if existente.monto == monto:
            raise ErrorCoordinacion("Esa tarifa ya tiene ese monto desde ese mes.")
        antes = existente.monto
        existente.monto = monto
        tarifa = existente
        detalle = f"{NOMBRES_TARIFA[tipo]} desde {nombre_mes(desde)}: Q{antes} → Q{monto}"
    else:
        tarifa = Tarifa(tipo=tipo, monto=monto, vigente_desde=desde)
        sesion.add(tarifa)
        detalle = f"{NOMBRES_TARIFA[tipo]}: Q{monto} desde {nombre_mes(desde)}"
    sesion.flush()
    _anotar(sesion, quien, "cambiar_tarifa", "tarifas", tarifa.id, detalle)
    sesion.commit()
    return tarifa


# --- Bitácora ---

NOMBRES_ACCION = {
    "entrada": "Entrada al sistema",
    "entrada_fallida": "Entrada fallida",
    "carga_inicial": "Carga inicial",
    "contrasena_inicial": "Contraseña inicial",
    "cambio_contrasena": "Cambio de contraseña (Mi perfil)",
    "restablecer_contrasena": "Contraseña restablecida",
    "editar": "Edición (carga)",
    "crear_integrante": "Integrante creado",
    "editar_integrante": "Integrante editado",
    "asignar_comision": "Comisión asignada",
    "quitar_comision": "Comisión quitada",
    "desactivar_integrante": "Integrante desactivado",
    "reactivar_integrante": "Integrante reactivado",
    "relevo_coordinacion": "Relevo de coordinación",
    "cambiar_tarifa": "Cambio de tarifa",
    "abrir_mes": "Mes abierto",
    "ajustar_cuota": "Cuota ajustada",
    "agregar_huesped": "Huésped agregado",
    "anular_huesped": "Huésped anulado",
    "marcar_recibido": "Pago recibido",
    "deshacer_recibido": "Recibido deshecho",
    "comprobar_pago": "Pago comprobado",
    "huesped_pagado": "Huésped pagado",
    "emitir_recibo": "Recibo emitido",
    "anular_recibo": "Recibo anulado",
    "enviar_whatsapp": "Recibo enviado por WhatsApp",
    "registrar_atrasado": "Pago atrasado registrado",
    "comprobar_atrasado": "Pago atrasado comprobado",
    "deshacer_atrasado": "Pago atrasado deshecho",
    "agregar_egreso": "Egreso agregado",
    "anular_egreso": "Egreso anulado",
    "registrar_deposito": "Depósito registrado",
    "devolver_deposito": "Depósito devuelto",
    "anular_deposito": "Depósito anulado",
    "cerrar_mes": "Mes cerrado",
    "reabrir_mes": "Mes reabierto",
    "publicar": "Publicado",
    "editar_publicacion": "Publicación editada",
    "cambiar_estado": "Cambio de estado",
    "archivar_publicacion": "Publicación archivada",
    "restaurar_publicacion": "Publicación mostrada de nuevo",
    "subir_reglamento": "Reglamento actualizado",
}
POR_PAGINA = 50


def nombre_accion(accion: str) -> str:
    return NOMBRES_ACCION.get(accion, accion.replace("_", " ").capitalize())


@dataclass
class PaginaBitacora:
    registros: list[Bitacora]
    total: int
    pagina: int

    @property
    def paginas(self) -> int:
        return max(1, -(-self.total // POR_PAGINA))


def acciones_usadas(sesion: Session) -> list[str]:
    acciones = sesion.scalars(select(Bitacora.accion).distinct()).all()
    return sorted(acciones, key=nombre_accion)


def buscar_bitacora(sesion: Session, mes: str = "", accion: str = "", pagina: int = 1) -> PaginaBitacora:
    consulta = select(Bitacora)
    if mes and es_mes_valido(mes):
        inicio = datetime(int(mes[:4]), int(mes[5:]), 1)
        siguiente = mover_mes(mes, 1)
        fin = datetime(int(siguiente[:4]), int(siguiente[5:]), 1)
        consulta = consulta.where(Bitacora.fecha >= inicio, Bitacora.fecha < fin)
    if accion:
        consulta = consulta.where(Bitacora.accion == accion)
    total = sesion.scalar(select(func.count()).select_from(consulta.subquery()))
    pagina = max(1, pagina)
    registros = sesion.scalars(
        consulta.order_by(Bitacora.fecha.desc(), Bitacora.id.desc()).offset((pagina - 1) * POR_PAGINA).limit(POR_PAGINA)
    ).all()
    return PaginaBitacora(registros, total, pagina)
