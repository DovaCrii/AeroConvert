"""Cortar con GDAL la vista del plano: un PNG de la imagen **en el sistema del archivo**.

Reutiliza el motor del visor (`apps/visor/motor.py`: GDAL ejecutado aparte, con plazo, sin shell y
con `GDAL_PAM_ENABLED=NO`) y su `fuente_para` (un VRT de 8 bits para lo que no lo es). Lo que cambia
respecto a una tesela es que **no se reproyecta**: sin `-t_srs`, `gdalwarp` deja el sistema del
archivo, y el plano lleva su grilla en ese mismo sistema. Lo que cae fuera de la imagen queda
transparente (`-dstalpha`), no negro.

## El camino de la salida (reglas 1 y 5)

`gdalwarp` escribe a `<destino>.parcial`; se **verifica leyéndolo** con Pillow (que exista, que
decodifique entero, que mida lo pedido y que no sea todo transparente: el código de salida de GDAL
no es la prueba) y solo entonces `os.replace()`. El original solo se abre para leer.
"""

from __future__ import annotations

import os
from pathlib import Path

from PIL import Image, UnidentifiedImageError

from apps.visor import cache, motor, teselas
from apps.visor.capa import Capa

from .geometria import Vista

#: Píxeles por pulgada que se busca en el papel, y el tope por lado: un A0 a 200 ppp serían 8 000
#: píxeles y cientos de megas en memoria al componer el PDF.
PPP_OBJETIVO = 200
LADO_MAXIMO_PX = 5000
LADO_MINIMO_PX = 64
PLAZO_CORTE_S = 240


def tamano_en_pixeles(vista: Vista) -> tuple[int, int]:
    """El tamaño del PNG: el del marco a `PPP_OBJETIVO`, sin pasar de `LADO_MAXIMO_PX`."""
    ancho = vista.marco_ancho_mm / 25.4 * PPP_OBJETIVO
    alto = vista.marco_alto_mm / 25.4 * PPP_OBJETIVO
    reduccion = min(1.0, LADO_MAXIMO_PX / max(ancho, alto))
    return (
        max(LADO_MINIMO_PX, round(ancho * reduccion)),
        max(LADO_MINIMO_PX, round(alto * reduccion)),
    )


def argumentos_de_corte(
    fuente: Path, destino: Path, vista: Vista, ancho_px: int, alto_px: int
) -> list[str]:
    """Los argumentos de `gdalwarp`. Aparte para poder leerlos y probarlos: **sin `-t_srs`**."""
    return [
        "-q",
        "-overwrite",
        "-of",
        "PNG",
        "-te",
        *(repr(float(v)) for v in (vista.xmin, vista.ymin, vista.xmax, vista.ymax)),
        "-ts",
        str(ancho_px),
        str(alto_px),
        "-r",
        "bilinear",
        "-dstalpha",
        str(fuente),
        str(destino),
    ]


def verificar_png(ruta: Path, ancho_px: int, alto_px: int) -> None:
    """Lee la salida entera. Levanta `ErrorDeGdal` (`sin-salida` o `salida-invalida`)."""
    try:
        if not ruta.is_file() or ruta.stat().st_size == 0:
            raise motor.ErrorDeGdal("GDAL no dejó la imagen del plano.", "sin-salida")
        with Image.open(ruta) as imagen:
            imagen.load()
            if imagen.format != "PNG" or imagen.size != (ancho_px, alto_px):
                raise motor.ErrorDeGdal(
                    f"La imagen del plano salió de {imagen.size[0]} × {imagen.size[1]} y no de "
                    f"{ancho_px} × {alto_px}.",
                    "salida-invalida",
                )
            alfa = imagen.convert("RGBA").getchannel("A")
            if alfa.getextrema()[1] == 0:
                raise motor.ErrorDeGdal(
                    "El corte salió vacío: la vista no toca la imagen.", "salida-invalida"
                )
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError) as fallo:
        raise motor.ErrorDeGdal(
            f"La imagen que dejó GDAL no se lee: {fallo}", "salida-invalida"
        ) from fallo


def cortar(ruta: Path, capa: Capa, vista: Vista, destino: Path) -> tuple[int, int]:
    """Corta `vista` del archivo `ruta` a `destino` (un PNG) y devuelve su tamaño en píxeles."""
    ancho_px, alto_px = tamano_en_pixeles(vista)
    fuente = teselas.fuente_para(ruta, capa, cache.clave_de(ruta))
    parcial = cache.nombre_de_parcial(destino)
    try:
        motor.correr(
            "gdalwarp",
            argumentos_de_corte(fuente, parcial, vista, ancho_px, alto_px),
            plazo_s=PLAZO_CORTE_S,
        )
        verificar_png(parcial, ancho_px, alto_px)
        os.replace(parcial, destino)
    finally:
        parcial.unlink(missing_ok=True)
    return ancho_px, alto_px
