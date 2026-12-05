"""Reglas de la pantalla del mes de Finanzas (S2-01, HU-04).

- Cada integrante activo tiene un pago de cuota por mes ("abrir el mes").
- Los huéspedes se guardan aparte: por noches (noches × tarifa) o por mes completo.
- Total del integrante = cuota + sus huéspedes no anulados.
- Las sumas se hacen en Python con Decimal, nunca con float.
- Un mes con cierre no acepta cambios.
"""

import re
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modelos import Bitacora, CierreMes, Huesped, Integrante, Pago, Tarifa

CERO = Decimal("0.00")
FORMATO_MES = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
NOMBRES_MES = [
    "enero", "febrero", "marzo", "abril", "mayo", "junio",
    "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre",
]


class ErrorFinanzas(Exception):
    """Algo no se puede hacer; el mensaje se muestra tal cual en la pantalla."""


# --- Meses ---


def mes_actual(hoy: date | None = None) -> str:
    hoy = hoy or date.today()
    return f"{hoy.year:04d}-{hoy.month:02d}"


def es_mes_valido(mes: str) -> bool:
    return bool(FORMATO_MES.match(mes))


def mover_mes(mes: str, pasos: int) -> str:
    anio, numero = int(mes[:4]), int(mes[5:])
    total = anio * 12 + (numero - 1) + pasos
    return f"{total // 12:04d}-{total % 12 + 1:02d}"


def nombre_mes(mes: str) -> str:
    """'2026-07' -> 'julio 2026'."""
    return f"{NOMBRES_MES[int(mes[5:]) - 1]} {mes[:4]}"


def mes_cerrado(sesion: Session, mes: str) -> bool:
    return sesion.scalars(select(CierreMes.id).where(CierreMes.mes == mes)).first() is not None


def _exigir_mes_abierto_para_cambios(sesion: Session, mes: str) -> None:
    if mes_cerrado(sesion, mes):
        raise ErrorFinanzas(f"El mes de {nombre_mes(mes)} ya está cerrado y no acepta cambios.")


# --- Tarifas ---


def tarifa_vigente(sesion: Session, tipo: str, mes: str) -> Decimal:
    """La tarifa más reciente cuyo 'vigente_desde' es igual o anterior al mes."""
    tarifa = sesion.scalars(
        select(Tarifa)
        .where(Tarifa.tipo == tipo, Tarifa.vigente_desde <= mes)
        .order_by(Tarifa.vigente_desde.desc())
    ).first()
    if tarifa is None:
        raise ErrorFinanzas(f"No hay tarifa de «{tipo}» para {nombre_mes(mes)}.")
    return tarifa.monto


def leer_monto(texto: str) -> Decimal:
    """'100', '100.5', 'Q 1,200.00' -> Decimal con 2 decimales."""
    limpio = (texto or "").replace("Q", "").replace(",", "").strip()
    try:
        monto = Decimal(limpio)
    except InvalidOperation:
        raise ErrorFinanzas("Escribe el monto con números, por ejemplo 100 o 100.50.") from None
    if not monto.is_finite() or monto < 0:
        raise ErrorFinanzas("El monto no puede ser negativo.")
    if monto != monto.quantize(Decimal("0.01")):
        raise ErrorFinanzas("El monto solo puede tener 2 decimales.")
    return monto.quantize(Decimal("0.01"))


# --- Bitácora ---


def _anotar(sesion, quien: Integrante | None, accion: str, tabla: str, registro_id: int, detalle: str):
    sesion.add(
        Bitacora(
            integrante_id=quien.id if quien else None,
            accion=accion,
            tabla=tabla,
            registro_id=registro_id,
            detalle=detalle,
        )
    )


# --- Abrir el mes ---


def abrir_mes(sesion: Session, mes: str, quien: Integrante | None) -> int:
    """Crea el pago de cuota de cada integrante activo que aún no lo tenga.

    Devuelve cuántos pagos nuevos se crearon (0 si ya estaba abierto).
    """
    _exigir_mes_abierto_para_cambios(sesion, mes)
    cuota = tarifa_vigente(sesion, "cuota", mes)

    con_pago = set(
        sesion.scalars(
            select(Pago.integrante_id).where(
                Pago.mes == mes, Pago.mes_corresponde == mes, Pago.concepto == "cuota"
            )
        )
    )
    activos = sesion.scalars(select(Integrante).where(Integrante.activo.is_(True))).all()
    nuevos = [i for i in activos if i.id not in con_pago]

    for integrante in nuevos:
        pago = Pago(
            integrante_id=integrante.id,
            mes=mes,
            mes_corresponde=mes,
            concepto="cuota",
            monto_esperado=cuota,
        )
        sesion.add(pago)
        sesion.flush()
        _anotar(sesion, quien, "abrir_mes", "pagos", pago.id, f"Cuota {mes} de {integrante.usuario}: Q{cuota}")

    sesion.commit()
    return len(nuevos)


# --- Cuota distinta para una persona ---


def ajustar_cuota(sesion: Session, pago_id: int, texto_monto: str, motivo: str, quien: Integrante | None) -> Pago:
    """Cambia la cuota de una persona en un mes (permiso especial, ingreso a mitad de mes)."""
    pago = sesion.get(Pago, pago_id)
    if pago is None or pago.concepto != "cuota":
        raise ErrorFinanzas("Ese pago no existe.")
    _exigir_mes_abierto_para_cambios(sesion, pago.mes)
    if pago.estado != "pendiente":
        raise ErrorFinanzas("Solo se puede cambiar la cuota mientras el pago está pendiente.")
    motivo = (motivo or "").strip()
    if not motivo:
        raise ErrorFinanzas("Escribe el motivo del cambio de cuota.")

    nuevo = leer_monto(texto_monto)
    anterior = pago.monto_esperado
    if nuevo == anterior:
        raise ErrorFinanzas("La cuota nueva es igual a la actual.")
    pago.monto_esperado = nuevo
    pago.nota = motivo
    _anotar(sesion, quien, "ajustar_cuota", "pagos", pago.id, f"Q{anterior} -> Q{nuevo}. Motivo: {motivo}")
    sesion.commit()
    return pago


# --- Huéspedes ---


def agregar_huesped(
    sesion: Session,
    mes: str,
    nombre: str,
    anfitrion_id: int | None,
    noches: int | None,
    mes_completo: bool,
    quien: Integrante | None,
) -> Huesped:
    """Registra un huésped: por noches (noches × Q30) o por mes completo (Q350)."""
    _exigir_mes_abierto_para_cambios(sesion, mes)
    nombre = " ".join((nombre or "").split())
    if not nombre:
        raise ErrorFinanzas("Escribe el nombre del huésped.")

    if anfitrion_id is not None:
        anfitrion = sesion.get(Integrante, anfitrion_id)
        if anfitrion is None:
            raise ErrorFinanzas("El anfitrión no existe.")

    if mes_completo:
        monto = tarifa_vigente(sesion, "huesped_mes", mes)
        noches = None
    else:
        if not noches or noches < 1:
            raise ErrorFinanzas("Escribe cuántas noches se quedó (1 o más), o marca «mes completo».")
        if noches > 31:
            raise ErrorFinanzas("Un mes no tiene más de 31 noches; usa «mes completo».")
        monto = tarifa_vigente(sesion, "huesped", mes) * noches

    huesped = Huesped(
        mes=mes,
        anfitrion_id=anfitrion_id,
        nombre_huesped=nombre,
        noches=noches,
        monto=monto,
        registrado_por_id=quien.id if quien else None,
    )
    sesion.add(huesped)
    sesion.flush()
    forma = "mes completo" if mes_completo else f"{noches} noche(s)"
    _anotar(sesion, quien, "agregar_huesped", "huespedes", huesped.id, f"{nombre}, {forma}: Q{monto}")
    sesion.commit()
    return huesped


def anular_huesped(sesion: Session, huesped_id: int, motivo: str, quien: Integrante | None) -> Huesped:
    huesped = sesion.get(Huesped, huesped_id)
    if huesped is None:
        raise ErrorFinanzas("Ese huésped no existe.")
    _exigir_mes_abierto_para_cambios(sesion, huesped.mes)
    if huesped.anulado:
        raise ErrorFinanzas("Ese huésped ya estaba anulado.")
    motivo = (motivo or "").strip()
    if not motivo:
        raise ErrorFinanzas("Escribe el motivo para anular al huésped.")

    huesped.anulado = True
    huesped.motivo_anulacion = motivo
    _anotar(sesion, quien, "anular_huesped", "huespedes", huesped.id, f"{huesped.nombre_huesped}. Motivo: {motivo}")
    sesion.commit()
    return huesped


# --- Resumen para la pantalla ---


@dataclass
class FilaIntegrante:
    integrante: Integrante
    pago: Pago
    huespedes: list[Huesped] = field(default_factory=list)  # incluye anulados, para verlos

    @property
    def huespedes_vigentes(self) -> list[Huesped]:
        return [h for h in self.huespedes if not h.anulado]

    @property
    def total_huespedes(self) -> Decimal:
        return sum((h.monto for h in self.huespedes_vigentes), CERO)

    @property
    def noches(self) -> int:
        return sum(h.noches or 0 for h in self.huespedes_vigentes)

    @property
    def total(self) -> Decimal:
        return self.pago.monto_esperado + self.total_huespedes


@dataclass
class ResumenMes:
    mes: str
    cerrado: bool
    filas: list[FilaIntegrante]
    sin_anfitrion: list[Huesped]
    cuota_vigente: Decimal | None
    activos_sin_pago: int

    @property
    def abierto(self) -> bool:
        return bool(self.filas)

    @property
    def total_cuotas(self) -> Decimal:
        return sum((f.pago.monto_esperado for f in self.filas), CERO)

    @property
    def total_huespedes(self) -> Decimal:
        con_anfitrion = sum((f.total_huespedes for f in self.filas), CERO)
        directos = sum((h.monto for h in self.sin_anfitrion if not h.anulado), CERO)
        return con_anfitrion + directos

    @property
    def total_sin_anfitrion(self) -> Decimal:
        return sum((h.monto for h in self.sin_anfitrion if not h.anulado), CERO)

    @property
    def total(self) -> Decimal:
        return self.total_cuotas + self.total_huespedes


def resumen_mes(sesion: Session, mes: str) -> ResumenMes:
    pagos = sesion.scalars(
        select(Pago)
        .join(Pago.integrante)
        .where(Pago.mes == mes, Pago.mes_corresponde == mes, Pago.concepto == "cuota")
        .order_by(Integrante.nombre)
    ).all()
    huespedes = sesion.scalars(select(Huesped).where(Huesped.mes == mes).order_by(Huesped.id)).all()

    filas = {p.integrante_id: FilaIntegrante(integrante=p.integrante, pago=p) for p in pagos}
    sin_anfitrion = []
    for h in huespedes:
        if h.anfitrion_id in filas:
            filas[h.anfitrion_id].huespedes.append(h)
        else:
            # Sin anfitrión, o con un anfitrión que ya no tiene cuota este mes
            sin_anfitrion.append(h)

    activos = set(sesion.scalars(select(Integrante.id).where(Integrante.activo.is_(True))))
    try:
        cuota = tarifa_vigente(sesion, "cuota", mes)
    except ErrorFinanzas:
        cuota = None

    return ResumenMes(
        mes=mes,
        cerrado=mes_cerrado(sesion, mes),
        filas=list(filas.values()),
        sin_anfitrion=sin_anfitrion,
        cuota_vigente=cuota,
        activos_sin_pago=len(activos - set(filas)),
    )


def fila_de(sesion: Session, mes: str, integrante_id: int) -> FilaIntegrante | None:
    """La fila de un integrante (para actualizar solo esa parte de la pantalla)."""
    for fila in resumen_mes(sesion, mes).filas:
        if fila.integrante.id == integrante_id:
            return fila
    return None
