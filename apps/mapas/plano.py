"""Componer el PDF del plano con reportlab: marco, grilla, norte, escala, leyenda, CRS y cajetín.

Todo es **vectorial** salvo la imagen cortada por GDAL (`corte.py`): líneas, textos y símbolos son
trazos del PDF, así que se leen, se buscan y se amplían sin perder nada. Se dibuja en milímetros
(`lienzo.scale(mm, mm)`), de modo que cada cifra del código es una medida sobre el papel.

## La disposición

```
┌────────────────────────────────────────────┬──────────────┐
│  ┌──────────────────────────────────────┐  │ Título       │
│  │                                      │  │ Norte        │
│E │       marco del mapa (imagen)        │  │ Escala, barra│
│t │                                      │  │ Leyenda      │
│q │                                      │  │ Sistema (CRS)│
│  └──────────────────────────────────────┘  │ Puntos       │
│     etiquetas de la grilla                 │ Cajetín      │
└────────────────────────────────────────────┴──────────────┘
```

Siempre apaisado. Los rótulos crecen con el papel (`geometria.factor_de_texto`).

## Lo que el plano no hace

- **No dibuja un mapa base**: no hay teselas de internet (D5). El fondo es la propia imagen.
- **No inventa el norte**: dibuja el de cuadrícula del sistema del archivo y lo dice.
- **No escribe lo que no sabe**: sin EPSG declarado en el archivo, lo escribe así («EPSG: el archivo
  no lo declara») y deja el nombre del sistema tal cual lo trae.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from reportlab.lib.colors import Color, black, white
from reportlab.lib.units import mm
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas

from . import geometria
from .plantilla import PAPELES_MM, Plantilla
from .puntos import PuntoDeControl

FUENTE = "Helvetica"
FUENTE_NEGRITA = "Helvetica-Bold"

#: Un punto tipográfico en milímetros (el lienzo se dibuja en mm, los tamaños se piensan en pt).
PT = 25.4 / 72

GRIS_TEXTO = Color(0.30, 0.30, 0.30)
GRIS_LINEA = Color(0.25, 0.25, 0.25)
GRIS_FONDO = Color(0.94, 0.94, 0.94)
#: Naranja oscuro: sobre blanco pasa 4,5:1; y nunca va solo, siempre con forma y texto.
ACENTO = Color(0.70, 0.27, 0.0)


@dataclass(frozen=True)
class Cajetin:
    """Lo que aporta la persona. Vacío se escribe como raya, no se inventa."""

    cliente: str = ""
    proyecto: str = ""
    fecha: str = ""
    revision: str = ""


@dataclass
class Disposicion:
    """Dónde cae cada parte, en milímetros desde la esquina inferior izquierda del papel."""

    papel: str
    ancho: float
    alto: float
    factor: float
    margen: float
    marco: tuple[float, float, float, float]  # x0, y0, ancho, alto del marco del mapa
    panel: tuple[float, float, float, float]  # x0, y0, ancho, alto del panel derecho

    @property
    def marco_mm(self) -> tuple[float, float]:
        return self.marco[2], self.marco[3]


def disposicion(plantilla: Plantilla, papel: str) -> Disposicion:
    ancho, alto = PAPELES_MM[papel]
    f = geometria.factor_de_texto(ancho)
    m = plantilla.margen_mm
    panel_ancho = plantilla.panel_mm * f
    banda_izq, banda_abajo, banda_arriba, banda_der = 15.0 * f, 8.0 * f, 3.5 * f, 3.5 * f
    x0 = m + banda_izq
    y0 = m + banda_abajo
    x1 = ancho - m - panel_ancho - banda_der
    y1 = alto - m - banda_arriba
    return Disposicion(
        papel=papel,
        ancho=ancho,
        alto=alto,
        factor=f,
        margen=m,
        marco=(x0, y0, x1 - x0, y1 - y0),
        panel=(ancho - m - panel_ancho, m, panel_ancho, alto - 2 * m),
    )


@dataclass
class Contenido:
    plantilla: Plantilla
    disp: Disposicion
    vista: geometria.Vista
    medida: geometria.Medida
    #: El PNG que cortó GDAL (de la vista entera), o `None` si no hay.
    imagen: Path | None
    nombre_archivo: str
    sistema: str
    epsg: str
    cajetin: Cajetin
    puntos: list[PuntoDeControl] = field(default_factory=list)
    #: El contorno de la imagen en el sistema del archivo (para el plano de ubicación).
    contorno: list[tuple[float, float]] = field(default_factory=list)
    centro_4326: tuple[float, float] | None = None
    titulo: str = ""


class _Pluma:
    """El lienzo con atajos en milímetros y rótulos que se ajustan sin salirse de su caja."""

    def __init__(self, lienzo: canvas.Canvas, f: float):
        self.c = lienzo
        self.f = f

    def tam(self, pt: float) -> float:
        return pt * self.f * PT

    def texto(
        self, x, y, cadena, pt=7.0, *, negrita=False, centro=False, derecha=False, gris=False
    ):
        fuente = FUENTE_NEGRITA if negrita else FUENTE
        self.c.setFont(fuente, self.tam(pt))
        self.c.setFillColor(GRIS_TEXTO if gris else black)
        if centro:
            self.c.drawCentredString(x, y, cadena)
        elif derecha:
            self.c.drawRightString(x, y, cadena)
        else:
            self.c.drawString(x, y, cadena)

    def ancho(self, cadena, pt=7.0, *, negrita=False) -> float:
        return stringWidth(cadena, FUENTE_NEGRITA if negrita else FUENTE, self.tam(pt))

    def ajustado(
        self, cadena: str, pt: float, maximo: float, *, negrita=False
    ) -> tuple[str, float]:
        """El mayor tamaño (hasta 60 % del pedido) en que `cadena` cabe en `maximo`; si ni así,
        la corta con «…». Nunca la deja salirse de su caja."""
        tamano = pt
        while tamano > pt * 0.6 and self.ancho(cadena, tamano, negrita=negrita) > maximo:
            tamano -= pt * 0.05
        while len(cadena) > 1 and self.ancho(cadena, tamano, negrita=negrita) > maximo:
            cadena = cadena[:-2].rstrip() + "…"
        return cadena, tamano

    def partir(self, cadena: str, pt: float, maximo: float, *, negrita=False) -> list[str]:
        """Parte `cadena` en renglones de ancho `maximo` (por palabras; una palabra más larga que
        la caja se corta por letras)."""
        renglones: list[str] = []
        actual = ""
        for palabra in cadena.split():
            candidata = f"{actual} {palabra}".strip()
            if self.ancho(candidata, pt, negrita=negrita) <= maximo:
                actual = candidata
                continue
            if actual:
                renglones.append(actual)
            while self.ancho(palabra, pt, negrita=negrita) > maximo and len(palabra) > 1:
                corte = len(palabra)
                while corte > 1 and self.ancho(palabra[:corte], pt, negrita=negrita) > maximo:
                    corte -= 1
                renglones.append(palabra[:corte])
                palabra = palabra[corte:]
            actual = palabra
        if actual:
            renglones.append(actual)
        return renglones or [""]


def _a_pagina(c: Contenido, x: float, y: float) -> tuple[float, float]:
    """De coordenadas del sistema del archivo a milímetros del papel."""
    x0, y0, ancho, alto = c.disp.marco
    v = c.vista
    return x0 + (x - v.xmin) / v.ancho * ancho, y0 + (y - v.ymin) / v.alto * alto


def _dentro(c: Contenido, x: float, y: float) -> bool:
    v = c.vista
    return v.xmin <= x <= v.xmax and v.ymin <= y <= v.ymax


def _grilla(p: _Pluma, c: Contenido) -> None:
    """Las líneas de la grilla, en el sistema del archivo (dentro del recorte del marco)."""
    x0, y0, ancho, alto = c.disp.marco
    v = c.vista
    f = c.disp.factor
    paso = geometria.intervalo_de_grilla(max(v.ancho, v.alto), c.plantilla.divisiones_de_grilla)
    p.c.saveState()
    p.c.setStrokeColor(GRIS_LINEA)
    p.c.setStrokeAlpha(0.55)
    p.c.setLineWidth(0.12 * f)
    for valor in geometria.marcas(v.xmin, v.xmax, paso):
        px, _ = _a_pagina(c, valor, v.ymin)
        p.c.line(px, y0, px, y0 + alto)
    for valor in geometria.marcas(v.ymin, v.ymax, paso):
        _, py = _a_pagina(c, v.xmin, valor)
        p.c.line(x0, py, x0 + ancho, py)
    p.c.restoreState()


def _contorno(p: _Pluma, c: Contenido) -> None:
    if len(c.contorno) < 3:
        return
    f = c.disp.factor
    ruta = p.c.beginPath()
    for n, (x, y) in enumerate(c.contorno):
        px, py = _a_pagina(c, x, y)
        (ruta.moveTo if n == 0 else ruta.lineTo)(px, py)
    ruta.close()
    p.c.setStrokeColor(ACENTO)
    p.c.setLineWidth(0.7 * f)
    p.c.setDash(2.2 * f, 1.2 * f)
    p.c.drawPath(ruta, stroke=1, fill=0)
    p.c.setDash()


def _triangulo(p: _Pluma, x: float, y: float, lado: float) -> None:
    ruta = p.c.beginPath()
    ruta.moveTo(x, y + lado * 0.62)
    ruta.lineTo(x - lado / 2, y - lado * 0.38)
    ruta.lineTo(x + lado / 2, y - lado * 0.38)
    ruta.close()
    p.c.setFillColor(ACENTO)
    p.c.setStrokeColor(white)
    p.c.setLineWidth(0.18 * p.f)
    p.c.drawPath(ruta, stroke=1, fill=1)


def _puntos(p: _Pluma, c: Contenido) -> int:
    """Dibuja los que caen en la vista y devuelve cuántos quedaron fuera."""
    f = c.disp.factor
    fuera = 0
    for punto in c.puntos:
        if not _dentro(c, punto.este_m, punto.norte_m):
            fuera += 1
            continue
        px, py = _a_pagina(c, punto.este_m, punto.norte_m)
        _triangulo(p, px, py, 3.4 * f)
        # El nombre sobre una placa blanca, para que se lea sobre cualquier imagen.
        largo = p.ancho(punto.nombre, 6.5, negrita=True)
        p.c.saveState()
        p.c.setFillColor(white)
        p.c.setFillAlpha(0.8)
        p.c.rect(px + 1.9 * f, py + 0.2 * f, largo + 0.8 * f, 2.6 * f, stroke=0, fill=1)
        p.c.restoreState()
        p.texto(px + 2.3 * f, py + 0.95 * f, punto.nombre, 6.5, negrita=True)
    return fuera


def _norte(p: _Pluma, c: Contenido, x: float, y: float) -> float:
    """La flecha del norte de cuadrícula, centrada en `x` con su punta arriba en `y`. Devuelve la
    `y` donde acaba lo dibujado."""
    f = c.disp.factor
    alto = 15.0 * f
    mitad = 3.2 * f
    base = y - alto
    # Mitad negra y mitad blanca: se distingue en blanco y negro, y sin depender del color.
    izquierda = p.c.beginPath()
    izquierda.moveTo(x, y)
    izquierda.lineTo(x - mitad, base)
    izquierda.lineTo(x, base + alto * 0.22)
    izquierda.close()
    derecha = p.c.beginPath()
    derecha.moveTo(x, y)
    derecha.lineTo(x + mitad, base)
    derecha.lineTo(x, base + alto * 0.22)
    derecha.close()
    p.c.setStrokeColor(black)
    p.c.setLineWidth(0.25 * f)
    p.c.setFillColor(black)
    p.c.drawPath(izquierda, stroke=1, fill=1)
    p.c.setFillColor(white)
    p.c.drawPath(derecha, stroke=1, fill=1)
    p.texto(x, y + 1.4 * f, "N", 10, negrita=True, centro=True)
    p.texto(x, base - 3.2 * f, "Norte de cuadrícula", 6.5, centro=True, gris=True)
    return base - 4.0 * f


def _barra(p: _Pluma, c: Contenido, x: float, y: float) -> float:
    """La escala gráfica con su rótulo; devuelve la `y` donde acaba lo dibujado."""
    f = c.disp.factor
    largo, total, tramos = geometria.barra_de_escala(
        c.vista.escala, (c.disp.panel[2] - 8.0 * f) * 0.95
    )
    p.texto(x, y - p.tam(10) * 0.8, f"Escala 1:{c.vista.escala}", 10, negrita=True)
    y_barra = y - 8.5 * f
    alto = 1.7 * f
    tramo = largo / tramos
    p.c.setStrokeColor(black)
    p.c.setLineWidth(0.2 * f)
    for i in range(tramos):
        p.c.setFillColor(black if i % 2 == 0 else white)
        p.c.rect(x + i * tramo, y_barra, tramo, alto, stroke=1, fill=1)
    total_m = float(total.split()[0]) * (1000 if total.endswith("km") else 1)
    unidad = "km" if total.endswith("km") else "m"
    for i in range(tramos + 1):
        valor = total_m * i / tramos / (1000 if unidad == "km" else 1)
        etiqueta = f"{valor:g}" + (f" {unidad}" if i == tramos else "")
        p.texto(x + i * tramo, y_barra - 3.0 * f, etiqueta, 6.5, centro=i < tramos)
    nota = "A la escala del papel elegido."
    if c.medida.es_geografico:
        nota = "En el centro de la vista (en grados la escala varía con la latitud)."
    final = y_barra - 4.8 * f
    for renglon in p.partir(nota, 6.0, c.disp.panel[2] - 6 * f):
        p.texto(x, final - 1.6 * f, renglon, 6.0, gris=True)
        final -= 2.8 * f
    return final - 1.5 * f


def _leyenda(p: _Pluma, c: Contenido, x: float, y: float, ancho: float, fuera: int) -> float:
    f = c.disp.factor
    p.texto(x, y - p.tam(8) * 0.8, "Leyenda", 8, negrita=True)
    y -= 6.2 * f
    paso = geometria.intervalo_de_grilla(
        max(c.vista.ancho, c.vista.alto), c.plantilla.divisiones_de_grilla
    )
    unidad = "°" if c.medida.es_geografico else " m"
    filas: list[tuple[str, str]] = [("linea", f"Grilla de coordenadas cada {paso:g}{unidad}")]
    if c.plantilla.lleva("puntos"):
        filas.append(("triangulo", "Punto de control"))
        if fuera:
            filas.append(("nada", f"{fuera} punto(s) fuera de este plano: no se dibujan."))
    if c.plantilla.lleva("contorno"):
        filas.append(("contorno", "Zona del plano ortofoto"))
    if c.imagen is not None:
        filas.append(("imagen", "Ortofoto (imagen del archivo)"))
    for simbolo, rotulo in filas:
        cx, cy = x + 2.5 * f, y - 1.2 * f
        if simbolo == "linea":
            p.c.setStrokeColor(GRIS_LINEA)
            p.c.setLineWidth(0.2 * f)
            p.c.line(x, cy, x + 5 * f, cy)
        elif simbolo == "triangulo":
            _triangulo(p, cx, cy, 3.4 * f)
        elif simbolo == "contorno":
            p.c.setStrokeColor(ACENTO)
            p.c.setLineWidth(0.7 * f)
            p.c.setDash(1.6 * f, 0.9 * f)
            p.c.rect(x, cy - 1.1 * f, 5 * f, 2.2 * f, stroke=1, fill=0)
            p.c.setDash()
        elif simbolo == "imagen":
            p.c.setFillColor(GRIS_FONDO)
            p.c.setStrokeColor(GRIS_LINEA)
            p.c.setLineWidth(0.2 * f)
            p.c.rect(x, cy - 1.1 * f, 5 * f, 2.2 * f, stroke=1, fill=1)
        for n, renglon in enumerate(p.partir(rotulo, 6.8, ancho - 7.5 * f)):
            p.texto(x + 7 * f, cy - p.tam(6.8) * 0.33 - n * 2.9 * f, renglon, 6.8)
        y -= 4.4 * f + max(0, len(p.partir(rotulo, 6.8, ancho - 7.5 * f)) - 1) * 2.9 * f
    return y - 1.0 * f


def _crs(p: _Pluma, c: Contenido, x: float, y: float, ancho: float) -> float:
    f = c.disp.factor
    p.texto(x, y - p.tam(8) * 0.8, "Sistema de referencia", 8, negrita=True)
    y -= 6.2 * f
    lineas = [c.sistema or "Sin nombre en el archivo"]
    lineas.append(f"EPSG:{c.epsg}" if c.epsg else "EPSG: el archivo no lo declara")
    lineas.append("Unidades: grados" if c.medida.es_geografico else f"Unidades: {c.medida.unidad}")
    for linea in lineas:
        for renglon in p.partir(linea, 7.0, ancho):
            p.texto(x, y - p.tam(7) * 0.8, renglon, 7)
            y -= 3.1 * f
    return y - 1.5 * f


def _tabla_de_puntos(p: _Pluma, c: Contenido, x: float, y: float, ancho: float, piso: float):
    """La tabla de puntos que cabe entre `y` y `piso`; si sobran, lo dice (no los esconde)."""
    f = c.disp.factor
    p.texto(x, y - p.tam(8) * 0.8, f"Puntos de control ({len(c.puntos)})", 8, negrita=True)
    y -= 6.0 * f
    fila = 3.2 * f
    capacidad = max(0, int((y - piso) / fila) - 1)
    visibles = c.puntos[:capacidad] if len(c.puntos) > capacidad else c.puntos
    col_e, col_n = x + ancho * 0.62, x + ancho
    p.texto(x, y - p.tam(6) * 0.8, "Nombre", 6, negrita=True, gris=True)
    p.texto(col_e, y - p.tam(6) * 0.8, "Este", 6, negrita=True, gris=True, derecha=True)
    p.texto(col_n, y - p.tam(6) * 0.8, "Norte", 6, negrita=True, gris=True, derecha=True)
    y -= fila
    for punto in visibles:
        nombre, tam = p.ajustado(punto.nombre, 6.5, ancho * 0.36)
        p.texto(x, y - p.tam(tam) * 0.8, nombre, tam)
        p.texto(col_e, y - p.tam(6.5) * 0.8, f"{punto.este_m:.3f}", 6.5, derecha=True)
        p.texto(col_n, y - p.tam(6.5) * 0.8, f"{punto.norte_m:.3f}", 6.5, derecha=True)
        y -= fila
    if len(visibles) < len(c.puntos):
        p.texto(
            x,
            y - p.tam(6.5) * 0.8,
            f"y {len(c.puntos) - len(visibles)} más (no caben en el papel)",
            6.5,
            gris=True,
        )


def _cajetin(p: _Pluma, c: Contenido, x: float, y_base: float, ancho: float) -> float:
    """El cajetín pegado al pie del panel. Devuelve la `y` de su borde superior."""
    f = c.disp.factor
    filas = [
        ("Plano", c.titulo),
        ("Cliente", c.cajetin.cliente),
        ("Proyecto", c.cajetin.proyecto),
        ("Fecha", c.cajetin.fecha),
        ("Revisión", c.cajetin.revision),
        ("Archivo", c.nombre_archivo),
        ("Escala / papel", f"1:{c.vista.escala} / {c.disp.papel.upper()}"),
    ]
    alto_fila = 5.6 * f
    alto = alto_fila * len(filas)
    p.c.setStrokeColor(black)
    p.c.setLineWidth(0.3 * f)
    p.c.setFillColor(white)
    p.c.rect(x, y_base, ancho, alto, stroke=1, fill=0)
    for n, (rotulo, valor) in enumerate(filas):
        y_fila = y_base + alto - (n + 1) * alto_fila
        if n:
            p.c.setLineWidth(0.15 * f)
            p.c.line(x, y_fila + alto_fila, x + ancho, y_fila + alto_fila)
        p.texto(x + 1.2 * f, y_fila + alto_fila - 2.0 * f, rotulo, 5.2, gris=True)
        cadena, tam = p.ajustado(valor or "—", 7.4, ancho - 2.4 * f, negrita=bool(valor))
        p.texto(x + 1.2 * f, y_fila + 1.1 * f, cadena, tam, negrita=bool(valor))
    return y_base + alto


def componer(contenido: Contenido, destino: Path) -> None:
    """Escribe el PDF en `destino` (el que llama se ocupa del `.parcial` y de verificarlo)."""
    c = contenido
    d = c.disp
    lienzo = canvas.Canvas(str(destino), pagesize=(d.ancho * mm, d.alto * mm), pageCompression=1)
    lienzo.setTitle(c.titulo)
    lienzo.setAuthor("AeroConvert")
    lienzo.setCreator("AeroConvert")
    lienzo.setSubject(f"{c.titulo} — {c.nombre_archivo}")
    lienzo.scale(mm, mm)
    p = _Pluma(lienzo, d.factor)
    f = d.factor
    x0, y0, ancho, alto = d.marco
    px0, py0, pancho, palto = d.panel

    # Borde exterior del papel.
    lienzo.setStrokeColor(black)
    lienzo.setLineWidth(0.5 * f)
    lienzo.rect(d.margen, d.margen, d.ancho - 2 * d.margen, d.alto - 2 * d.margen)

    # Fondo del marco (lo que no cubre la imagen) y la imagen cortada.
    lienzo.setFillColor(GRIS_FONDO)
    lienzo.rect(x0, y0, ancho, alto, stroke=0, fill=1)
    if c.imagen is not None:
        lienzo.drawImage(str(c.imagen), x0, y0, ancho, alto, mask="auto")

    fuera = 0
    lienzo.saveState()
    clip = lienzo.beginPath()
    clip.rect(x0, y0, ancho, alto)
    lienzo.clipPath(clip, stroke=0, fill=0)
    if c.plantilla.lleva("grilla"):
        _grilla(p, c)
    if c.plantilla.lleva("contorno"):
        _contorno(p, c)
    if c.plantilla.lleva("puntos"):
        fuera = _puntos(p, c)
    lienzo.restoreState()
    if c.plantilla.lleva("grilla"):
        # Los rótulos y marcas quedan fuera del recorte: se dibujan sobre el borde del marco.
        _grilla_exterior(p, c)

    if c.plantilla.lleva("marco"):
        lienzo.setStrokeColor(black)
        lienzo.setLineWidth(0.4 * f)
        lienzo.rect(x0, y0, ancho, alto, stroke=1, fill=0)

    # Panel derecho.
    lienzo.setStrokeColor(black)
    lienzo.setLineWidth(0.3 * f)
    lienzo.line(px0, py0, px0, py0 + palto)
    margen_panel = 3.0 * f
    x = px0 + margen_panel
    util = pancho - 2 * margen_panel
    y = py0 + palto - 3.0 * f

    for renglon in p.partir(c.titulo, 12, util, negrita=True):
        p.texto(x, y - p.tam(12) * 0.8, renglon, 12, negrita=True)
        y -= 5.2 * f
    for renglon in p.partir(c.nombre_archivo, 7.5, util):
        p.texto(x, y - p.tam(7.5) * 0.8, renglon, 7.5, gris=True)
        y -= 3.4 * f
    y -= 4.0 * f
    if c.plantilla.lleva("norte"):
        y = _norte(p, c, px0 + pancho / 2, y - 5.0 * f)
        y -= 2.0 * f
    if c.plantilla.lleva("escala"):
        y = _barra(p, c, x, y)
    if c.plantilla.lleva("leyenda"):
        y = _leyenda(p, c, x, y, util, fuera)
    if c.plantilla.lleva("crs"):
        y = _crs(p, c, x, y, util)
    if c.centro_4326 is not None:
        lon, lat = c.centro_4326
        p.texto(x, y - p.tam(7) * 0.8, "Centro del plano (WGS 84)", 7, negrita=True)
        y -= 3.3 * f
        p.texto(x, y - p.tam(7) * 0.8, f"Lat {lat:.5f}°  Lon {lon:.5f}°", 7)
        y -= 4.6 * f

    techo_cajetin = 0.0
    if c.plantilla.lleva("cajetin"):
        techo_cajetin = _cajetin(p, c, x, py0 + 2.0 * f, util)
    if c.plantilla.lleva("puntos") and c.puntos:
        _tabla_de_puntos(p, c, x, y, util, techo_cajetin + 2.0 * f)

    lienzo.showPage()
    lienzo.save()


def _grilla_exterior(p: _Pluma, c: Contenido) -> None:
    """Las marcas y los rótulos de la grilla (fuera del recorte del marco)."""
    x0, y0, ancho, alto = c.disp.marco
    v = c.vista
    f = c.disp.factor
    paso = geometria.intervalo_de_grilla(max(v.ancho, v.alto), c.plantilla.divisiones_de_grilla)
    geografico = c.medida.es_geografico
    p.c.setStrokeColor(black)
    p.c.setLineWidth(0.2 * f)
    for valor in geometria.marcas(v.xmin, v.xmax, paso):
        px, _ = _a_pagina(c, valor, v.ymin)
        p.c.line(px, y0 - 1.6 * f, px, y0)
        p.c.line(px, y0 + alto, px, y0 + alto + 1.6 * f)
        p.texto(
            px, y0 - 4.6 * f, geometria.rotulo(valor, paso, geografico=geografico), 7, centro=True
        )
    for valor in geometria.marcas(v.ymin, v.ymax, paso):
        _, py = _a_pagina(c, v.xmin, valor)
        p.c.line(x0 - 1.6 * f, py, x0, py)
        p.c.line(x0 + ancho, py, x0 + ancho + 1.6 * f, py)
        p.texto(
            x0 - 2.2 * f,
            py - p.tam(7) * 0.33,
            geometria.rotulo(valor, paso, geografico=geografico),
            7,
            derecha=True,
        )
