"""Un solo lector del `vuelo.json`, con el mismo trato para el visor y para la pantalla de vuelos.

El zip corrupto se fabrica con bytes reales (una cabecera `PK` con basura detrás), no con un doble:
lo que se prueba es lo que `zipfile` hace de verdad con él.
"""

from __future__ import annotations

import ast
import json
import zipfile
from pathlib import Path

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse

from apps.jobs.models import HECHO, ConversionJob
from apps.visor.testing import crear_vuelo_sintetico

pytestmark = pytest.mark.django_db

#: Quienes **escriben** el vuelo.json en su zip; leerlo, solo el lector común.
ESCRITORES = {"vuelo_proceso.py", "vuelo_rtk.py"}

RAIZ_APPS = Path(__file__).resolve().parent.parent


def _zip(ruta: Path, contenido: dict[str, bytes]) -> None:
    with zipfile.ZipFile(ruta, "w") as paquete:
        for nombre, datos in contenido.items():
            paquete.writestr(nombre, datos)


def _corrupto(ruta: Path) -> None:
    ruta.write_bytes(b"PK\x03\x04" + b"esto no es un zip" * 20)


def _sin_vuelo_json(ruta: Path) -> None:
    _zip(ruta, {"fotos.csv": b"foto,disparo\n"})


def _json_invalido(ruta: Path) -> None:
    _zip(ruta, {"vuelo.json": b"{esto no es json"})


def _fotos_no_es_lista(ruta: Path) -> None:
    _zip(ruta, {"vuelo.json": json.dumps({"fotos": {"1": "x"}}).encode()})


def _sin_fotos(ruta: Path) -> None:
    _zip(ruta, {"vuelo.json": json.dumps({"trayectoria": []}).encode()})


def _no_es_objeto(ruta: Path) -> None:
    _zip(ruta, {"vuelo.json": b"[1, 2, 3]"})


def _demasiado_grande(ruta: Path) -> None:
    relleno = "x" * 5000
    _zip(ruta, {"vuelo.json": json.dumps({"fotos": [], "relleno": relleno}).encode()})


ROTOS = {
    "zip-corrupto": _corrupto,
    "sin-vuelo-json": _sin_vuelo_json,
    "json-invalido": _json_invalido,
    "fotos-no-es-lista": _fotos_no_es_lista,
    "sin-fotos": _sin_fotos,
    "no-es-objeto": _no_es_objeto,
    "demasiado-grande": _demasiado_grande,
}


@pytest.fixture
def dueno():
    return get_user_model().objects.create_user("ana")


@pytest.fixture
def sesion(client, dueno):
    client.force_login(dueno)
    return client


@pytest.fixture
def vuelo_roto(request, dueno, tmp_path, monkeypatch):
    """Un vuelo propio y terminado cuyo zip está roto como diga el parámetro."""
    job = crear_vuelo_sintetico(dueno, tmp_path)
    ROTOS[request.param](Path(job.output_path))
    # El tope real es de 64 MiB; se baja para no fabricar un archivo enorme en la prueba.
    from apps.jobs import vuelo_json

    monkeypatch.setattr(vuelo_json, "LIMITE_DEL_JSON_BYTES", 1000)
    return job


def test_el_vuelo_sano_se_lee(dueno, tmp_path):
    from apps.jobs import vuelo_json

    job = crear_vuelo_sintetico(dueno, tmp_path)
    datos = vuelo_json.leer_datos(job.output_path)
    assert isinstance(datos["fotos"], list) and datos["fotos"]


@pytest.mark.parametrize("vuelo_roto", list(ROTOS), indirect=True)
class TestUnVueloRotoEsIlegibleParaTodos:
    def test_el_lector_comun_lo_declara_ilegible(self, vuelo_roto):
        from apps.jobs import vuelo_json

        with pytest.raises(vuelo_json.VueloIlegible):
            vuelo_json.leer_datos(vuelo_roto.output_path)

    def test_el_visor_conserva_su_motivo(self, sesion, vuelo_roto):
        respuesta = sesion.get(reverse("visor:vuelo", args=[vuelo_roto.pk]))
        assert respuesta.status_code == 404
        assert respuesta.json()["codigo"] == "vuelo-ilegible"

    @pytest.mark.parametrize("nombre", ["vuelo_ver", "vuelo_datos"])
    def test_la_pantalla_de_vuelos_responde_404(self, sesion, vuelo_roto, nombre):
        assert sesion.get(reverse(f"documents:{nombre}", args=[vuelo_roto.pk])).status_code == 404

    @pytest.mark.parametrize("nombre", ["vuelo_ficha", "vuelo_miniatura"])
    def test_la_ficha_y_la_miniatura_responden_404_no_500(self, sesion, vuelo_roto, nombre):
        respuesta = sesion.get(reverse(f"documents:{nombre}", args=[vuelo_roto.pk, 1]))
        assert respuesta.status_code == 404


def test_el_visor_sano_sigue_respondiendo(sesion, dueno, tmp_path):
    job = crear_vuelo_sintetico(dueno, tmp_path)
    assert ConversionJob.objects.get(pk=job.pk).status == HECHO
    assert sesion.get(reverse("visor:vuelo", args=[job.pk])).status_code == 200
    assert sesion.get(reverse("documents:vuelo_datos", args=[job.pk])).status_code == 200


def test_no_quedan_dos_lectores_del_vuelo_json():
    """Ningún módulo de producción abre el zip del vuelo por su cuenta."""
    ofensores = []
    for carpeta in ("visor", "vuelos"):
        for archivo in (RAIZ_APPS / carpeta).rglob("*.py"):
            if archivo.name.startswith("test_") or archivo.name == "testing.py":
                continue
            arbol = ast.parse(archivo.read_text(encoding="utf-8"))
            for nodo in ast.walk(arbol):
                if (
                    isinstance(nodo, ast.Constant)
                    and nodo.value == "vuelo.json"
                    and archivo.name not in ESCRITORES
                ):
                    ofensores.append(f"{carpeta}/{archivo.name}:{nodo.lineno}")
    assert not ofensores, ofensores


def test_el_visor_no_importa_apps_vuelos():
    """Dirección de la dependencia: el visor conoce el formato por el archivo, no por `vuelos`."""
    for archivo in (RAIZ_APPS / "visor").rglob("*.py"):
        if archivo.name.startswith("test_"):
            continue
        for nodo in ast.walk(ast.parse(archivo.read_text(encoding="utf-8"))):
            modulo = ""
            if isinstance(nodo, ast.ImportFrom):
                modulo = nodo.module or ""
            elif isinstance(nodo, ast.Import):
                modulo = nodo.names[0].name
            assert not modulo.startswith("apps.vuelos"), f"{archivo.name}: {modulo}"
