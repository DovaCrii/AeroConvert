"""Generar un plano: de un archivo y unos datos del cajetín a un PDF verificado.

## El camino, y dónde se detiene

1. **GDAL.** Sin GDAL no hay plano: se dice con su motivo y su alternativa (regla 4), no se entrega
   otra cosa.
2. **El archivo.** Solo `.tif`/`.tiff` por `entrada.resolver` (lo comprueba la vista). La ficha sale
   de `apps/visor/capa.py`. **Sin sistema de referencia, el plano se detiene** (regla 3, motivo
   `capa-sin-crs`): no lleva valor por omisión ni «el más probable».
3. **Los puntos** (solo el plano de puntos): hace falta que la persona **confirme** que están en el
   sistema del archivo, y que ese sistema sea proyectado.
4. **La vista y el corte** (`geometria`, `corte`): GDAL corta del original en solo lectura.
5. **El PDF** (`plano`): se escribe a `<nombre>.pdf.parcial`, **se verifica leyéndolo con otro
   lector (pypdf)** —que tenga una página del tamaño del papel pedido y que lleve los textos que
   deben estar— y solo entonces `os.replace()` (reglas 1 y 5).

El original no se toca: GDAL lo abre en solo lectura y sin `.aux.xml` (`GDAL_PAM_ENABLED=NO`), y lo
único que se escribe vive en una carpeta temporal propia que se borra al terminar.
"""

from __future__ import annotations

import logging
import os
import tempfile
from pathlib import Path

from apps.formats.crs import DECLARADO, INCRUSTADO, Crs, epsg
from apps.visor import cache, motor
from apps.visor import capa as capa_mod

from . import corte, geometria, plano
from . import plantilla as plantilla_mod
from . import puntos as puntos_mod

registro = logging.getLogger(__name__)

#: Cuánto se ampliará una escala pedida a mano como mucho (más allá es un error de dedo).
ESCALA_MINIMA = 10
ESCALA_MAXIMA = 50_000_000
LARGO_MAXIMO_DE_CAMPO = 80


class ErrorDeMapa(Exception):
    """El plano no se pudo hacer. `codigo` es un motivo estable de `apps/jobs/motivos.py`."""

    def __init__(self, mensaje: str, codigo: str, *, sugerencia: str = ""):
        super().__init__(mensaje)
        self.codigo = codigo
        self.sugerencia = sugerencia


def _limpio(texto: str) -> str:
    """Un campo del cajetín: una sola línea, sin caracteres de control, de largo acotado."""
    sin_control = "".join(ch if ch.isprintable() else " " for ch in (texto or ""))
    return " ".join(sin_control.split())[:LARGO_MAXIMO_DE_CAMPO]


def cajetin_de(cliente="", proyecto="", fecha="", revision="") -> plano.Cajetin:
    return plano.Cajetin(_limpio(cliente), _limpio(proyecto), _limpio(fecha), _limpio(revision))


def _con_gdal() -> None:
    disponibilidad = motor.disponibilidad()
    if not disponibilidad.disponible:
        raise ErrorDeMapa(
            disponibilidad.mensaje,
            disponibilidad.codigo_motivo,
            sugerencia=disponibilidad.sugerencia,
        )


def _ficha(ruta: Path):
    try:
        capa = capa_mod.con_cache(ruta, cache.clave_de(ruta))
    except motor.ErrorDeGdal as fallo:
        raise ErrorDeMapa(str(fallo), fallo.codigo) from fallo
    except OSError as fallo:
        raise ErrorDeMapa("Ese archivo ya no está.", "origen-no-legible") from fallo
    if not capa.dibujable:
        raise ErrorDeMapa(capa.detalle or "El archivo no se puede dibujar.", capa.motivo)
    return capa


def _crs_del_archivo(capa) -> Crs:
    """El sistema como lo declara el archivo: nada supuesto."""
    if capa.epsg:
        return epsg(capa.epsg, origen=INCRUSTADO)
    return Crs("", "", wkt=capa.wkt, origen=INCRUSTADO, nombre=capa.sistema)


def _caja(capa) -> tuple[float, float, float, float]:
    xs = [p[0] for p in capa.esquinas]
    ys = [p[1] for p in capa.esquinas]
    return min(xs), min(ys), max(xs), max(ys)


def _leer_puntos(
    texto: str, confirmado: bool, capa, medida: geometria.Medida
) -> list[puntos_mod.PuntoDeControl]:
    if not confirmado:
        raise ErrorDeMapa("No se confirmó el sistema de los puntos.", "mapa-puntos-sin-sistema")
    if medida.es_geografico:
        raise ErrorDeMapa("Los puntos de control van en metros.", "mapa-puntos-en-grados")
    # Lo que la persona confirmó es «están en el sistema del archivo»: queda dicho en el origen.
    crs = _crs_del_archivo(capa)
    crs = Crs(crs.autoridad, crs.codigo, crs.wkt, DECLARADO, crs.nombre)
    try:
        lista = puntos_mod.leer(texto, crs)
    except puntos_mod.PuntosInvalidos as fallo:
        donde = f" (línea {fallo.linea})" if fallo.linea else ""
        raise ErrorDeMapa(f"{fallo}{donde}", "mapa-puntos-invalidos") from fallo
    if not lista:
        raise ErrorDeMapa("No hay ningún punto de control.", "mapa-sin-puntos")
    return lista


def verificar_pdf(ruta: Path, papel: str, textos: list[str]) -> None:
    """Lee el PDF **con otro lector (pypdf)**, no con el que lo escribió (regla 1).

    Una página, del tamaño del papel (±0,5 mm) y con cada texto de `textos` dentro.
    """
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError

    ancho, alto = plantilla_mod.PAPELES_MM[papel]
    try:
        if not ruta.is_file() or ruta.stat().st_size == 0:
            raise ErrorDeMapa("No quedó ningún PDF.", "sin-salida")
        lector = PdfReader(str(ruta))
        if len(lector.pages) != 1:
            raise ErrorDeMapa("El PDF no tiene una sola página.", "salida-invalida")
        pagina = lector.pages[0]
        w_mm = float(pagina.mediabox.width) * 25.4 / 72
        h_mm = float(pagina.mediabox.height) * 25.4 / 72
        if abs(w_mm - ancho) > 0.5 or abs(h_mm - alto) > 0.5:
            raise ErrorDeMapa(
                f"El PDF mide {w_mm:.1f} × {h_mm:.1f} mm y no {ancho:.0f} × {alto:.0f}.",
                "salida-invalida",
            )
        contenido = pagina.extract_text() or ""
    except (PyPdfError, OSError, ValueError, KeyError) as fallo:
        raise ErrorDeMapa(f"El PDF que salió no se lee: {fallo}", "salida-invalida") from fallo
    faltan = [t for t in textos if t not in contenido]
    if faltan:
        raise ErrorDeMapa(f"Al PDF le faltan textos que debía llevar: {faltan}.", "salida-invalida")


def generar(
    *,
    ruta: Path,
    nombre_archivo: str,
    plantilla_id: str,
    papel: str,
    cajetin: plano.Cajetin,
    escala: int | None = None,
    texto_de_puntos: str = "",
    puntos_en_el_sistema_del_archivo: bool = False,
) -> bytes:
    """El PDF del plano, ya verificado. Levanta `ErrorDeMapa` con motivo si no se puede."""
    plantilla = plantilla_mod.obtener(plantilla_id)
    if plantilla is None or papel not in plantilla.papeles:
        raise ErrorDeMapa("Ese plano o ese papel no existe.", "mapa-parametros-invalidos")
    if escala is not None and not (ESCALA_MINIMA <= escala <= ESCALA_MAXIMA):
        raise ErrorDeMapa("La escala pedida no es razonable.", "mapa-parametros-invalidos")

    _con_gdal()
    capa = _ficha(ruta)
    caja = _caja(capa)
    centro = ((caja[0] + caja[2]) / 2, (caja[1] + caja[3]) / 2)
    try:
        medida = geometria.medida_del_sistema(capa.wkt, centro)
    except geometria.SinCrs as fallo:
        raise ErrorDeMapa(str(fallo), "capa-sin-crs") from fallo

    lista = []
    if plantilla.tipo == "puntos":
        lista = _leer_puntos(texto_de_puntos, puntos_en_el_sistema_del_archivo, capa, medida)

    disp = plano.disposicion(plantilla, papel)
    vista = geometria.calcular_vista(
        caja, disp.marco_mm, medida, ampliacion=plantilla.ampliacion, escala=escala
    )

    with tempfile.TemporaryDirectory(prefix="aeroconvert-mapa-") as carpeta:
        trabajo = Path(carpeta)
        png = trabajo / "vista.png"
        try:
            corte.cortar(ruta, capa, vista, png)
        except motor.ErrorDeGdal as fallo:
            raise ErrorDeMapa(str(fallo), fallo.codigo) from fallo
        contenido = plano.Contenido(
            plantilla=plantilla,
            disp=disp,
            vista=vista,
            medida=medida,
            imagen=png,
            nombre_archivo=nombre_archivo,
            sistema=capa.sistema,
            epsg=capa.epsg,
            cajetin=cajetin,
            puntos=lista,
            contorno=[(p[0], p[1]) for p in capa.esquinas],
            centro_4326=(capa.centro_4326[0], capa.centro_4326[1]) if capa.centro_4326 else None,
            titulo=plantilla.titulo,
        )
        destino = trabajo / "plano.pdf"
        parcial = trabajo / "plano.pdf.parcial"
        try:
            plano.componer(contenido, parcial)
            verificar_pdf(
                parcial,
                papel,
                [plantilla.titulo, f"1:{vista.escala}", "Sistema de referencia"],
            )
            os.replace(parcial, destino)
        except ErrorDeMapa:
            raise
        except Exception as fallo:  # reportlab no tiene una familia de errores propia
            registro.exception("No se pudo componer el plano de %s", nombre_archivo)
            raise ErrorDeMapa("No se pudo componer el PDF del plano.", "error-del-motor") from fallo
        finally:
            parcial.unlink(missing_ok=True)
        return destino.read_bytes()
