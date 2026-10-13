"""La cuenta del plano: escala, vista y grilla. Pura: no lanza GDAL ni dibuja nada.

## El sistema de referencia es el del archivo, y no se adivina

Todo aquí se calcula **en el sistema del archivo**. La grilla se rotula con sus coordenadas, el
plano se corta en ese sistema (sin reproyectar) y el norte que se dibuja es el **norte de
cuadrícula** de ese sistema: en una proyección UTM no coincide con el verdadero (la convergencia de
meridianos), y el plano lo dice. Con un sistema geográfico (grados) la escala **cambia con la
latitud**: se calcula en el centro de la vista y el plano escribe «en el centro» junto a ella.

## La escala es nominal

Se elige de la serie normal (1:100, 1:200, 1:250, 1:500, 1:1000…) la **más grande que deja la vista
entera en el marco**. Con una escala pedida a mano que no cabe, el plano muestra la parte central
y lo dice: es una decisión de la persona, no un error.

## Qué mide la prueba y con qué

Esta cuenta se contrasta con **lo que PDFium lee del PDF** (la posición de las etiquetas de la
grilla y de la imagen en la página) y con `gdaltransform` (las esquinas de la imagen): ver
`test_oraculo.py`. No con otra ejecución de estas mismas funciones.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

#: La serie normal de escalas de plano (el denominador).
ESCALAS_NORMALES = (
    100,
    200,
    250,
    500,
    1000,
    2000,
    2500,
    5000,
    10000,
    20000,
    25000,
    50000,
    100000,
    200000,
    250000,
    500000,
    1000000,
    2500000,
    5000000,
    10000000,
)


class SinCrs(ValueError):
    """El archivo no trae un sistema que lo ubique: el plano se detiene (regla 3)."""


@dataclass(frozen=True)
class Medida:
    """Metros por unidad del sistema del archivo, en cada eje (distintos solo en grados)."""

    m_por_unidad_x: float
    m_por_unidad_y: float
    es_geografico: bool
    unidad: str


def medida_del_sistema(wkt: str, centro_xy: tuple[float, float]) -> Medida:
    """Cuántos metros mide una unidad del sistema del archivo, **en el centro de la vista**."""
    from pyproj import CRS
    from pyproj.exceptions import CRSError

    if not (wkt or "").strip():
        raise SinCrs("El archivo no declara sistema de referencia.")
    try:
        crs = CRS.from_wkt(wkt)
    except CRSError as fallo:
        raise SinCrs("El sistema de referencia del archivo no se entiende.") from fallo
    if crs.is_geographic:
        geod = crs.get_geod()
        lon, lat = centro_xy
        # Un grado de longitud en el paralelo del centro y un grado de latitud, por geodesia.
        _, _, ancho = geod.inv(lon - 0.5, lat, lon + 0.5, lat)
        _, _, alto = geod.inv(lon, lat - 0.5, lon, lat + 0.5)
        return Medida(abs(ancho), abs(alto), True, "grados")
    if not crs.is_projected:
        raise SinCrs("El sistema de referencia del archivo no ubica el plano en la Tierra.")
    factor = crs.axis_info[0].unit_conversion_factor
    nombre = (crs.axis_info[0].unit_name or "").lower()
    return Medida(factor, factor, False, "m" if nombre in ("metre", "meter") else nombre or "m")


@dataclass(frozen=True)
class Vista:
    """Lo que enseña el marco del mapa, en el sistema del archivo."""

    xmin: float
    ymin: float
    xmax: float
    ymax: float
    marco_ancho_mm: float
    marco_alto_mm: float
    escala: int
    #: ``True`` si el marco no alcanza para la imagen entera a esa escala (escala pedida a mano).
    recortada: bool

    @property
    def ancho(self) -> float:
        return self.xmax - self.xmin

    @property
    def alto(self) -> float:
        return self.ymax - self.ymin


def _extension_en_marco(escala: int, marco_mm: float, m_por_unidad: float) -> float:
    """Cuántas unidades del sistema caben en `marco_mm` a la escala dada."""
    return (marco_mm / 1000.0) * escala / m_por_unidad


def calcular_vista(
    caja: tuple[float, float, float, float],
    marco_mm: tuple[float, float],
    medida: Medida,
    *,
    ampliacion: float = 1.0,
    escala: int | None = None,
) -> Vista:
    """La vista centrada en `caja` (xmin, ymin, xmax, ymax): la escala más grande de la serie que
    deja `caja` × `ampliacion` entera en el marco, o la pedida."""
    xmin, ymin, xmax, ymax = caja
    centro_x, centro_y = (xmin + xmax) / 2, (ymin + ymax) / 2
    ancho_m = (xmax - xmin) * medida.m_por_unidad_x * ampliacion
    alto_m = (ymax - ymin) * medida.m_por_unidad_y * ampliacion
    marco_ancho, marco_alto = marco_mm
    if ancho_m <= 0 or alto_m <= 0:
        raise ValueError("La imagen no tiene extensión.")
    # La escala mínima con la que cabe: ground / (marco en m).
    minima = max(ancho_m / (marco_ancho / 1000.0), alto_m / (marco_alto / 1000.0))
    recortada = False
    if escala is None:
        escala = next((e for e in ESCALAS_NORMALES if e >= minima), math.ceil(minima / 1000) * 1000)
    else:
        recortada = escala < minima
    mitad_x = _extension_en_marco(escala, marco_ancho, medida.m_por_unidad_x) / 2
    mitad_y = _extension_en_marco(escala, marco_alto, medida.m_por_unidad_y) / 2
    return Vista(
        centro_x - mitad_x,
        centro_y - mitad_y,
        centro_x + mitad_x,
        centro_y + mitad_y,
        marco_ancho,
        marco_alto,
        int(escala),
        recortada,
    )


def intervalo_de_grilla(extension: float, divisiones: int) -> float:
    """Un paso «redondo» (1, 2 o 5 por una potencia de diez) que da cerca de `divisiones` líneas."""
    if extension <= 0 or divisiones < 1:
        raise ValueError("Extensión o divisiones no válidas.")
    crudo = extension / divisiones
    potencia = 10 ** math.floor(math.log10(crudo))
    for factor in (1, 2, 5):
        if crudo <= factor * potencia * 1.0000001:
            return factor * potencia
    return 10 * potencia


def marcas(minimo: float, maximo: float, paso: float) -> list[float]:
    """Los múltiplos de `paso` dentro de `[minimo, maximo]`, sin errores de coma flotante."""
    primero = math.ceil(minimo / paso - 1e-9)
    ultimo = math.floor(maximo / paso + 1e-9)
    decimales = max(0, -math.floor(math.log10(paso)) + 1)
    return [round(i * paso, decimales) for i in range(primero, ultimo + 1)]


def decimales_de(paso: float) -> int:
    """Cuántos decimales hacen falta para rotular un múltiplo de `paso` sin redondear."""
    for decimales in range(0, 10):
        if abs(round(paso, decimales) - paso) < 1e-9 * max(1.0, abs(paso)):
            return decimales
    return 9


def rotulo(valor: float, paso: float, *, geografico: bool) -> str:
    """El texto de una marca: números sin separador de miles (se leen igual en cualquier lector) y
    punto decimal, con los decimales justos. Grados con su signo."""
    decimales = decimales_de(paso)
    texto = f"{valor:.{decimales}f}"
    return f"{texto}°" if geografico else texto


def barra_de_escala(escala: int, maximo_mm: float) -> tuple[float, str, int]:
    """El largo de la barra gráfica: `(largo_en_mm, texto_del_total, tramos)`.

    El total es el mayor número redondo (1, 2 o 5 por una potencia de diez) de metros que **cabe
    en `maximo_mm`** de papel: la barra nunca se sale de su columna.
    """
    maximo_m = maximo_mm / 1000.0 * escala
    potencia = 10 ** math.floor(math.log10(maximo_m))
    total_m = max(f * potencia for f in (1, 2, 5, 10) if f * potencia <= maximo_m * 1.0000001)
    largo_mm = total_m / escala * 1000.0
    tramos = 4 if _es_redondo(total_m / 4) else 2
    texto = f"{total_m / 1000:g} km" if total_m >= 1000 else f"{total_m:g} m"
    return largo_mm, texto, tramos


def _es_redondo(valor: float) -> bool:
    """¿Es `valor` un número «presentable» (1, 2, 2,5 o 5 por una potencia de diez)?"""
    if valor <= 0:
        return False
    potencia = 10 ** math.floor(math.log10(valor))
    return round(valor / potencia, 6) in (1.0, 2.0, 2.5, 5.0)


def factor_de_texto(papel_ancho_mm: float) -> float:
    """Cuánto crecen los rótulos con el papel: A4 = 1, A0 ≈ 2,6 (los textos de un A0 se leen a
    metro y medio, no a la distancia de un A4)."""
    return (papel_ancho_mm / 297.0) ** 0.7
