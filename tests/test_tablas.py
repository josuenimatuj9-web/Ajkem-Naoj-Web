"""Las migraciones crean las tablas del PRD con sus restricciones."""

from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import inspect, select
from sqlalchemy.exc import IntegrityError

from app.db import crear_motor
from app.modelos import CierreMes, Integrante, Pago, Recibo

TABLAS_DEL_PRD = {
    "integrantes",
    "comisiones",
    "membresias",
    "periodos_coordinacion",
    "tarifas",
    "pagos",
    "huespedes",
    "recibos",
    "depositos",
    "egresos",
    "cierres_mes",
    "publicaciones",
    "bitacora",
}
# Tablas agregadas después del PRD
TABLAS_NUEVAS = {"comprobantes", "reglamentos"}  # S2-02: boletas; S4-02: reglamento en PDF


def crear_integrante(sesion, usuario="prueba"):
    integrante = Integrante(nombre="Persona de prueba", usuario=usuario)
    sesion.add(integrante)
    sesion.flush()
    return integrante


def crear_pago(sesion, integrante, **cambios):
    datos = dict(
        integrante_id=integrante.id,
        mes="2026-07",
        mes_corresponde="2026-07",
        concepto="cuota",
        monto_esperado=Decimal("200.00"),
    )
    datos.update(cambios)
    pago = Pago(**datos)
    sesion.add(pago)
    sesion.flush()
    return pago


def test_migraciones_crean_las_tablas(url_bd):
    motor = crear_motor(url_bd)
    tablas = set(inspect(motor).get_table_names()) - {"alembic_version"}
    motor.dispose()
    assert tablas == TABLAS_DEL_PRD | TABLAS_NUEVAS


def test_no_se_repite_pago_de_integrante_mes_y_concepto(sesion):
    integrante = crear_integrante(sesion)
    crear_pago(sesion, integrante)
    with pytest.raises(IntegrityError):
        crear_pago(sesion, integrante)


def test_se_permiten_dos_atrasados_de_meses_distintos(sesion):
    integrante = crear_integrante(sesion)
    crear_pago(sesion, integrante, mes="2026-12", mes_corresponde="2026-10", concepto="atrasado")
    crear_pago(sesion, integrante, mes="2026-12", mes_corresponde="2026-11", concepto="atrasado")
    sesion.commit()


def test_estado_de_pago_invalido_se_rechaza(sesion):
    integrante = crear_integrante(sesion)
    with pytest.raises(IntegrityError):
        crear_pago(sesion, integrante, estado="pagado")


def test_numero_de_recibo_no_se_repite(sesion):
    integrante = crear_integrante(sesion)
    pago = crear_pago(sesion, integrante)
    sesion.add(Recibo(pago_id=pago.id, numero=1, codigo_verificacion="A1"))
    sesion.flush()
    sesion.add(Recibo(pago_id=pago.id, numero=1, codigo_verificacion="B2"))
    with pytest.raises(IntegrityError):
        sesion.flush()


def test_usuario_no_se_repite(sesion):
    crear_integrante(sesion, usuario="ana")
    with pytest.raises(IntegrityError):
        crear_integrante(sesion, usuario="ana")


def test_claves_foraneas_activas(sesion):
    # Un pago de un integrante que no existe debe rechazarse
    sesion.add(
        Pago(
            integrante_id=999,
            mes="2026-07",
            mes_corresponde="2026-07",
            concepto="cuota",
            monto_esperado=Decimal("200.00"),
        )
    )
    with pytest.raises(IntegrityError):
        sesion.flush()


def test_montos_del_cuadre_de_julio_se_guardan_exactos(sesion):
    # Cifras reales del cuadre de julio 2026 (PRD, sección 6)
    sesion.add(
        CierreMes(
            mes="2026-07",
            saldo_anterior=Decimal("23263.49"),
            ingresos=Decimal("4420.00"),
            egresos=Decimal("2579.68"),
            saldo=Decimal("25103.81"),
            bancos=Decimal("22785.31"),
            efectivo=Decimal("2318.50"),
        )
    )
    sesion.commit()
    sesion.expire_all()

    cierre = sesion.scalars(select(CierreMes)).one()
    assert isinstance(cierre.saldo, Decimal)
    assert cierre.saldo_anterior + cierre.ingresos - cierre.egresos == Decimal("25103.81")
    assert cierre.bancos + cierre.efectivo == cierre.saldo


def test_fecha_de_membresia_se_guarda(sesion):
    from app.modelos import Comision, Membresia

    integrante = crear_integrante(sesion)
    # Las comisiones ya vienen cargadas por la migración
    comision = sesion.scalars(select(Comision).where(Comision.nombre == "Finanzas")).one()
    sesion.add(Membresia(integrante_id=integrante.id, comision_id=comision.id, desde=date(2026, 1, 1)))
    sesion.commit()
    assert integrante.membresias[0].comision.nombre == "Finanzas"
