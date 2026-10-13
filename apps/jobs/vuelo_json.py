"""El único lector del `vuelo.json` que deja «Procesamiento de trayectoria» en su zip.

Lo comparten el visor del mapa (`apps/visor`, que no importa `apps/vuelos`) y la pantalla de vuelos
(`apps/vuelos`). Vive en `apps/jobs` porque los dos ya dependen de los trabajos y ninguno de la
otra: así ni el visor se pega a los vuelos ni los vuelos al visor. Solo **lee**; quien lo escribe
es la tarea del vuelo.
"""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

#: Tope de tamaño del `vuelo.json` que se lee: el de un vuelo de miles de fotos pesa unos MB.
LIMITE_DEL_JSON_BYTES = 64 * 1024 * 1024


class VueloIlegible(Exception):
    """Es suyo y terminó, pero su zip no trae un `vuelo.json` que se pueda leer."""


def leer_datos(ruta_del_zip: str | Path) -> dict:
    """El `vuelo.json` de ese zip, ya validado: un objeto con `fotos` como lista.

    Todo lo que no sea eso —zip roto, sin el archivo, JSON inválido, demasiado grande, sin
    `fotos`— es `VueloIlegible`: el que llama decide si responde 404 o apaga la capa con motivo.
    """
    try:
        with zipfile.ZipFile(ruta_del_zip) as paquete:
            info = paquete.getinfo("vuelo.json")
            if info.file_size > LIMITE_DEL_JSON_BYTES:
                raise VueloIlegible("vuelo.json demasiado grande")
            datos = json.loads(paquete.read(info))
    except (OSError, KeyError, ValueError, zipfile.BadZipFile) as fallo:
        raise VueloIlegible(str(fallo)) from fallo
    if not isinstance(datos, dict) or not isinstance(datos.get("fotos"), list):
        raise VueloIlegible("vuelo.json sin fotos")
    return datos
