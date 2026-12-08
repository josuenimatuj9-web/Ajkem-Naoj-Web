"""PDF del cuadre con el formato del acta (S3-03)."""

from app.finanzas_mes import nombre_mes


def pdf_del_cuadre(cuadre, cerrado_por: str = "") -> bytes:
    """El acta del mes en PDF. Si el mes no está cerrado sale marcada como BORRADOR."""
    from app.plantillas import plantillas

    # WeasyPrint se carga aquí, después de leer .env (en Windows necesita la ruta de MSYS2)
    from weasyprint import HTML

    html = plantillas.get_template("cuadre_pdf.html").render(
        cuadre=cuadre,
        titulo=f"CUADRE {nombre_mes(cuadre.mes).upper()}",
        borrador=not cuadre.cerrado,
        cerrado_por=cerrado_por,
    )
    return HTML(string=html).write_pdf()
