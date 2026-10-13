"""Caracterización de la ruta de salida de un trabajo y de la frontera jobs -> dashboard."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

RAIZ_JOBS = Path(__file__).resolve().parent


def _ruta():
    # Importación diferida: el módulo nuevo no existe antes del movimiento.
    try:
        from apps.jobs.rutas import ruta_de_salida
    except ImportError:  # pragma: no cover - solo antes de mover
        from apps.dashboard.views import _ruta_de_salida as ruta_de_salida
    return ruta_de_salida


def test_en_taller_la_salida_va_junto_al_original(settings, monkeypatch):
    from apps.core import modo as modo_mod

    monkeypatch.setattr(modo_mod, "es_taller", lambda: True)
    origen = Path("carpeta") / "ortofoto.tif"
    salida = _ruta()(origen, "cog", "")
    assert salida.parent == origen.parent
    assert salida.name.startswith("ortofoto_cog")


def test_el_perfil_manda_sobre_el_formato_en_el_sufijo(monkeypatch):
    from apps.core import modo as modo_mod

    monkeypatch.setattr(modo_mod, "es_taller", lambda: True)
    salida = _ruta()(Path("a") / "x.tif", "cog", "entrega")
    assert salida.name.startswith("x_entrega")


def test_formato_desconocido_usa_out(monkeypatch):
    from apps.core import modo as modo_mod

    monkeypatch.setattr(modo_mod, "es_taller", lambda: True)
    assert _ruta()(Path("a") / "x.tif", "no-existe", "").name == "x_no-existe.out"


def test_fuera_de_taller_va_a_la_carpeta_de_trabajo(monkeypatch, tmp_path):
    from apps.core import modo as modo_mod
    from apps.jobs import retencion

    monkeypatch.setattr(modo_mod, "es_taller", lambda: False)
    monkeypatch.setattr(retencion, "carpeta_de_trabajo", lambda: tmp_path)
    salida = _ruta()(Path("lejos") / "x.tif", "cog", "")
    assert salida.parent == tmp_path


def test_apps_jobs_no_importa_la_vista_del_dashboard():
    """La API depende de una política de jobs, no de una vista."""
    ofensores = []
    for archivo in RAIZ_JOBS.rglob("*.py"):
        if archivo.name.startswith("test_") or "migrations" in archivo.parts:
            continue
        arbol = ast.parse(archivo.read_text(encoding="utf-8"))
        for nodo in ast.walk(arbol):
            if isinstance(nodo, ast.ImportFrom) and (nodo.module or "").startswith(
                "apps.dashboard"
            ):
                ofensores.append(f"{archivo.name}: {nodo.module}")
            elif isinstance(nodo, ast.Import):
                ofensores += [
                    f"{archivo.name}: {a.name}"
                    for a in nodo.names
                    if a.name.startswith("apps.dashboard")
                ]
    assert not ofensores, ofensores


@pytest.mark.parametrize("nombre", ["ruta_de_salida"])
def test_el_nombre_es_publico(nombre):
    from apps.jobs import rutas

    assert hasattr(rutas, nombre)
