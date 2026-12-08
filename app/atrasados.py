"""Pagos atrasados con y sin mora (S3-02, HU-12).

- Se registran en el mes en que entra el dinero, indicando a qué mes corresponden.
- Mismos pasos que las cuotas: recibido -> comprobado (al comprobar sale el recibo).
- La mora (tarifa "mora", Q50 desde julio 2026) se cobra una sola vez por mes atrasado.
- Finanzas decide no cobrarla según lo autorizado en la reunión quincenal: debe
  escribir el motivo.
- Se puede pagar por partes: cada parte en un mes distinto.
- El recibo del atrasado es aparte del recibo de la cuota del mes.
"""

from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.finanzas_mes import (
    CERO,
    METODOS,
    ErrorFinanzas,
    _anotar,
    _exigir_mes_abierto_para_cambios,
    _revisar_metodo_y_boleta,
    es_mes_valido,
    fila_de,
    guardar_comprobante,
    leer_monto,
    nombre_mes,
    resumen_mes,
    tarifa_vigente,
)
from app.modelos import Integrante, Pago
from app.modelos.tipos import ahora
from app.recibos import emitir_recibo_de_atrasado


def _buscar(sesion: Session, integrante_id: int, mes: str, mes_corresponde: str, concepto: str) -> Pago | None:
    return sesion.scalars(
        select(Pago).where(
            Pago.integrante_id == integrante_id,
            Pago.mes == mes,
            Pago.mes_corresponde == mes_corresponde,
            Pago.concepto == concepto,
        )
    ).first()


def mora_de(sesion: Session, pago: Pago) -> Pago | None:
    """La mora que va junto con un pago atrasado (mismo integrante y meses)."""
    return _buscar(sesion, pago.integrante_id, pago.mes, pago.mes_corresponde, "mora")


def mora_ya_cobrada(sesion: Session, integrante_id: int, mes_corresponde: str) -> bool:
    """La mora se cobra una sola vez por cada mes atrasado."""
    return (
        sesion.scalars(
            select(Pago.id).where(
                Pago.integrante_id == integrante_id,
                Pago.mes_corresponde == mes_corresponde,
                Pago.concepto == "mora",
                Pago.estado != "pendiente",
            )
        ).first()
        is not None
    )


def deuda_de(sesion: Session, integrante_id: int, mes_corresponde: str) -> Decimal | None:
    """Lo que le falta pagar de ese mes. None si ese mes no está en el sistema."""
    fila = fila_de(sesion, mes_corresponde, integrante_id)
    if fila is None:
        return None
    return max(fila.saldo, CERO)


@dataclass
class Deuda:
    integrante: Integrante
    mes: str
    saldo: Decimal


def deudas_anteriores(sesion: Session, mes: str) -> list[Deuda]:
    """Saldos pendientes de los meses anteriores a `mes` (los que el sistema conoce)."""
    meses = sesion.scalars(
        select(Pago.mes)
        .where(Pago.concepto == "cuota", Pago.mes == Pago.mes_corresponde, Pago.mes < mes)
        .distinct()
        .order_by(Pago.mes)
    ).all()
    deudas = []
    for anterior in meses:
        for fila in resumen_mes(sesion, anterior).filas:
            if fila.saldo > 0:
                deudas.append(Deuda(fila.integrante, anterior, fila.saldo))
    deudas.sort(key=lambda d: (d.integrante.nombre, d.mes))
    return deudas


def registrar_atrasado(
    sesion: Session,
    mes: str,
    integrante_id: int,
    mes_corresponde: str,
    texto_monto: str,
    metodo: str,
    boleta: str | None,
    imagen: bytes | None,
    cobrar_mora: bool,
    motivo_sin_mora: str,
    quien: Integrante | None,
) -> Pago:
    """Paso 1: llegó el dinero de un mes atrasado. Queda como "recibido"."""
    _exigir_mes_abierto_para_cambios(sesion, mes)
    integrante = sesion.get(Integrante, integrante_id) if integrante_id else None
    if integrante is None:
        raise ErrorFinanzas("Elige el integrante.")
    if not es_mes_valido(mes_corresponde or ""):
        raise ErrorFinanzas("Elige el mes al que corresponde el pago atrasado.")
    if mes_corresponde >= mes:
        raise ErrorFinanzas(f"El pago atrasado debe ser de un mes anterior a {nombre_mes(mes)}.")
    del_mes = nombre_mes(mes_corresponde)

    monto = leer_monto(texto_monto)
    if monto <= 0:
        raise ErrorFinanzas("El monto pagado debe ser mayor que cero.")
    deuda = deuda_de(sesion, integrante.id, mes_corresponde)
    if deuda is not None:
        # El mes está en el sistema: no se puede pagar más de lo que debe
        if deuda <= 0:
            raise ErrorFinanzas(f"{integrante.nombre} no tiene saldo pendiente de {del_mes}.")
        if monto > deuda:
            raise ErrorFinanzas(f"{integrante.nombre} debe Q{deuda} de {del_mes}; no se puede recibir más.")

    boleta = _revisar_metodo_y_boleta(metodo, boleta, imagen)

    ya_cobrada = mora_ya_cobrada(sesion, integrante.id, mes_corresponde)
    motivo_sin_mora = " ".join((motivo_sin_mora or "").split())
    if cobrar_mora and ya_cobrada:
        raise ErrorFinanzas(f"La mora de {del_mes} ya se le cobró a {integrante.nombre}: solo se cobra una vez por mes.")
    if not cobrar_mora and not ya_cobrada and not motivo_sin_mora:
        raise ErrorFinanzas("Escribe el motivo para no cobrar la mora (por ejemplo, «autorizado en la reunión del 15/07»).")
    if len(motivo_sin_mora) > 200:
        raise ErrorFinanzas("El motivo es demasiado largo.")

    pago = _buscar(sesion, integrante.id, mes, mes_corresponde, "atrasado")
    if pago is not None and pago.estado != "pendiente":
        raise ErrorFinanzas(
            f"Ya hay un pago atrasado de {del_mes} de {integrante.nombre} en este mes. "
            "Si el monto cambió, deshaz el recibido y regístralo otra vez con el total."
        )
    if pago is None:
        # Un registro deshecho (pendiente) se vuelve a usar: no se borra nada
        pago = Pago(integrante_id=integrante.id, mes=mes, mes_corresponde=mes_corresponde, concepto="atrasado")
        sesion.add(pago)

    comprobante = guardar_comprobante(sesion, imagen, quien)
    momento = ahora()
    pago.monto_esperado = monto
    pago.monto_pagado = monto
    pago.metodo = metodo
    pago.boleta = boleta
    pago.comprobante_id = comprobante.id if comprobante else None
    pago.estado = "recibido"
    pago.recibido_por_id = quien.id if quien else None
    pago.fecha_recibido = momento
    pago.validado_por_id = None
    pago.fecha_validacion = None
    if cobrar_mora:
        pago.nota = None
    elif ya_cobrada:
        pago.nota = f"La mora de {del_mes} ya se cobró en un pago anterior."
    else:
        pago.nota = f"Sin mora: {motivo_sin_mora}"

    if cobrar_mora:
        monto_mora = tarifa_vigente(sesion, "mora", mes)
        mora = _buscar(sesion, integrante.id, mes, mes_corresponde, "mora")
        if mora is None:
            mora = Pago(integrante_id=integrante.id, mes=mes, mes_corresponde=mes_corresponde, concepto="mora")
            sesion.add(mora)
        mora.monto_esperado = monto_mora
        mora.monto_pagado = monto_mora
        mora.metodo = metodo
        mora.boleta = boleta
        mora.comprobante_id = pago.comprobante_id
        mora.estado = "recibido"
        mora.recibido_por_id = quien.id if quien else None
        mora.fecha_recibido = momento
        mora.validado_por_id = None
        mora.fecha_validacion = None

    sesion.flush()
    detalle = f"{integrante.nombre}, {del_mes}: Q{monto} en {METODOS[metodo]}"
    detalle += f" + mora Q{monto_mora}" if cobrar_mora else f" ({pago.nota})"
    _anotar(sesion, quien, "registrar_atrasado", "pagos", pago.id, detalle)
    sesion.commit()
    return pago


def _pago_atrasado(sesion: Session, pago_id: int) -> Pago:
    pago = sesion.get(Pago, pago_id)
    if pago is None or pago.concepto != "atrasado":
        raise ErrorFinanzas("Ese pago no existe.")
    _exigir_mes_abierto_para_cambios(sesion, pago.mes)
    return pago


def recalcular_huespedes(sesion: Session, integrante_id: int, mes: str) -> None:
    """Marca como pagados los huéspedes del mes que alcanzan a cubrirse con lo
    comprobado (cuota del mes + pagos atrasados de ese mes). Lo pagado cubre
    primero la cuota y después los huéspedes, en el orden en que se registraron."""
    fila = fila_de(sesion, mes, integrante_id)
    if fila is None:
        return
    comprobado = fila.pago.monto_pagado if fila.pago.estado == "comprobado" else CERO
    comprobado += sum((p.monto_pagado for p in fila.atrasados if p.estado == "comprobado"), CERO)
    disponible = comprobado - min(comprobado, fila.pago.monto_esperado)
    alcanza = True
    for huesped in fila.huespedes_vigentes:
        alcanza = alcanza and huesped.monto <= disponible
        huesped.pagado = alcanza
        if alcanza:
            disponible -= huesped.monto


def comprobar_atrasado(sesion: Session, pago_id: int, quien: Integrante | None) -> Pago:
    """Paso 2: se verificó el dinero. Emite el recibo (atrasado + mora)."""
    pago = _pago_atrasado(sesion, pago_id)
    if pago.estado == "pendiente":
        raise ErrorFinanzas("Primero hay que registrar el pago como recibido.")
    if pago.estado == "comprobado":
        raise ErrorFinanzas("Ese pago ya estaba comprobado.")

    momento = ahora()
    mora = mora_de(sesion, pago)
    for cobro in (pago, mora):
        if cobro is not None and cobro.estado == "recibido":
            cobro.estado = "comprobado"
            cobro.validado_por_id = quien.id if quien else None
            cobro.fecha_validacion = momento
    sesion.flush()
    recalcular_huespedes(sesion, pago.integrante_id, pago.mes_corresponde)
    _anotar(sesion, quien, "comprobar_atrasado", "pagos", pago.id, f"Q{pago.monto_pagado} comprobado")
    con_mora = mora if mora is not None and mora.estado == "comprobado" else None
    emitir_recibo_de_atrasado(sesion, pago, con_mora, deuda_de(sesion, pago.integrante_id, pago.mes_corresponde), quien)
    sesion.commit()
    return pago


def deshacer_atrasado(sesion: Session, pago_id: int, motivo: str, quien: Integrante | None) -> Pago:
    """Regresa a pendiente un pago atrasado registrado por error (con su mora)."""
    pago = _pago_atrasado(sesion, pago_id)
    if pago.estado == "comprobado":
        raise ErrorFinanzas("Un pago comprobado ya no se puede deshacer; anula su recibo primero.")
    if pago.estado != "recibido":
        raise ErrorFinanzas("Ese pago ya estaba deshecho.")
    motivo = (motivo or "").strip()
    if not motivo:
        raise ErrorFinanzas("Escribe el motivo para deshacer el recibido.")

    detalle = f"Se deshizo: Q{pago.monto_pagado} de {nombre_mes(pago.mes_corresponde)}"
    mora = mora_de(sesion, pago)
    for cobro in (pago, mora):
        if cobro is None or cobro.estado != "recibido":
            continue
        cobro.monto_pagado = CERO
        cobro.metodo = None
        cobro.boleta = None
        cobro.comprobante_id = None
        cobro.estado = "pendiente"
        cobro.recibido_por_id = None
        cobro.fecha_recibido = None
    if mora is not None:
        detalle += " (con su mora)"
    _anotar(sesion, quien, "deshacer_atrasado", "pagos", pago.id, f"{detalle}. Motivo: {motivo}")
    sesion.commit()
    return pago
