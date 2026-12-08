"""Reglas de la pantalla del mes de Finanzas (S2-01, HU-04).

- Cada integrante activo tiene un pago de cuota por mes ("abrir el mes").
- Los huéspedes se guardan aparte: por noches (noches × tarifa) o por mes completo.
- Total del integrante = cuota + sus huéspedes no anulados.
- Las sumas se hacen en Python con Decimal, nunca con float.
- Un mes con cierre no acepta cambios.

Pagos (S2-02, HU-05): pendiente -> recibido -> comprobado.
- Se puede pagar solo una parte: se comprueba lo que sí pagó y se muestra el saldo.
- Lo pagado cubre primero la cuota y después los huéspedes.
- Huéspedes sin anfitrión: un solo paso, "marcar pagado".

Pagos atrasados (S3-02, HU-12): ver app/atrasados.py. Aquí solo se toman en
cuenta para el saldo del mes original y para los totales del mes en que entran.
"""

import re
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.comprobantes import ImagenInvalida, preparar_comprobante
from app.modelos import Bitacora, CierreMes, Comprobante, Huesped, Integrante, Pago, Tarifa
from app.modelos.tipos import ahora
from app.recibos import emitir_recibo_de_huesped, emitir_recibo_de_pago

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


def cierre_vigente(sesion: Session, mes: str) -> CierreMes | None:
    """El cierre que bloquea el mes (los reabiertos ya no cuentan)."""
    return sesion.scalars(
        select(CierreMes).where(CierreMes.mes == mes, CierreMes.reabierto.is_(False))
    ).first()


def mes_cerrado(sesion: Session, mes: str) -> bool:
    return cierre_vigente(sesion, mes) is not None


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
    if huesped.pagado:
        raise ErrorFinanzas("Ese huésped ya está pagado; no se puede anular.")
    if huesped.anfitrion_id is not None:
        fila = fila_de(sesion, huesped.mes, huesped.anfitrion_id)
        if fila and fila.total - huesped.monto < fila.pagado:
            raise ErrorFinanzas(
                "El anfitrión ya pagó más de lo que quedaría a cobrar; "
                "primero deshaz el recibido de su pago."
            )
    motivo = (motivo or "").strip()
    if not motivo:
        raise ErrorFinanzas("Escribe el motivo para anular al huésped.")

    huesped.anulado = True
    huesped.motivo_anulacion = motivo
    _anotar(sesion, quien, "anular_huesped", "huespedes", huesped.id, f"{huesped.nombre_huesped}. Motivo: {motivo}")
    sesion.commit()
    return huesped


# --- Pagos: recibido y comprobado ---

METODOS = {"deposito": "depósito", "efectivo": "efectivo"}


def guardar_comprobante(sesion: Session, datos: bytes | None, quien: Integrante | None) -> Comprobante | None:
    """Guarda la foto o el PDF dentro de la base (sin commit). Sin archivo devuelve None."""
    if not datos:
        return None
    try:
        contenido, tipo = preparar_comprobante(datos)
    except ImagenInvalida as error:
        raise ErrorFinanzas(str(error)) from None
    comprobante = Comprobante(
        contenido=contenido,
        tipo=tipo,
        tamano=len(contenido),
        subido_por_id=quien.id if quien else None,
    )
    sesion.add(comprobante)
    sesion.flush()
    return comprobante


def _revisar_metodo_y_boleta(metodo: str, boleta: str | None, imagen: bytes | None) -> str | None:
    if metodo not in METODOS:
        raise ErrorFinanzas("Elige el método: depósito o efectivo.")
    boleta = " ".join((boleta or "").split()) or None
    if boleta and len(boleta) > 50:
        raise ErrorFinanzas("El número de boleta es demasiado largo.")
    if metodo == "deposito" and not boleta and not imagen:
        raise ErrorFinanzas("Para un depósito sube la foto de la boleta o escribe su número.")
    return boleta


def _fila_del_pago(sesion: Session, pago: Pago) -> "FilaIntegrante":
    fila = fila_de(sesion, pago.mes, pago.integrante_id)
    if fila is None or fila.pago.id != pago.id:
        raise ErrorFinanzas("Ese pago no existe.")
    return fila


def marcar_recibido(
    sesion: Session,
    pago_id: int,
    texto_monto: str,
    metodo: str,
    boleta: str | None,
    imagen: bytes | None,
    quien: Integrante | None,
) -> Pago:
    """Paso 1: llegó el dinero o el aviso del depósito."""
    pago = sesion.get(Pago, pago_id)
    if pago is None or pago.concepto != "cuota":
        raise ErrorFinanzas("Ese pago no existe.")
    _exigir_mes_abierto_para_cambios(sesion, pago.mes)
    if pago.estado != "pendiente":
        raise ErrorFinanzas("Ese pago ya estaba marcado como recibido.")

    fila = _fila_del_pago(sesion, pago)
    monto = leer_monto(texto_monto)
    if monto <= 0:
        raise ErrorFinanzas("El monto pagado debe ser mayor que cero.")
    tope = fila.total - fila.pagado_atrasado
    if monto > tope:
        raise ErrorFinanzas(f"El monto pagado no puede ser mayor que el total ({tope}).")
    boleta = _revisar_metodo_y_boleta(metodo, boleta, imagen)
    comprobante = guardar_comprobante(sesion, imagen, quien)

    pago.monto_pagado = monto
    pago.metodo = metodo
    pago.boleta = boleta
    pago.comprobante_id = comprobante.id if comprobante else None
    pago.estado = "recibido"
    pago.recibido_por_id = quien.id if quien else None
    pago.fecha_recibido = ahora()
    detalle = f"Q{monto} en {METODOS[metodo]}"
    if monto < fila.total:
        detalle += f" (parcial, saldo Q{fila.total - monto})"
    _anotar(sesion, quien, "marcar_recibido", "pagos", pago.id, detalle)
    sesion.commit()
    return pago


def deshacer_recibido(sesion: Session, pago_id: int, motivo: str, quien: Integrante | None) -> Pago:
    """Regresa a pendiente un pago marcado como recibido por error."""
    pago = sesion.get(Pago, pago_id)
    if pago is None or pago.concepto != "cuota":
        raise ErrorFinanzas("Ese pago no existe.")
    _exigir_mes_abierto_para_cambios(sesion, pago.mes)
    if pago.estado == "comprobado":
        raise ErrorFinanzas("Un pago comprobado ya no se puede deshacer.")
    if pago.estado != "recibido":
        raise ErrorFinanzas("Ese pago todavía está pendiente.")
    motivo = (motivo or "").strip()
    if not motivo:
        raise ErrorFinanzas("Escribe el motivo para deshacer el recibido.")

    # La imagen no se borra: queda en la tabla de comprobantes y en la bitácora
    detalle = (
        f"Se deshizo: Q{pago.monto_pagado} en {METODOS.get(pago.metodo, pago.metodo)}"
        f"{f', imagen {pago.comprobante_id}' if pago.comprobante_id else ''}. Motivo: {motivo}"
    )
    pago.monto_pagado = CERO
    pago.metodo = None
    pago.boleta = None
    pago.comprobante_id = None
    pago.estado = "pendiente"
    pago.recibido_por_id = None
    pago.fecha_recibido = None
    _anotar(sesion, quien, "deshacer_recibido", "pagos", pago.id, detalle)
    sesion.commit()
    return pago


def comprobar_pago(sesion: Session, pago_id: int, quien: Integrante | None) -> Pago:
    """Paso 2: se verificó el depósito o se contó el efectivo."""
    pago = sesion.get(Pago, pago_id)
    if pago is None or pago.concepto != "cuota":
        raise ErrorFinanzas("Ese pago no existe.")
    _exigir_mes_abierto_para_cambios(sesion, pago.mes)
    if pago.estado == "pendiente":
        raise ErrorFinanzas("Primero hay que marcar el pago como recibido.")
    if pago.estado == "comprobado":
        raise ErrorFinanzas("Ese pago ya estaba comprobado.")

    fila = _fila_del_pago(sesion, pago)
    pago.estado = "comprobado"
    pago.validado_por_id = quien.id if quien else None
    pago.fecha_validacion = ahora()
    # Lo pagado cubre primero la cuota; lo que sobra, a los huéspedes en orden
    for huesped in fila.huespedes_cubiertos:
        huesped.pagado = True
    _anotar(sesion, quien, "comprobar_pago", "pagos", pago.id, f"Q{pago.monto_pagado} comprobado")
    # HU-06: al comprobar se genera el recibo
    emitir_recibo_de_pago(sesion, fila, quien)
    sesion.commit()
    return pago


def marcar_huesped_pagado(
    sesion: Session,
    huesped_id: int,
    metodo: str,
    boleta: str | None,
    imagen: bytes | None,
    quien: Integrante | None,
) -> Huesped:
    """Huéspedes sin anfitrión: pagan directo, en un solo paso."""
    huesped = sesion.get(Huesped, huesped_id)
    if huesped is None:
        raise ErrorFinanzas("Ese huésped no existe.")
    _exigir_mes_abierto_para_cambios(sesion, huesped.mes)
    if huesped.anulado:
        raise ErrorFinanzas("Ese huésped está anulado.")
    if huesped.pagado:
        raise ErrorFinanzas("Ese huésped ya estaba pagado.")
    if huesped.anfitrion_id is not None and fila_de(sesion, huesped.mes, huesped.anfitrion_id):
        raise ErrorFinanzas("Ese huésped tiene anfitrión: se paga junto con la cuota del anfitrión.")
    boleta = _revisar_metodo_y_boleta(metodo, boleta, imagen)
    comprobante = guardar_comprobante(sesion, imagen, quien)

    huesped.pagado = True
    huesped.metodo = metodo
    huesped.boleta = boleta
    huesped.comprobante_id = comprobante.id if comprobante else None
    huesped.pagado_validado_por_id = quien.id if quien else None
    huesped.fecha_pago = ahora()
    _anotar(
        sesion, quien, "huesped_pagado", "huespedes", huesped.id,
        f"{huesped.nombre_huesped}: Q{huesped.monto} en {METODOS[metodo]}",
    )
    emitir_recibo_de_huesped(sesion, huesped, quien)
    sesion.commit()
    return huesped


# --- Resumen para la pantalla ---


@dataclass
class FilaIntegrante:
    integrante: Integrante
    pago: Pago
    huespedes: list[Huesped] = field(default_factory=list)  # incluye anulados, para verlos
    # Pagos atrasados de este mes hechos en meses posteriores (S3-02)
    atrasados: list[Pago] = field(default_factory=list)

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

    @property
    def recibo(self):
        """El recibo vigente del pago (None si no hay o si todos están anulados)."""
        return next((r for r in self.pago.recibos if not r.anulado), None)

    @property
    def recibos_anulados(self) -> list:
        return [r for r in self.pago.recibos if r.anulado]

    @property
    def pagado(self) -> Decimal:
        """Lo que ya entregó (recibido o comprobado)."""
        return CERO if self.pago.estado == "pendiente" else self.pago.monto_pagado

    @property
    def atrasados_vigentes(self) -> list[Pago]:
        return [p for p in self.atrasados if p.estado != "pendiente"]

    @property
    def pagado_atrasado(self) -> Decimal:
        """Lo que pagó de este mes en meses posteriores."""
        return sum((p.monto_pagado for p in self.atrasados_vigentes), CERO)

    @property
    def saldo(self) -> Decimal:
        return self.total - self.pagado - self.pagado_atrasado

    @property
    def cuota_cubierta(self) -> Decimal:
        """Lo pagado cubre primero la cuota."""
        return min(self.pagado, self.pago.monto_esperado)

    @property
    def huespedes_cubierto(self) -> Decimal:
        return self.pagado - self.cuota_cubierta

    @property
    def huespedes_cubiertos(self) -> list[Huesped]:
        """Huéspedes que alcanzan a pagarse completos, en el orden en que se registraron."""
        disponible = self.huespedes_cubierto
        cubiertos = []
        for huesped in self.huespedes_vigentes:
            if huesped.monto > disponible:
                break
            cubiertos.append(huesped)
            disponible -= huesped.monto
        return cubiertos


@dataclass
class FilaAtrasado:
    """Un pago atrasado que entra en este mes, con su mora si se cobró."""

    pago: Pago
    mora: Pago | None = None

    @property
    def con_mora(self) -> bool:
        return self.mora is not None and self.mora.estado != "pendiente"

    @property
    def monto_mora(self) -> Decimal:
        return self.mora.monto_pagado if self.con_mora else CERO

    @property
    def total(self) -> Decimal:
        return self.pago.monto_pagado + self.monto_mora


@dataclass
class ResumenMes:
    mes: str
    cerrado: bool
    filas: list[FilaIntegrante]
    sin_anfitrion: list[Huesped]
    cuota_vigente: Decimal | None
    activos_sin_pago: int
    # Pagos atrasados que entran este mes (los pendientes son registros deshechos)
    atrasados: list[FilaAtrasado] = field(default_factory=list)

    @property
    def atrasados_vigentes(self) -> list[FilaAtrasado]:
        return [a for a in self.atrasados if a.pago.estado != "pendiente"]

    @property
    def total_atrasados_sin_mora(self) -> Decimal:
        return sum((a.pago.monto_pagado for a in self.atrasados_vigentes if not a.con_mora), CERO)

    @property
    def total_atrasados_con_mora(self) -> Decimal:
        return sum((a.pago.monto_pagado for a in self.atrasados_vigentes if a.con_mora), CERO)

    @property
    def total_mora(self) -> Decimal:
        return sum((a.monto_mora for a in self.atrasados_vigentes), CERO)

    @property
    def total_atrasados(self) -> Decimal:
        return self.total_atrasados_sin_mora + self.total_atrasados_con_mora + self.total_mora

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

    def _directos_pagados(self) -> Decimal:
        return sum((h.monto for h in self.sin_anfitrion if h.pagado and not h.anulado), CERO)

    @property
    def total_recibido(self) -> Decimal:
        """Recibido o comprobado (el dinero ya llegó)."""
        return sum((f.pagado for f in self.filas), CERO) + self._directos_pagados()

    @property
    def total_comprobado(self) -> Decimal:
        cuotas = sum((f.pagado for f in self.filas if f.pago.estado == "comprobado"), CERO)
        return cuotas + self._directos_pagados()

    @property
    def por_cobrar(self) -> Decimal:
        pagado_despues = sum((f.pagado_atrasado for f in self.filas), CERO)
        return self.total - self.total_recibido - pagado_despues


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

    # Lo que se pagó de este mes con atraso, en meses posteriores
    pagados_despues = sesion.scalars(
        select(Pago)
        .where(Pago.mes_corresponde == mes, Pago.mes != mes, Pago.concepto == "atrasado")
        .order_by(Pago.mes, Pago.id)
    ).all()
    for p in pagados_despues:
        if p.integrante_id in filas:
            filas[p.integrante_id].atrasados.append(p)

    # Pagos atrasados que entran en este mes, con su mora
    del_mes = sesion.scalars(
        select(Pago)
        .join(Pago.integrante)
        .where(Pago.mes == mes, Pago.mes_corresponde != mes, Pago.concepto.in_(("atrasado", "mora")))
        .order_by(Integrante.nombre, Pago.mes_corresponde, Pago.id)
    ).all()
    moras = {(p.integrante_id, p.mes_corresponde): p for p in del_mes if p.concepto == "mora"}
    atrasados = [
        FilaAtrasado(pago=p, mora=moras.get((p.integrante_id, p.mes_corresponde)))
        for p in del_mes
        if p.concepto == "atrasado"
    ]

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
        atrasados=atrasados,
    )


def fila_de(sesion: Session, mes: str, integrante_id: int) -> FilaIntegrante | None:
    """La fila de un integrante (para actualizar solo esa parte de la pantalla)."""
    for fila in resumen_mes(sesion, mes).filas:
        if fila.integrante.id == integrante_id:
            return fila
    return None
