"""Egresos por categoría y depósitos (S3-01, HU-08).

- Egresos con las mismas categorías y servicios del acta del cuadre.
- Depósitos de ingreso y de llaves: cuentan como ingreso del mes en que se pagan.
- Al devolver un depósito se crea solo el egreso "Devolución de depósito".
- Nada se borra: egresos y depósitos con error se anulan con motivo.
"""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.finanzas_mes import (
    CERO,
    METODOS,
    ErrorFinanzas,
    guardar_comprobante,
    leer_monto,
    mes_actual,
    mes_cerrado,
    nombre_mes,
)
from app.modelos import Bitacora, Deposito, Egreso, Integrante
from app.modelos.tipos import ahora

# Orden y nombres como en el acta del cuadre
CATEGORIAS = {
    "servicios": "Servicios",
    "infraestructura": "Infraestructura",
    "proyectos": "Proyectos",
    "devolucion_deposito": "Devolución de depósito",
}
SERVICIOS = {
    "energia": "Energía eléctrica",
    "agua": "Agua potable",
    "basura": "Basura",
    "internet": "Internet",
    "tarjeta_debito": "Tarjeta de débito",
}
TIPOS_DEPOSITO = {"ingreso": "Depósito de ingreso", "llaves": "Depósito de llaves"}


def _anotar(sesion, quien, accion, tabla, registro_id, detalle):
    sesion.add(
        Bitacora(
            integrante_id=quien.id if quien else None,
            accion=accion,
            tabla=tabla,
            registro_id=registro_id,
            detalle=detalle,
        )
    )


def _exigir_mes_abierto(sesion: Session, mes: str) -> None:
    if mes_cerrado(sesion, mes):
        raise ErrorFinanzas(f"El mes de {nombre_mes(mes)} ya está cerrado y no acepta cambios.")


def _mes_de(fecha: date) -> str:
    return mes_actual(fecha)


def leer_fecha(texto: str) -> date:
    try:
        return date.fromisoformat((texto or "").strip())
    except ValueError:
        raise ErrorFinanzas("Escribe la fecha completa (día, mes y año).") from None


def _monto_positivo(texto: str) -> Decimal:
    monto = leer_monto(texto)
    if monto <= 0:
        raise ErrorFinanzas("El monto debe ser mayor que cero.")
    return monto


# --- Egresos ---


def agregar_egreso(
    sesion: Session,
    mes: str,
    categoria: str,
    servicio: str | None,
    concepto: str,
    texto_monto: str,
    texto_fecha: str,
    archivo: bytes | None,
    quien: Integrante | None,
) -> Egreso:
    _exigir_mes_abierto(sesion, mes)
    if categoria not in CATEGORIAS or categoria == "devolucion_deposito":
        # Las devoluciones se registran desde Depósitos, para no contarlas dos veces
        raise ErrorFinanzas("Elige la categoría: Servicios, Infraestructura o Proyectos.")
    servicio = servicio or None
    concepto = " ".join((concepto or "").split())
    if categoria == "servicios":
        if servicio not in SERVICIOS:
            raise ErrorFinanzas("Elige cuál servicio se pagó.")
        concepto = concepto or SERVICIOS[servicio]
    else:
        servicio = None
        if not concepto:
            raise ErrorFinanzas("Escribe el concepto del egreso, por ejemplo «Materiales para reparación».")
    if len(concepto) > 200:
        raise ErrorFinanzas("El concepto es demasiado largo.")
    monto = _monto_positivo(texto_monto)
    fecha = leer_fecha(texto_fecha)
    comprobante = guardar_comprobante(sesion, archivo, quien)

    egreso = Egreso(
        mes=mes,
        categoria=categoria,
        servicio=servicio,
        concepto=concepto,
        monto=monto,
        fecha=fecha,
        comprobante_id=comprobante.id if comprobante else None,
        registrado_por_id=quien.id if quien else None,
    )
    sesion.add(egreso)
    sesion.flush()
    _anotar(sesion, quien, "agregar_egreso", "egresos", egreso.id, f"{CATEGORIAS[categoria]}: {concepto}, Q{monto}")
    sesion.commit()
    return egreso


def anular_egreso(sesion: Session, egreso_id: int, motivo: str, quien: Integrante | None) -> Egreso:
    egreso = sesion.get(Egreso, egreso_id)
    if egreso is None:
        raise ErrorFinanzas("Ese egreso no existe.")
    _exigir_mes_abierto(sesion, egreso.mes)
    if egreso.anulado:
        raise ErrorFinanzas("Ese egreso ya estaba anulado.")
    motivo = (motivo or "").strip()
    if not motivo:
        raise ErrorFinanzas("Escribe el motivo para anular el egreso.")

    egreso.anulado = True
    egreso.motivo_anulacion = motivo
    egreso.anulado_por_id = quien.id if quien else None
    if egreso.deposito:
        # Anular la devolución: el depósito vuelve a estar vigente
        deposito = egreso.deposito
        deposito.devuelto = False
        deposito.fecha_devolucion = None
        deposito.monto_devuelto = None
    _anotar(sesion, quien, "anular_egreso", "egresos", egreso.id, f"{egreso.concepto}, Q{egreso.monto}. Motivo: {motivo}")
    sesion.commit()
    return egreso


@dataclass
class GrupoEgresos:
    clave: str
    nombre: str
    egresos: list[Egreso]

    @property
    def total(self) -> Decimal:
        return sum((e.monto for e in self.egresos if not e.anulado), CERO)


@dataclass
class ResumenEgresos:
    mes: str
    cerrado: bool
    grupos: list[GrupoEgresos]

    @property
    def total(self) -> Decimal:
        return sum((g.total for g in self.grupos), CERO)


def resumen_egresos(sesion: Session, mes: str) -> ResumenEgresos:
    egresos = sesion.scalars(select(Egreso).where(Egreso.mes == mes).order_by(Egreso.fecha, Egreso.id)).all()
    orden_servicio = list(SERVICIOS)
    grupos = []
    for clave, nombre in CATEGORIAS.items():
        del_grupo = [e for e in egresos if e.categoria == clave]
        if clave == "servicios":
            del_grupo.sort(key=lambda e: (orden_servicio.index(e.servicio) if e.servicio in SERVICIOS else 99, e.id))
        grupos.append(GrupoEgresos(clave, nombre, del_grupo))
    return ResumenEgresos(mes=mes, cerrado=mes_cerrado(sesion, mes), grupos=grupos)


# --- Depósitos ---


def registrar_deposito(
    sesion: Session,
    integrante_id: int,
    concepto: str,
    texto_monto: str,
    texto_fecha: str,
    metodo: str,
    quien: Integrante | None,
) -> Deposito:
    """El integrante paga su depósito: cuenta como ingreso del mes de la fecha."""
    integrante = sesion.get(Integrante, integrante_id) if integrante_id else None
    if integrante is None:
        raise ErrorFinanzas("Elige el integrante.")
    if concepto not in TIPOS_DEPOSITO:
        raise ErrorFinanzas("Elige si es depósito de ingreso o de llaves.")
    if metodo not in METODOS:
        raise ErrorFinanzas("Elige el método: depósito o efectivo.")
    monto = _monto_positivo(texto_monto)
    fecha = leer_fecha(texto_fecha)
    mes = _mes_de(fecha)
    _exigir_mes_abierto(sesion, mes)

    deposito = Deposito(
        integrante_id=integrante.id,
        concepto=concepto,
        monto=monto,
        fecha=fecha,
        mes=mes,
        metodo=metodo,
        registrado_por_id=quien.id if quien else None,
    )
    sesion.add(deposito)
    sesion.flush()
    _anotar(
        sesion, quien, "registrar_deposito", "depositos", deposito.id,
        f"{TIPOS_DEPOSITO[concepto]} de {integrante.nombre}: Q{monto} ({nombre_mes(mes)})",
    )
    sesion.commit()
    return deposito


def devolver_deposito(
    sesion: Session, deposito_id: int, texto_monto: str, texto_fecha: str, quien: Integrante | None
) -> Egreso:
    """Devuelve un depósito (todo o una parte) y crea su egreso en el mes de la devolución."""
    deposito = sesion.get(Deposito, deposito_id)
    if deposito is None or deposito.anulado:
        raise ErrorFinanzas("Ese depósito no existe.")
    if deposito.devuelto:
        raise ErrorFinanzas("Ese depósito ya se devolvió.")
    monto = _monto_positivo(texto_monto)
    if monto > deposito.monto:
        raise ErrorFinanzas(f"No se puede devolver más de lo depositado (Q{deposito.monto}).")
    fecha = leer_fecha(texto_fecha)
    mes = _mes_de(fecha)
    _exigir_mes_abierto(sesion, mes)

    deposito.devuelto = True
    deposito.fecha_devolucion = fecha
    deposito.monto_devuelto = monto
    # Como en el acta: "Claudia Chac" o "Claudia Chac (llaves)"
    concepto = deposito.integrante.nombre + (" (llaves)" if deposito.concepto == "llaves" else "")
    egreso = Egreso(
        mes=mes,
        categoria="devolucion_deposito",
        concepto=concepto,
        monto=monto,
        fecha=fecha,
        deposito_id=deposito.id,
        registrado_por_id=quien.id if quien else None,
    )
    sesion.add(egreso)
    sesion.flush()
    parte = "" if monto == deposito.monto else f" de Q{deposito.monto}"
    _anotar(
        sesion, quien, "devolver_deposito", "depositos", deposito.id,
        f"Se devolvió Q{monto}{parte} a {deposito.integrante.nombre} (egreso {egreso.id})",
    )
    sesion.commit()
    return egreso


def anular_deposito(sesion: Session, deposito_id: int, motivo: str, quien: Integrante | None) -> Deposito:
    deposito = sesion.get(Deposito, deposito_id)
    if deposito is None:
        raise ErrorFinanzas("Ese depósito no existe.")
    if deposito.anulado:
        raise ErrorFinanzas("Ese depósito ya estaba anulado.")
    if deposito.devuelto:
        raise ErrorFinanzas("Ese depósito ya se devolvió; primero anula el egreso de la devolución.")
    _exigir_mes_abierto(sesion, deposito.mes)
    motivo = (motivo or "").strip()
    if not motivo:
        raise ErrorFinanzas("Escribe el motivo para anular el depósito.")

    deposito.anulado = True
    deposito.motivo_anulacion = motivo
    _anotar(sesion, quien, "anular_deposito", "depositos", deposito.id, f"Q{deposito.monto}. Motivo: {motivo}")
    sesion.commit()
    return deposito


@dataclass
class ResumenDepositos:
    vigentes: list[Deposito]
    devueltos: list[Deposito]
    anulados: list[Deposito]

    @property
    def total_vigente(self) -> Decimal:
        """Lo que habría que devolver si todos salieran."""
        return sum((d.monto for d in self.vigentes), CERO)


def resumen_depositos(sesion: Session) -> ResumenDepositos:
    todos = sesion.scalars(
        select(Deposito).join(Deposito.integrante).order_by(Integrante.nombre, Deposito.fecha)
    ).all()
    return ResumenDepositos(
        vigentes=[d for d in todos if not d.anulado and not d.devuelto],
        devueltos=[d for d in todos if not d.anulado and d.devuelto],
        anulados=[d for d in todos if d.anulado],
    )


def depositos_del_mes(sesion: Session, mes: str) -> list[Deposito]:
    """Depósitos pagados en el mes (ingresos para el cuadre)."""
    return sesion.scalars(
        select(Deposito).where(Deposito.mes == mes, Deposito.anulado.is_(False)).order_by(Deposito.fecha)
    ).all()


def hoy() -> date:
    return ahora().date()
