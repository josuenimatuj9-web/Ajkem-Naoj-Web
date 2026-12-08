"""Tablas de Finanzas: pagos, huéspedes, recibos, depósitos, egresos y cierres."""

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import CheckConstraint, ForeignKey, LargeBinary, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base
from app.modelos.nucleo import Integrante
from app.modelos.tipos import Mes, Monto, ahora


class Comprobante(Base):
    """Imagen de una boleta de depósito (u otra prueba de pago).

    Se guarda dentro de la base de datos, ya achicada, para que nunca quede
    en Git ni en carpetas sueltas y entre en el respaldo diario.
    """

    __tablename__ = "comprobantes"

    id: Mapped[int] = mapped_column(primary_key=True)
    contenido: Mapped[bytes] = mapped_column(LargeBinary)
    tipo: Mapped[str] = mapped_column(String(30))  # por ejemplo image/jpeg
    tamano: Mapped[int]  # en bytes
    fecha: Mapped[datetime] = mapped_column(default=ahora)
    subido_por_id: Mapped[int | None] = mapped_column(ForeignKey("integrantes.id"))


class Pago(Base):
    """Cada cobro de cuota, pago atrasado o mora de un integrante."""

    __tablename__ = "pagos"
    __table_args__ = (
        # Un pago por integrante, mes, mes al que corresponde y concepto.
        # Se incluye mes_corresponde para poder registrar en un mismo mes
        # dos pagos atrasados de meses distintos.
        UniqueConstraint("integrante_id", "mes", "mes_corresponde", "concepto"),
        CheckConstraint("concepto IN ('cuota', 'atrasado', 'mora')", name="concepto_valido"),
        CheckConstraint(
            "estado IN ('pendiente', 'recibido', 'comprobado')", name="estado_valido"
        ),
        CheckConstraint(
            "metodo IS NULL OR metodo IN ('deposito', 'efectivo')", name="metodo_valido"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    integrante_id: Mapped[int] = mapped_column(ForeignKey("integrantes.id"))
    mes: Mapped[Mes]  # mes en que entra el dinero
    mes_corresponde: Mapped[Mes]  # mes al que corresponde (igual a mes si es al día)
    concepto: Mapped[str] = mapped_column(String(20))
    monto_esperado: Mapped[Monto]
    monto_pagado: Mapped[Monto] = mapped_column(default=Decimal("0.00"))
    metodo: Mapped[str | None] = mapped_column(String(20))
    boleta: Mapped[str | None] = mapped_column(String(50))
    estado: Mapped[str] = mapped_column(String(20), default="pendiente")
    comprobante_id: Mapped[int | None] = mapped_column(ForeignKey("comprobantes.id"))
    # Paso 1: quién marcó "recibido" y cuándo
    recibido_por_id: Mapped[int | None] = mapped_column(ForeignKey("integrantes.id"))
    fecha_recibido: Mapped[datetime | None]
    # Paso 2: quién comprobó y cuándo
    validado_por_id: Mapped[int | None] = mapped_column(ForeignKey("integrantes.id"))
    fecha_validacion: Mapped[datetime | None]
    # Por qué se cobra distinto a la tarifa (permiso especial, ingreso a mitad de mes)
    nota: Mapped[str | None] = mapped_column(Text)

    integrante: Mapped[Integrante] = relationship(foreign_keys=[integrante_id])
    recibido_por: Mapped[Integrante | None] = relationship(foreign_keys=[recibido_por_id])
    validado_por: Mapped[Integrante | None] = relationship(foreign_keys=[validado_por_id])
    comprobante: Mapped[Comprobante | None] = relationship()
    recibos: Mapped[list["Recibo"]] = relationship(back_populates="pago")


class Huesped(Base):
    """Registro mensual de visitas. El anfitrión es opcional.

    Se cobra por noches (noches × tarifa) o por mes completo (noches vacía).
    """

    __tablename__ = "huespedes"
    __table_args__ = (
        CheckConstraint(
            "metodo IS NULL OR metodo IN ('deposito', 'efectivo')", name="metodo_valido"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    mes: Mapped[Mes]
    anfitrion_id: Mapped[int | None] = mapped_column(ForeignKey("integrantes.id"))
    nombre_huesped: Mapped[str] = mapped_column(String(120))
    noches: Mapped[int | None]
    monto: Mapped[Monto]
    pagado: Mapped[bool] = mapped_column(default=False)
    # Un huésped mal registrado se anula: queda guardado pero no suma
    anulado: Mapped[bool] = mapped_column(default=False)
    motivo_anulacion: Mapped[str | None] = mapped_column(Text)
    registrado_por_id: Mapped[int | None] = mapped_column(ForeignKey("integrantes.id"))
    # Pago directo (huéspedes sin anfitrión): un solo paso "marcar pagado"
    metodo: Mapped[str | None] = mapped_column(String(20))
    boleta: Mapped[str | None] = mapped_column(String(50))
    comprobante_id: Mapped[int | None] = mapped_column(ForeignKey("comprobantes.id"))
    pagado_validado_por_id: Mapped[int | None] = mapped_column(ForeignKey("integrantes.id"))
    fecha_pago: Mapped[datetime | None]

    anfitrion: Mapped[Integrante | None] = relationship(foreign_keys=[anfitrion_id])
    registrado_por: Mapped[Integrante | None] = relationship(foreign_keys=[registrado_por_id])
    pagado_validado_por: Mapped[Integrante | None] = relationship(
        foreign_keys=[pagado_validado_por_id]
    )
    comprobante: Mapped[Comprobante | None] = relationship()
    recibos: Mapped[list["Recibo"]] = relationship(back_populates="huesped")


class Recibo(Base):
    """Recibo emitido. Nunca se borra: si tiene error se anula y se emite otro.

    Es de un pago de integrante o de un huésped sin anfitrión (uno de los dos).
    Guarda una copia de lo que dice (nombre, monto, conceptos) para que el
    PDF salga siempre igual aunque después cambien los datos o las tarifas.
    """

    __tablename__ = "recibos"
    __table_args__ = (
        CheckConstraint(
            "(pago_id IS NULL) <> (huesped_id IS NULL)", name="de_pago_o_de_huesped"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    pago_id: Mapped[int | None] = mapped_column(ForeignKey("pagos.id"))
    huesped_id: Mapped[int | None] = mapped_column(ForeignKey("huespedes.id"))
    numero: Mapped[int] = mapped_column(unique=True)  # correlativo, nunca se reutiliza
    fecha: Mapped[datetime] = mapped_column(default=ahora)
    codigo_verificacion: Mapped[str] = mapped_column(String(32), unique=True)
    # Copia de lo que dice el recibo
    recibido_de: Mapped[str] = mapped_column(String(120), default="")
    monto: Mapped[Monto] = mapped_column(default=Decimal("0.00"))
    conceptos: Mapped[str] = mapped_column(Text, default="[]")  # JSON: [[texto, monto], ...]
    emitido_por_id: Mapped[int | None] = mapped_column(ForeignKey("integrantes.id"))
    anulado: Mapped[bool] = mapped_column(default=False)
    motivo_anulacion: Mapped[str | None] = mapped_column(Text)
    anulado_por_id: Mapped[int | None] = mapped_column(ForeignKey("integrantes.id"))
    fecha_anulacion: Mapped[datetime | None]
    enviado_whatsapp: Mapped[bool] = mapped_column(default=False)
    fecha_envio: Mapped[datetime | None]

    pago: Mapped[Pago | None] = relationship(back_populates="recibos")
    huesped: Mapped[Huesped | None] = relationship(back_populates="recibos")
    emitido_por: Mapped[Integrante | None] = relationship(foreign_keys=[emitido_por_id])
    anulado_por: Mapped[Integrante | None] = relationship(foreign_keys=[anulado_por_id])


class Deposito(Base):
    """Depósitos de ingreso y de llaves, para saber cuánto devolver al salir.

    El dinero del depósito cuenta como ingreso del mes en que se paga (mes).
    Al devolverlo se crea un egreso "Devolución de depósito" en el mes de la devolución.
    """

    __tablename__ = "depositos"
    __table_args__ = (
        CheckConstraint("concepto IN ('ingreso', 'llaves')", name="concepto_valido"),
        CheckConstraint(
            "metodo IS NULL OR metodo IN ('deposito', 'efectivo')", name="metodo_valido"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    integrante_id: Mapped[int] = mapped_column(ForeignKey("integrantes.id"))
    concepto: Mapped[str] = mapped_column(String(20))
    monto: Mapped[Monto]
    fecha: Mapped[date]
    mes: Mapped[Mes] = mapped_column(default="")  # mes en que entra el dinero (cuadre)
    metodo: Mapped[str | None] = mapped_column(String(20))
    registrado_por_id: Mapped[int | None] = mapped_column(ForeignKey("integrantes.id"))
    devuelto: Mapped[bool] = mapped_column(default=False)
    fecha_devolucion: Mapped[date | None]
    monto_devuelto: Mapped[Monto | None] = mapped_column(nullable=True)
    # Un depósito mal registrado se anula: queda guardado pero no cuenta
    anulado: Mapped[bool] = mapped_column(default=False)
    motivo_anulacion: Mapped[str | None] = mapped_column(Text)

    integrante: Mapped[Integrante] = relationship(foreign_keys=[integrante_id])
    registrado_por: Mapped[Integrante | None] = relationship(foreign_keys=[registrado_por_id])


class Egreso(Base):
    """Gastos del mes por categoría (como el acta del cuadre)."""

    __tablename__ = "egresos"
    __table_args__ = (
        CheckConstraint(
            "categoria IN ('servicios', 'infraestructura', 'proyectos', 'devolucion_deposito')",
            name="categoria_valida",
        ),
        CheckConstraint(
            "servicio IS NULL OR servicio IN "
            "('energia', 'agua', 'basura', 'internet', 'tarjeta_debito')",
            name="servicio_valido",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    mes: Mapped[Mes]
    categoria: Mapped[str] = mapped_column(String(30))
    # Solo en Servicios: energia, agua, basura, internet, tarjeta_debito
    servicio: Mapped[str | None] = mapped_column(String(30))
    concepto: Mapped[str] = mapped_column(String(200))
    monto: Mapped[Monto]
    fecha: Mapped[date]
    comprobante: Mapped[str | None] = mapped_column(String(255))  # ya no se usa (ver comprobante_id)
    comprobante_id: Mapped[int | None] = mapped_column(ForeignKey("comprobantes.id"))
    registrado_por_id: Mapped[int | None] = mapped_column(ForeignKey("integrantes.id"))
    # Si es la devolución de un depósito, cuál
    deposito_id: Mapped[int | None] = mapped_column(ForeignKey("depositos.id"))
    # Un egreso mal registrado se anula: queda guardado pero no suma
    anulado: Mapped[bool] = mapped_column(default=False)
    motivo_anulacion: Mapped[str | None] = mapped_column(Text)
    anulado_por_id: Mapped[int | None] = mapped_column(ForeignKey("integrantes.id"))

    registrado_por: Mapped[Integrante | None] = relationship(foreign_keys=[registrado_por_id])
    anulado_por: Mapped[Integrante | None] = relationship(foreign_keys=[anulado_por_id])
    comprobante_archivo: Mapped[Comprobante | None] = relationship()
    deposito: Mapped[Deposito | None] = relationship()


class CierreMes(Base):
    """Cuadre mensual congelado (S3-03). Un mes con un cierre vigente no acepta cambios.

    Si un coordinador reabre el mes, el cierre no se borra: queda marcado como
    reabierto (con su PDF) y al cerrar otra vez se crea un cierre nuevo.
    """

    __tablename__ = "cierres_mes"

    id: Mapped[int] = mapped_column(primary_key=True)
    mes: Mapped[Mes] = mapped_column(index=True)
    saldo_anterior: Mapped[Monto]
    # True si el saldo anterior se escribió a mano (primer cierre del sistema)
    saldo_anterior_manual: Mapped[bool] = mapped_column(default=False)
    ingresos: Mapped[Monto]
    egresos: Mapped[Monto]
    saldo: Mapped[Monto]
    bancos: Mapped[Monto]
    efectivo: Mapped[Monto]
    nota: Mapped[str | None] = mapped_column(Text)
    cerrado_por_id: Mapped[int | None] = mapped_column(ForeignKey("integrantes.id"))
    fecha_cierre: Mapped[datetime] = mapped_column(default=ahora)
    pdf_ruta: Mapped[str | None] = mapped_column(String(255))  # ya no se usa (ver pdf)
    pdf: Mapped[bytes | None] = mapped_column(LargeBinary)  # el acta en PDF, guardada en la base
    # Reapertura (solo coordinación, con motivo)
    reabierto: Mapped[bool] = mapped_column(default=False)
    motivo_reapertura: Mapped[str | None] = mapped_column(Text)
    reabierto_por_id: Mapped[int | None] = mapped_column(ForeignKey("integrantes.id"))
    fecha_reapertura: Mapped[datetime | None]

    cerrado_por: Mapped[Integrante | None] = relationship(foreign_keys=[cerrado_por_id])
    reabierto_por: Mapped[Integrante | None] = relationship(foreign_keys=[reabierto_por_id])

    @property
    def diferencia(self):
        """Saldo según el cuadre menos lo que hay en bancos + efectivo."""
        return self.saldo - (self.bancos + self.efectivo)
