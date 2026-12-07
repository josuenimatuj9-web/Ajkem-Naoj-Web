"""Imágenes de boletas: se revisan, se achican y se guardan en la base."""

from io import BytesIO

from PIL import Image, ImageOps, UnidentifiedImageError

# Lo más que se acepta subir (las fotos de celular pesan de 3 a 5 MB)
TAMANO_MAXIMO = 10 * 1024 * 1024
# Lado más largo de la imagen guardada: se sigue leyendo bien la boleta
LADO_MAXIMO = 1600
CALIDAD_JPEG = 80
FORMATOS_ACEPTADOS = {"JPEG", "PNG", "WEBP", "GIF", "BMP", "MPO"}

# Evita imágenes trampa enormes que llenen la memoria del servidor
Image.MAX_IMAGE_PIXELS = 40_000_000


class ImagenInvalida(Exception):
    """El archivo no es una imagen que se pueda usar."""


def preparar_imagen(datos: bytes) -> tuple[bytes, str]:
    """Revisa que sea una imagen y la convierte a JPEG achicado.

    Devuelve (contenido, tipo). Se vuelve a dibujar la imagen desde cero,
    así no se guarda nada escondido dentro del archivo original
    (ubicación GPS, datos del teléfono, etc.).
    """
    if not datos:
        raise ImagenInvalida("El archivo está vacío.")
    if len(datos) > TAMANO_MAXIMO:
        raise ImagenInvalida("La imagen pesa más de 10 MB.")
    try:
        with Image.open(BytesIO(datos)) as original:
            if original.format not in FORMATOS_ACEPTADOS:
                raise ImagenInvalida("Solo se aceptan imágenes (JPG, PNG o captura de pantalla).")
            imagen = ImageOps.exif_transpose(original)  # endereza fotos de celular
            imagen = imagen.convert("RGB")
            imagen.thumbnail((LADO_MAXIMO, LADO_MAXIMO))
            salida = BytesIO()
            imagen.save(salida, format="JPEG", quality=CALIDAD_JPEG, optimize=True)
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError):
        raise ImagenInvalida("Solo se aceptan imágenes (JPG, PNG o captura de pantalla).") from None
    return salida.getvalue(), "image/jpeg"


def preparar_comprobante(datos: bytes) -> tuple[bytes, str]:
    """Acepta una imagen (se achica y se limpia) o un PDF (se guarda tal cual).

    Los PDF sirven para facturas electrónicas (FEL) y boletas del banco.
    """
    if datos and datos[:5] == b"%PDF-":
        if len(datos) > TAMANO_MAXIMO:
            raise ImagenInvalida("El archivo pesa más de 10 MB.")
        return datos, "application/pdf"
    try:
        return preparar_imagen(datos)
    except ImagenInvalida as error:
        if "Solo se aceptan" in str(error):
            raise ImagenInvalida("Solo se aceptan imágenes (JPG, PNG o captura de pantalla) o PDF.") from None
        raise
