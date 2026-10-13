"""Política de dónde se escribe el resultado de un trabajo.

Vive en `apps.jobs` para que la API y la pantalla la compartan sin que una dependa de la otra.
"""

from __future__ import annotations

from pathlib import Path

from apps.core import modo as modo_mod
from apps.formats import catalogo


def ruta_de_salida(origen: Path, formato: str, perfil_id: str) -> Path:
    """Dónde se escribe el resultado.

    En taller, junto al original y con un sufijo que dice para qué es. Se prefiere eso a una
    carpeta aparte porque quien convierte una ortofoto la quiere al lado de su entregable,
    no perdida en un directorio de la aplicación.
    """
    definicion = catalogo.FORMATOS.get(formato)
    extension = definicion.extension_para_escribir if definicion else ".out"
    sufijo = perfil_id or formato
    if modo_mod.es_taller():
        return origen.with_name(f"{origen.stem}_{sufijo}{extension}")

    from apps.jobs import retencion

    return retencion.carpeta_de_trabajo() / f"{origen.stem}_{sufijo}{extension}"
