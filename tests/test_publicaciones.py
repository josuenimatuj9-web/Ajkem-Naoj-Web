"""Tablero de Proyectos y páginas básicas de las comisiones (S4-02, HU-13 y HU-14). Solo datos de ejemplo."""

import pytest
from sqlalchemy import select

from app.modelos import Bitacora, Publicacion, Reglamento
from app.permisos import calcular_acceso
from app.publicaciones import (
    ErrorPublicacion,
    archivar,
    cambiar_estado,
    editar,
    historial,
    listas_de,
    publicar,
    restaurar,
    subir_reglamento,
    ultimos_anuncios,
)
from tests.test_login import crear, entrar

PDF = b"%PDF-1.4\n% reglamento de ejemplo\n%%EOF"


@pytest.fixture
def gente(sesion):
    """Una persona de cada comisión, un coordinador y alguien que ya no está activo."""
    return {
        "proyectos": crear(sesion, "pro.ejemplo", ["Proyectos"]),
        "infra": crear(sesion, "infra.ejemplo", ["Infraestructura"]),
        "internos": crear(sesion, "internos.ejemplo", ["Asuntos internos"]),
        "finanzas": crear(sesion, "fin.ejemplo", ["Finanzas"]),
        "coordi": crear(sesion, "coordi.ejemplo", ["Finanzas"], coordinador=True),
        "inactivo": crear(sesion, "baja.ejemplo", ["Proyectos"], activo=False),
    }


def acceso(sesion, persona):
    return calcular_acceso(sesion, persona)


def proyecto(sesion, quien, titulo="Huerto en la terraza", responsable=""):
    return publicar(sesion, acceso(sesion, quien), "Proyectos", "proyecto", titulo, "Sembrar hierbas.",
                    str(responsable), "", "2027-03-01", quien)


def anuncio(sesion, quien, titulo="Reunión quincenal el sábado"):
    return publicar(sesion, acceso(sesion, quien), "Proyectos", "anuncio", titulo, "A las 10:00 en la sala.",
                    "", "", "", quien)


def reporte(sesion, quien, lugar="Baño del segundo nivel"):
    return publicar(sesion, acceso(sesion, quien), "Infraestructura", "reporte", "Fuga en el lavamanos",
                    "Gotea toda la noche.", "", lugar, "", quien)


# --- Publicar (HU-14) ---


def test_proyecto_nuevo_con_estado_responsable_y_fecha(sesion, gente):
    p = proyecto(sesion, gente["proyectos"], responsable=gente["infra"].id)
    assert p.tipo == "proyecto" and p.estado == "propuesta"
    assert p.responsable.usuario == "infra.ejemplo" and p.autor.usuario == "pro.ejemplo"
    assert p.fecha_meta.isoformat() == "2027-03-01" and p.fecha is not None
    anotado = sesion.scalars(select(Bitacora).where(Bitacora.accion == "publicar")).one()
    assert anotado.registro_id == p.id and "Huerto" in anotado.detalle


def test_anuncio_sin_estado(sesion, gente):
    a = anuncio(sesion, gente["proyectos"])
    assert a.estado is None and a.responsable_id is None and a.fecha_meta is None


def test_solo_la_comision_y_la_coordinacion_publican(sesion, gente):
    with pytest.raises(ErrorPublicacion, match="Solo Proyectos y la coordinación"):
        anuncio(sesion, gente["finanzas"])
    with pytest.raises(ErrorPublicacion, match="Solo Infraestructura"):
        reporte(sesion, gente["proyectos"])
    # La coordinación publica en cualquier comisión
    assert reporte(sesion, gente["coordi"]).estado == "pendiente"
    assert anuncio(sesion, gente["coordi"]).id


def test_cada_comision_publica_lo_suyo(sesion, gente):
    with pytest.raises(ErrorPublicacion, match="no publica ese tipo"):
        publicar(sesion, acceso(sesion, gente["infra"]), "Infraestructura", "anuncio", "Hola", "", "", "", "", gente["infra"])
    with pytest.raises(ErrorPublicacion, match="no publica ese tipo"):
        publicar(sesion, acceso(sesion, gente["coordi"]), "Finanzas", "aviso", "Hola", "", "", "", "", gente["coordi"])


@pytest.mark.parametrize("titulo, lugar, mensaje", [
    ("   ", "Cocina", "Escribe un título"),
    ("x" * 201, "Cocina", "muy largo"),
    ("Fuga", "  ", "dónde está el daño"),
])
def test_datos_que_faltan(sesion, gente, titulo, lugar, mensaje):
    with pytest.raises(ErrorPublicacion, match=mensaje):
        publicar(sesion, acceso(sesion, gente["infra"]), "Infraestructura", "reporte", titulo, "", "", lugar, "", gente["infra"])


def test_responsable_debe_estar_activo(sesion, gente):
    with pytest.raises(ErrorPublicacion, match="integrante activo"):
        proyecto(sesion, gente["proyectos"], responsable=gente["inactivo"].id)


def test_fecha_prevista_invalida(sesion, gente):
    with pytest.raises(ErrorPublicacion, match="fecha prevista"):
        publicar(sesion, acceso(sesion, gente["proyectos"]), "Proyectos", "proyecto", "Mural", "", "", "", "31/02/2027", gente["proyectos"])


# --- Estados, edición y archivo ---


def test_cambiar_estado_queda_en_el_historial(sesion, gente):
    p = proyecto(sesion, gente["proyectos"])
    a = acceso(sesion, gente["proyectos"])
    cambiar_estado(sesion, a, p.id, "en_marcha", "ya se compró la tierra", gente["proyectos"])
    assert p.estado == "en_marcha" and p.actualizada is not None
    with pytest.raises(ErrorPublicacion, match="Ya está en «En marcha»"):
        cambiar_estado(sesion, a, p.id, "en_marcha", "", gente["proyectos"])
    with pytest.raises(ErrorPublicacion, match="no existe"):
        cambiar_estado(sesion, a, p.id, "volando", "", gente["proyectos"])
    detalles = [b.detalle for b in historial(sesion, p.id)]
    assert detalles[-1] == "Propuesta → En marcha. ya se compró la tierra"


def test_un_anuncio_no_tiene_estado(sesion, gente):
    a = anuncio(sesion, gente["proyectos"])
    with pytest.raises(ErrorPublicacion, match="no tiene estado"):
        cambiar_estado(sesion, acceso(sesion, gente["proyectos"]), a.id, "terminado", "", gente["proyectos"])


def test_otra_comision_no_cambia_el_estado(sesion, gente):
    r = reporte(sesion, gente["infra"])
    with pytest.raises(ErrorPublicacion, match="Solo Infraestructura"):
        cambiar_estado(sesion, acceso(sesion, gente["finanzas"]), r.id, "resuelto", "", gente["finanzas"])
    cambiar_estado(sesion, acceso(sesion, gente["coordi"]), r.id, "resuelto", "", gente["coordi"])
    assert r.estado == "resuelto"


def test_editar(sesion, gente):
    p = proyecto(sesion, gente["proyectos"])
    a = acceso(sesion, gente["proyectos"])
    editar(sesion, a, p.id, "Huerto comunitario", "Sembrar hierbas.", str(gente["infra"].id), "", "2027-03-01", gente["proyectos"])
    assert p.titulo == "Huerto comunitario" and p.responsable_id == gente["infra"].id
    assert historial(sesion, p.id)[-1].detalle == "Cambió título, responsable"
    with pytest.raises(ErrorPublicacion, match="No hay cambios"):
        editar(sesion, a, p.id, "Huerto comunitario", "Sembrar hierbas.", str(gente["infra"].id), "", "2027-03-01", gente["proyectos"])


def test_archivar_no_borra(sesion, gente):
    p = proyecto(sesion, gente["proyectos"])
    a = acceso(sesion, gente["proyectos"])
    archivar(sesion, a, p.id, gente["proyectos"])
    lista = listas_de(sesion, "Proyectos")[1]
    assert lista.vigentes == [] and lista.archivadas == [p]
    assert sesion.get(Publicacion, p.id) is not None
    with pytest.raises(ErrorPublicacion, match="vuelve a mostrarla"):
        cambiar_estado(sesion, a, p.id, "terminado", "", gente["proyectos"])
    restaurar(sesion, a, p.id, gente["proyectos"])
    assert listas_de(sesion, "Proyectos")[1].vigentes == [p]


def test_lo_terminado_va_al_final(sesion, gente):
    viejo = proyecto(sesion, gente["proyectos"], titulo="Viejo")
    terminado = proyecto(sesion, gente["proyectos"], titulo="Terminado")
    nuevo = proyecto(sesion, gente["proyectos"], titulo="Nuevo")
    cambiar_estado(sesion, acceso(sesion, gente["proyectos"]), terminado.id, "terminado", "", gente["proyectos"])
    assert [p.titulo for p in listas_de(sesion, "Proyectos")[1].vigentes] == [nuevo.titulo, viejo.titulo, "Terminado"]


def test_ultimos_anuncios(sesion, gente):
    for numero in range(4):
        anuncio(sesion, gente["proyectos"], titulo=f"Anuncio {numero}")
    archivar(sesion, acceso(sesion, gente["proyectos"]), 4, gente["proyectos"])
    assert [a.titulo for a in ultimos_anuncios(sesion)] == ["Anuncio 2", "Anuncio 1", "Anuncio 0"]


# --- Reglamento ---


def test_reglamento_versiones(sesion, gente):
    a = acceso(sesion, gente["internos"])
    primera = subir_reglamento(sesion, a, PDF, "", gente["internos"])
    with pytest.raises(ErrorPublicacion, match="qué cambió"):
        subir_reglamento(sesion, a, PDF, "", gente["internos"])
    segunda = subir_reglamento(sesion, acceso(sesion, gente["coordi"]), PDF, "Artículo 5", gente["coordi"])
    assert len(sesion.scalars(select(Reglamento)).all()) == 2  # la primera se conserva
    assert primera.id != segunda.id


@pytest.mark.parametrize("datos, mensaje", [(b"", "Elige el archivo"), (b"GIF89a", "debe ser un archivo PDF")])
def test_reglamento_solo_pdf(sesion, gente, datos, mensaje):
    with pytest.raises(ErrorPublicacion, match=mensaje):
        subir_reglamento(sesion, acceso(sesion, gente["internos"]), datos, "", gente["internos"])


def test_solo_asuntos_internos_y_coordinacion_cambian_el_reglamento(sesion, gente):
    with pytest.raises(ErrorPublicacion, match="Solo Asuntos internos"):
        subir_reglamento(sesion, acceso(sesion, gente["proyectos"]), PDF, "", gente["proyectos"])


# --- Páginas ---


def test_proyectos_lo_ven_todos_pero_publica_su_comision(cliente, sesion, gente):
    anuncio(sesion, gente["proyectos"])
    entrar(cliente, "fin.ejemplo")
    pagina = cliente.get("/comision/proyectos")
    assert pagina.status_code == 200
    assert "Reunión quincenal el sábado" in pagina.text and "Nuevo anuncio" not in pagina.text
    respuesta = cliente.post("/comision/proyectos/publicar", data={"tipo": "anuncio", "titulo": "Intruso"})
    assert respuesta.status_code == 400 and "Solo Proyectos" in respuesta.text


def test_infraestructura_solo_su_comision_y_coordinacion(cliente, sesion, gente):
    r = reporte(sesion, gente["infra"])
    entrar(cliente, "fin.ejemplo")
    assert cliente.get("/comision/infraestructura", follow_redirects=False).status_code == 403
    assert cliente.post(f"/publicaciones/{r.id}/estado", data={"estado": "resuelto"}).status_code == 403
    entrar(cliente, "coordi.ejemplo")
    pagina = cliente.get("/comision/infraestructura")
    assert "Fuga en el lavamanos" in pagina.text and "Baño del segundo nivel" in pagina.text


def test_publicar_y_cambiar_estado_desde_la_pagina(cliente, sesion, gente):
    entrar(cliente, "infra.ejemplo")
    respuesta = cliente.post("/comision/infraestructura/publicar", data={
        "tipo": "reporte", "titulo": "Internet caído", "lugar": "Sala", "texto": "Desde ayer",
    })
    assert respuesta.status_code == 200 and "Publicado" in respuesta.text and "Internet caído" in respuesta.text
    r = sesion.scalars(select(Publicacion)).one()
    respuesta = cliente.post(f"/publicaciones/{r.id}/estado", data={"estado": "en_proceso"})
    assert "Estado cambiado" in respuesta.text and "En proceso" in respuesta.text
    # Con HTMX un error se muestra en la misma vista (código 200)
    respuesta = cliente.post(f"/publicaciones/{r.id}/estado", data={"estado": "en_proceso"}, headers={"HX-Request": "true"})
    assert respuesta.status_code == 200 and "Ya está en" in respuesta.text


def test_inicio_muestra_anuncios_y_reglamento(cliente, sesion, gente):
    anuncio(sesion, gente["proyectos"])
    entrar(cliente, "infra.ejemplo")
    pagina = cliente.get("/").text
    assert "Últimos anuncios" in pagina and "Reunión quincenal el sábado" in pagina
    assert 'href="/reglamento"' in pagina


def test_reglamento_desde_la_pagina(cliente, sesion, gente):
    entrar(cliente, "fin.ejemplo")
    assert "Todavía no se ha subido" in cliente.get("/reglamento").text
    respuesta = cliente.post("/reglamento", files={"archivo": ("r.pdf", PDF, "application/pdf")})
    assert respuesta.status_code == 400 and "Solo Asuntos internos" in respuesta.text

    entrar(cliente, "internos.ejemplo")
    respuesta = cliente.post("/reglamento", files={"archivo": ("r.pdf", PDF, "application/pdf")})
    assert respuesta.status_code == 200 and "Reglamento actualizado" in respuesta.text
    r = sesion.scalars(select(Reglamento)).one()

    entrar(cliente, "fin.ejemplo")  # lo lee cualquiera
    pdf = cliente.get(f"/reglamento/{r.id}/pdf")
    assert pdf.headers["content-type"] == "application/pdf" and pdf.content == PDF
