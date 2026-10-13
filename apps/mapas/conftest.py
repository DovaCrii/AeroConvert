"""Lo que comparten las pruebas del mapa automático: una obra, una sesión y un GDAL de mentira."""

from __future__ import annotations

import io

import pytest
from django.contrib.auth import get_user_model
from PIL import Image

from apps.engines.base import Disponibilidad
from apps.mapas import corte
from apps.visor import motor
from apps.visor.testing import GdalDeMentira

#: El tamaño del PNG que "corta" el GDAL de mentira (el real depende de la vista).
PNG_DE_MENTIRA = (320, 200)


@pytest.fixture
def raiz_de_obra(tmp_path, settings):
    settings.RAICES_PERMITIDAS = str(tmp_path / "obra")
    settings.MODO = settings.MODO_TALLER
    settings.VISOR_CACHE = str(tmp_path / "cache-visor")
    settings.VISOR_CACHE_MAX_MB = 64
    settings.VISOR_MAPA_BASE = ""
    carpeta = tmp_path / "obra"
    carpeta.mkdir()
    return carpeta


@pytest.fixture
def tif_de_obra(raiz_de_obra):
    ruta = raiz_de_obra / "ortofoto.tif"
    ruta.write_bytes(b"II*\x00" + b"ortofoto sintetica" * 200)
    return ruta


@pytest.fixture
def persona(db):
    return get_user_model().objects.create_user("ana")


@pytest.fixture
def con_sesion(client, persona):
    client.force_login(persona)
    return client


@pytest.fixture
def gdal_de_mentira(monkeypatch):
    """GDAL de mentira y presente: lo que se mide es el pegamento, no GDAL."""
    mentira = GdalDeMentira()
    salida = io.BytesIO()
    Image.new("RGBA", PNG_DE_MENTIRA, (20, 120, 200, 255)).save(salida, "PNG")
    mentira.contenido = salida.getvalue()
    monkeypatch.setattr(motor, "correr", mentira)
    monkeypatch.setattr(motor, "disponibilidad", lambda: Disponibilidad.si("GDAL de mentira"))
    monkeypatch.setattr(corte, "tamano_en_pixeles", lambda vista: PNG_DE_MENTIRA)
    return mentira
