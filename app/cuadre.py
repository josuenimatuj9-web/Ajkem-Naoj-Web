"""Cuadre automático, conciliación, cierre y PDF (S3-03, HU-09 y HU-10).

Sigue la estructura del acta (ver "Cuadre julio 2026"):
saldo anterior + ingresos − egresos = saldo actual = bancos + efectivo.

- Ingresos: solo lo comprobado (cuotas, atrasados sin y con mora, huéspedes)
  y los depósitos pagados en el mes.
- Saldo anterior: el saldo del cierre del mes anterior. En el primer cierre
  del sistema se escribe a mano una sola vez.
- Cierra el mes alguien de Finanzas. No se cierra con pagos en "recibido".
- Si no cuadra con bancos + efectivo, se cierra solo con una nota.
- Reabre un coordinador, con motivo, y solo el último mes cerrado.
"""

from dataclasses import dataclass, field
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.egresos import depositos_del_mes, resumen_egresos
from app.finanzas_mes import (
    CERO,
    ErrorFinanzas,
    _anotar,
    cierre_vigente,
    leer_monto,
    mover_mes,
    nombre_mes,
    resumen_mes,
)
from app.modelos import CierreMes, Integrante
from app.modelos.tipos import ahora


@dataclass
class Seccion:
    titulo: str
    lineas: list[tuple[str, Decimal]] = field(default_factory=list)

    @property
    def total(self) -> Decimal:
        return sum((monto for _, monto in self.lineas), CERO)


@dataclass
class Pendiente:
    """Un pago en "recibido" que todavía no entra al cuadre."""

    nombre: str
    texto: str
    monto: Decimal


@dataclass
class Cuadre:
    mes: str
    saldo_anterior: Decimal | None  # None: primer cierre y todavía no se escribió
    saldo_anterior_manual: bool
    ingresos: list[Seccion]
    egresos: list[Seccion]
    pendientes: list[Pendiente]
    cierre: CierreMes | None  # el cierre vigente, si el mes está cerrado
    bancos: Decimal | None = None
    efectivo: Decimal | None = None
    problema_saldo: str | None = None  # p. ej. "Primero hay que cerrar noviembre…"

    @property
    def suma_ingresos(self) -> Decimal:
        return sum((s.total for s in self.ingresos), CERO)

    @property
    def suma_egresos(self) -> Decimal:
        return sum((s.total for s in self.egresos), CERO)

    @property
    def suma_total_ingresos(self) -> Decimal | None:
        """Saldo anterior + ingresos del mes (como en el acta)."""
        return None if self.saldo_anterior is None else self.saldo_anterior + self.suma_ingresos

    @property
    def saldo_actual(self) -> Decimal | None:
        total = self.suma_total_ingresos
        return None if total is None else total - self.suma_egresos

    @property
    def liquido(self) -> Decimal | None:
        """Bancos + efectivo."""
        if self.bancos is None or self.efectivo is None:
            return None
        return self.bancos + self.efectivo

    @property
    def diferencia(self) -> Decimal | None:
        if self.liquido is None or self.saldo_actual is None:
            return None
        return self.saldo_actual - self.liquido

    @property
    def cerrado(self) -> bool:
        return self.cierre is not None


def _secciones_de_ingresos(sesion: Session, mes: str) -> tuple[list[Seccion], list[Pendiente]]:
    resumen = resumen_mes(sesion, mes)
    pendientes: list[Pendiente] = []

    cuotas = Seccion(f"Ingresos de {nombre_mes(mes).split()[0]}")
    huespedes = Seccion("Huéspedes")
    for fila in resumen.filas:
        nombre = fila.integrante.nombre
        if fila.pago.estado == "recibido":
            pendientes.append(Pendiente(nombre, f"Cuota de {nombre_mes(mes)}", fila.pagado))
        if fila.pago.estado != "comprobado":
            continue
        if fila.cuota_cubierta:
            cuotas.lineas.append((nombre, fila.cuota_cubierta))
        if fila.huespedes_cubierto:
            huespedes.lineas.append((nombre, fila.huespedes_cubierto))
    for huesped in resumen.sin_anfitrion:
        if huesped.pagado and not huesped.anulado:
            huespedes.lineas.append((huesped.nombre_huesped, huesped.monto))

    # Atrasados agrupados por mes, primero sin mora y después con mora (como el acta)
    atrasados: dict[tuple[str, bool], Seccion] = {}
    for a in resumen.atrasados:
        pago = a.pago
        nombre = pago.integrante.nombre
        corresponde = nombre_mes(pago.mes_corresponde).split()[0]
        if pago.estado == "recibido":
            pendientes.append(Pendiente(nombre, f"Pago atrasado de {nombre_mes(pago.mes_corresponde)}", a.total))
        if pago.estado != "comprobado":
            continue
        clave = (pago.mes_corresponde, a.con_mora)
        if clave not in atrasados:
            titulo = f"Pago atrasado {corresponde}" + ("" if a.con_mora else " sin mora")
            atrasados[clave] = Seccion(titulo)
        atrasados[clave].lineas.append((nombre, pago.monto_pagado))
        if a.con_mora:
            atrasados[clave].lineas.append((f"{nombre} (mora)", a.monto_mora))
    ordenados = [atrasados[c] for c in sorted(atrasados, key=lambda c: (c[0], c[1]))]

    depositos = Seccion("Depósitos de ingreso")
    for d in depositos_del_mes(sesion, mes):
        depositos.lineas.append((d.integrante.nombre + (" (llaves)" if d.concepto == "llaves" else ""), d.monto))

    secciones = [cuotas, *ordenados, huespedes]
    if depositos.lineas:
        secciones.append(depositos)
    return secciones, pendientes


def _secciones_de_egresos(sesion: Session, mes: str) -> list[Seccion]:
    secciones = []
    for grupo in resumen_egresos(sesion, mes).grupos:
        seccion = Seccion(grupo.nombre)
        for egreso in grupo.egresos:
            if not egreso.anulado:
                seccion.lineas.append((egreso.concepto, egreso.monto))
        secciones.append(seccion)
    return secciones


def _cierres_vigentes(sesion: Session) -> list[CierreMes]:
    return sesion.scalars(
        select(CierreMes).where(CierreMes.reabierto.is_(False)).order_by(CierreMes.mes)
    ).all()


def saldo_anterior_de(sesion: Session, mes: str) -> tuple[Decimal | None, bool]:
    """(saldo, hay_que_escribirlo). Viene del cierre del mes anterior.

    Si nunca se ha cerrado un mes, es el primer cierre: se escribe a mano.
    """
    anterior = cierre_vigente(sesion, mover_mes(mes, -1))
    if anterior is not None:
        return anterior.saldo, False
    cierres = [c for c in _cierres_vigentes(sesion) if c.mes < mes]
    if not cierres:
        return None, True
    raise ErrorFinanzas(
        f"Primero hay que cerrar {nombre_mes(mover_mes(mes, -1))}: de ahí sale el saldo anterior."
    )


def cuadre_del_mes(
    sesion: Session,
    mes: str,
    saldo_anterior_manual: Decimal | None = None,
    bancos: Decimal | None = None,
    efectivo: Decimal | None = None,
) -> Cuadre:
    cierre = cierre_vigente(sesion, mes)
    ingresos, pendientes = _secciones_de_ingresos(sesion, mes)
    egresos = _secciones_de_egresos(sesion, mes)
    if cierre is not None:
        # Mes cerrado: las cifras de la conciliación son las guardadas
        return Cuadre(
            mes, cierre.saldo_anterior, cierre.saldo_anterior_manual, ingresos, egresos, [],
            cierre, cierre.bancos, cierre.efectivo,
        )
    problema = None
    try:
        saldo, a_mano = saldo_anterior_de(sesion, mes)
    except ErrorFinanzas as error:
        saldo, a_mano, problema = None, False, str(error)
    if a_mano:
        saldo = saldo_anterior_manual
    return Cuadre(mes, saldo, a_mano, ingresos, egresos, pendientes, None, bancos, efectivo, problema)


def _monto_o_nada(texto: str | None) -> Decimal | None:
    return leer_monto(texto) if (texto or "").strip() else None


def leer_conciliacion(saldo_anterior: str | None, bancos: str | None, efectivo: str | None):
    """Lee los montos que escribe Finanzas (vacío = todavía no se escribió)."""
    return _monto_o_nada(saldo_anterior), _monto_o_nada(bancos), _monto_o_nada(efectivo)


def cerrar_mes(
    sesion: Session,
    mes: str,
    texto_saldo_anterior: str | None,
    texto_bancos: str,
    texto_efectivo: str,
    nota: str,
    quien: Integrante | None,
) -> CierreMes:
    """Congela el cuadre del mes, guarda su PDF y bloquea el mes."""
    from app.pdf_cuadre import pdf_del_cuadre

    if cierre_vigente(sesion, mes) is not None:
        raise ErrorFinanzas(f"{nombre_mes(mes).capitalize()} ya está cerrado.")
    posteriores = [c for c in _cierres_vigentes(sesion) if c.mes > mes]
    if posteriores:
        raise ErrorFinanzas(
            f"No se puede cerrar {nombre_mes(mes)}: {nombre_mes(posteriores[0].mes)} ya está cerrado."
        )
    saldo, a_mano = saldo_anterior_de(sesion, mes)
    if a_mano:
        saldo = _monto_o_nada(texto_saldo_anterior)
        if saldo is None:
            raise ErrorFinanzas("Es el primer cierre del sistema: escribe el saldo anterior (el del acta del mes pasado).")
    if not (texto_bancos or "").strip() or not (texto_efectivo or "").strip():
        raise ErrorFinanzas("Escribe cuánto hay en bancos y en efectivo.")
    bancos, efectivo = leer_monto(texto_bancos), leer_monto(texto_efectivo)

    cuadre = cuadre_del_mes(sesion, mes, saldo, bancos, efectivo)
    if cuadre.pendientes:
        nombres = ", ".join(p.nombre for p in cuadre.pendientes)
        raise ErrorFinanzas(
            f"Hay {len(cuadre.pendientes)} pago(s) en «recibido» que no entrarían al cuadre ({nombres}). "
            "Compruébalos o deshazlos antes de cerrar."
        )
    nota = (nota or "").strip()
    if cuadre.diferencia and not nota:
        raise ErrorFinanzas(
            f"El saldo no cuadra con bancos + efectivo: hay una diferencia de Q{cuadre.diferencia:,.2f}. "
            "Escribe una nota que la explique para poder cerrar."
        )

    cierre = CierreMes(
        mes=mes,
        saldo_anterior=cuadre.saldo_anterior,
        saldo_anterior_manual=a_mano,
        ingresos=cuadre.suma_ingresos,
        egresos=cuadre.suma_egresos,
        saldo=cuadre.saldo_actual,
        bancos=bancos,
        efectivo=efectivo,
        nota=nota or None,
        cerrado_por_id=quien.id if quien else None,
        fecha_cierre=ahora(),
    )
    sesion.add(cierre)
    sesion.flush()
    cuadre.cierre = cierre
    cierre.pdf = pdf_del_cuadre(cuadre, quien.nombre if quien else "")
    detalle = f"Saldo Q{cierre.saldo:,.2f}; bancos Q{bancos:,.2f} + efectivo Q{efectivo:,.2f}"
    if cuadre.diferencia:
        detalle += f"; diferencia Q{cuadre.diferencia:,.2f}. Nota: {nota}"
    _anotar(sesion, quien, "cerrar_mes", "cierres_mes", cierre.id, detalle)
    sesion.commit()
    return cierre


def reabrir_mes(sesion: Session, mes: str, motivo: str, quien: Integrante | None) -> CierreMes:
    """Solo coordinación (se revisa en la ruta). El cierre queda guardado como reabierto."""
    cierre = cierre_vigente(sesion, mes)
    if cierre is None:
        raise ErrorFinanzas(f"{nombre_mes(mes).capitalize()} no está cerrado.")
    ultimo = _cierres_vigentes(sesion)[-1]
    if ultimo.mes != mes:
        raise ErrorFinanzas(
            f"Solo se puede reabrir el último mes cerrado ({nombre_mes(ultimo.mes)}), para no descuadrar los siguientes."
        )
    motivo = (motivo or "").strip()
    if not motivo:
        raise ErrorFinanzas("Escribe el motivo para reabrir el mes.")
    cierre.reabierto = True
    cierre.motivo_reapertura = motivo
    cierre.reabierto_por_id = quien.id if quien else None
    cierre.fecha_reapertura = ahora()
    _anotar(sesion, quien, "reabrir_mes", "cierres_mes", cierre.id, f"{nombre_mes(mes)}. Motivo: {motivo}")
    sesion.commit()
    return cierre


def cierres_del_mes(sesion: Session, mes: str) -> list[CierreMes]:
    """Todos los cierres del mes, también los reabiertos (historial)."""
    return sesion.scalars(select(CierreMes).where(CierreMes.mes == mes).order_by(CierreMes.id)).all()
