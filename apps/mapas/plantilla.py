"""Las plantillas de plano (F21.5): un JSON por plano, no un formato de otro programa.

## Por qué JSON propio

La decisión de producto (D11) es **no** adoptar el formato de composición de QGIS (`.qgz`,
`.rgislayout`): sería atarse a un programa que no se puede ejecutar aquí ni leer sin él. Una
plantilla es un archivo de texto, versionado en el repositorio, que dice qué lleva el plano y a qué
tamaños de papel se puede sacar. Lo que **no** dice es lo que cambia en cada plano (el archivo, el
papel elegido, el cajetín, los puntos): eso lo aporta la persona.

## Qué decide la plantilla y qué el código

- La plantilla elige **qué elementos** se dibujan (`marco`, `grilla`, `norte`, `escala`, `leyenda`,
  `crs`, `cajetin`, y según el plano `puntos` o `contorno`), el margen, el ancho del panel y cuánto
  se amplía la vista alrededor de la imagen (la ubicación enseña mucho más que la imagen).
- El código decide **dónde** cae cada uno y que ninguno se salga del papel.

## Los papeles, duplicados a propósito (decisión del 2026-10-13)

`apps/documents/dxf_lamina.py` ya tiene la tabla de papeles A4 a A0. **No se importa**: las apps
geoespaciales no dependen de `apps.documents` (`apps/core/test_frontera_documentos.py`, F21.2). Se
duplica lo mínimo —cinco pares de números que son una norma ISO, no una decisión nuestra— y una
prueba compara las dos tablas para que no se separen sin que alguien lo decida.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

#: Ancho y alto en milímetros, **en horizontal** (ISO 216). Los planos salen siempre apaisados.
PAPELES_MM: dict[str, tuple[float, float]] = {
    "a4": (297.0, 210.0),
    "a3": (420.0, 297.0),
    "a2": (594.0, 420.0),
    "a1": (841.0, 594.0),
    "a0": (1189.0, 841.0),
}

ETIQUETAS_PAPEL: dict[str, str] = {k: k.upper() for k in PAPELES_MM}

#: Lo que una plantilla puede pedir que se dibuje.
ELEMENTOS_CONOCIDOS = frozenset(
    {
        "marco",
        "grilla",
        "norte",
        "escala",
        "leyenda",
        "crs",
        "cajetin",
        "puntos",
        "contorno",
    }
)

#: Los tres planos del MVP.
TIPOS = ("ortofoto", "puntos", "ubicacion")

CARPETA = Path(__file__).resolve().parent / "plantillas"


class PlantillaInvalida(ValueError):
    """Una plantilla que no dice lo que hace falta. Es un error nuestro, no de la persona."""


@dataclass(frozen=True)
class Plantilla:
    id: str
    version: int
    titulo: str
    tipo: str
    descripcion: str
    papeles: tuple[str, ...]
    margen_mm: float
    panel_mm: float
    #: Cuántas veces se agranda la vista alrededor de la imagen (1 = justo la imagen).
    ampliacion: float
    divisiones_de_grilla: int
    elementos: tuple[str, ...]

    def lleva(self, elemento: str) -> bool:
        return elemento in self.elementos


def _de_dict(datos: dict, origen: str) -> Plantilla:
    try:
        plantilla = Plantilla(
            id=str(datos["id"]),
            version=int(datos["version"]),
            titulo=str(datos["titulo"]),
            tipo=str(datos["tipo"]),
            descripcion=str(datos.get("descripcion", "")),
            papeles=tuple(datos["papeles"]),
            margen_mm=float(datos["margen_mm"]),
            panel_mm=float(datos["panel_mm"]),
            ampliacion=float(datos.get("ampliacion", 1.0)),
            divisiones_de_grilla=int((datos.get("grilla") or {}).get("divisiones", 5)),
            elementos=tuple(datos["elementos"]),
        )
    except (KeyError, TypeError, ValueError) as fallo:
        raise PlantillaInvalida(f"{origen}: falta o no se entiende {fallo}") from fallo
    if plantilla.tipo not in TIPOS:
        raise PlantillaInvalida(f"{origen}: el tipo «{plantilla.tipo}» no existe.")
    desconocidos = [p for p in plantilla.papeles if p not in PAPELES_MM]
    if desconocidos or not plantilla.papeles:
        raise PlantillaInvalida(f"{origen}: papeles no válidos {desconocidos}.")
    sobran = [e for e in plantilla.elementos if e not in ELEMENTOS_CONOCIDOS]
    if sobran:
        raise PlantillaInvalida(f"{origen}: elementos desconocidos {sobran}.")
    if not (0 < plantilla.margen_mm <= 30 and 30 <= plantilla.panel_mm <= 120):
        raise PlantillaInvalida(f"{origen}: margen o ancho de panel fuera de rango.")
    if not (1.0 <= plantilla.ampliacion <= 50.0):
        raise PlantillaInvalida(f"{origen}: la ampliación debe estar entre 1 y 50.")
    if not (2 <= plantilla.divisiones_de_grilla <= 12):
        raise PlantillaInvalida(f"{origen}: las divisiones de la grilla van de 2 a 12.")
    return plantilla


@lru_cache(maxsize=1)
def todas() -> dict[str, Plantilla]:
    """Todas las plantillas de la carpeta, por `id`. Un archivo roto detiene el arranque de la
    prueba, no se ignora: un plano que falta en silencio es justo lo que la regla 4 prohíbe."""
    encontradas: dict[str, Plantilla] = {}
    for archivo in sorted(CARPETA.glob("*.json")):
        datos = json.loads(archivo.read_text(encoding="utf-8"))
        plantilla = _de_dict(datos, archivo.name)
        if plantilla.id != archivo.stem:
            raise PlantillaInvalida(f"{archivo.name}: el `id` debe ser el nombre del archivo.")
        encontradas[plantilla.id] = plantilla
    return encontradas


def obtener(identificador: str) -> Plantilla | None:
    return todas().get(identificador)
