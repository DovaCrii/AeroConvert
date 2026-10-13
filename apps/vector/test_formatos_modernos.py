"""GeoParquet, FlatGeobuf y PMTiles (F21.4).

Casi todo corre **sin GDAL**: lo que se comprueba es el comando, la sonda con los dos casos
(apagado y encendido, forzados) y que el original no se toque en los caminos de fallo. Al final, las
pruebas `@pytest.mark.oraculo` convierten de verdad y le preguntan a `ogrinfo` -- otro programa
que el
que escribió el archivo -- por el recuento, el tipo de geometría, el CRS y los atributos de un
conjunto sintético cuyo resultado se conoce de antemano.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache

from apps.engines import registry, sondas
from apps.engines.base import ParDeFormatos, ruta_parcial
from apps.formats import catalogo, deteccion
from apps.formats import crs as crs_mod
from apps.jobs import runner
from apps.jobs.models import ERROR, ConversionJob
from apps.vector import motores

NUEVOS = {
    "geoparquet": (motores.MotorOgrGeoparquet, "Parquet", ".parquet"),
    "flatgeobuf": (motores.MotorOgrFlatgeobuf, "FlatGeobuf", ".fgb"),
    "pmtiles": (motores.MotorOgrPmtiles, "PMTiles", ".pmtiles"),
}


@dataclass
class TrabajoDeMentira:
    source_path: str
    output_path: str
    target_format_code: str
    source_crs_authority: str = "EPSG"
    source_crs_code: str = "32719"
    source_crs_origin: str = ""
    target_crs_authority: str = ""
    target_crs_code: str = ""
    options: dict = field(default_factory=dict)


def _trabajo(tmp_path, formato, **extra):
    return TrabajoDeMentira(
        source_path=str(tmp_path / "lotes.geojson"),
        output_path=str(tmp_path / f"lotes{NUEVOS[formato][2]}"),
        target_format_code=formato,
        **extra,
    )


def _estado_ogr(controladores, escribibles=None):
    return sondas.EstadoGdal(
        disponible=True,
        version="GDAL 3.12.4 (de mentira)",
        ejecutable="ogrinfo",
        controladores=frozenset(controladores),
        escribibles=frozenset(controladores if escribibles is None else escribibles),
    )


@pytest.fixture
def ogr_falso(monkeypatch):
    """Un GDAL de mentira cuyos controladores se eligen en cada prueba (el CI no tiene GDAL)."""

    def poner(controladores, escribibles=None):
        cache.clear()
        estado = _estado_ogr(controladores, escribibles)
        monkeypatch.setattr(sondas, "sondar_ogr", lambda: estado)
        monkeypatch.setattr(sondas, "sondar_proj", lambda: sondas.Disponibilidad.si("PROJ 9.8"))

    yield poner
    cache.clear()


def _valores(argv, bandera):
    return [argv[i + 1] for i, x in enumerate(argv) if x == bandera]


# --- La sonda: apagado y encendido ----------------------------------------------------------


class TestLaSonda:
    @pytest.mark.parametrize("formato", sorted(NUEVOS))
    def test_con_el_controlador_que_escribe_se_enciende(self, formato, ogr_falso):
        clase, controlador, _ = NUEVOS[formato]
        ogr_falso({controlador.upper()})
        estado = clase().disponibilidad()
        assert estado.disponible and estado.version.startswith("GDAL 3.12")

    @pytest.mark.parametrize("formato", sorted(NUEVOS))
    def test_sin_el_controlador_se_apaga_con_su_motivo_y_su_alternativa(self, formato, ogr_falso):
        clase = NUEVOS[formato][0]
        ogr_falso({"GPKG", "GEOJSON"})
        estado = clase().disponibilidad()
        assert not estado.disponible
        assert estado.codigo_motivo == f"sin-driver-{formato}"
        assert estado.alternativas == ("gpkg", "geojson")
        assert estado.sugerencia

    @pytest.mark.parametrize("formato", sorted(NUEVOS))
    def test_que_el_controlador_este_no_significa_que_escriba(self, formato, ogr_falso):
        """`ogrinfo --formats` lo marca `ro`: está, pero no crea archivos."""
        clase, controlador, _ = NUEVOS[formato]
        ogr_falso({controlador.upper()}, escribibles=set())
        estado = clase().disponibilidad()
        assert not estado.disponible
        assert estado.codigo_motivo == "sin-escritura-ogr"

    def test_la_celda_de_la_matriz_sale_apagada_y_no_oculta(self, ogr_falso):
        ogr_falso({"GPKG", "FLATGEOBUF"})
        registry.limpiar()
        motores.registrar_todos()
        celdas = registry.matriz_de_capacidades()

        apagada = celdas[("gpkg", "pmtiles")]
        assert not apagada.se_puede
        assert apagada.codigo_motivo == "sin-driver-pmtiles"
        assert apagada.alternativas == ("gpkg", "geojson")
        # Y la de FlatGeobuf, que sí está, no se contagia.
        assert celdas[("gpkg", "flatgeobuf")].se_puede

    def test_sin_gdal_se_apaga_con_el_motivo_general(self, monkeypatch):
        cache.clear()
        monkeypatch.setattr(
            sondas,
            "sondar_ogr",
            lambda: sondas.EstadoGdal(disponible=False, motivo="No se encontro ogrinfo."),
        )
        estado = motores.MotorOgrPmtiles().disponibilidad()
        assert not estado.disponible and estado.codigo_motivo == "motor-no-disponible"

    def test_los_motivos_nuevos_tienen_su_paso_de_instalacion(self):
        from apps.engines import equipo
        from apps.jobs import motivos

        for codigo in (
            "sin-driver-geoparquet",
            "sin-driver-flatgeobuf",
            "sin-driver-pmtiles",
            "sin-escritura-ogr",
        ):
            assert codigo in motivos.MOTIVOS and codigo in equipo.PASOS


# --- El catálogo ----------------------------------------------------------------------------


class TestElCatalogo:
    def test_cada_formato_nuevo_es_vectorial_y_se_nombra_con_su_extension(self):
        for codigo, (_, _, extension) in NUEVOS.items():
            formato = catalogo.FORMATOS[codigo]
            assert formato.familia == catalogo.VECTOR
            assert formato.extension_para_escribir == extension

    @pytest.mark.parametrize(
        ("cabecera", "esperado"),
        [
            (b"PAR1\x15\x04", "geoparquet"),
            (b"fgb\x03fgb\x00" + b"\x00" * 8, "flatgeobuf"),
            (b"fgb\x02fgb\x00" + b"\x00" * 8, "flatgeobuf"),
            (b"PMTiles\x03" + b"\x00" * 8, "pmtiles"),
        ],
    )
    def test_se_reconocen_por_su_firma(self, cabecera, esperado):
        assert deteccion.por_firma(cabecera) == esperado

    def test_solo_pmtiles_reproyecta_siempre(self):
        assert catalogo.FORMATOS["pmtiles"].reproyecta_siempre
        assert not catalogo.FORMATOS["geoparquet"].reproyecta_siempre
        assert not catalogo.FORMATOS["flatgeobuf"].reproyecta_siempre

    def test_los_pares_van_desde_los_origenes_vectoriales_y_hacia_los_clasicos(self):
        for codigo, (clase, _, _) in NUEVOS.items():
            pares = clase().pares()
            assert ParDeFormatos("shp", codigo) in pares
            assert ParDeFormatos(codigo, "gpkg") in pares
            # Entre dos nuevos no: pasan por GeoPackage.
            otros = set(NUEVOS) - {codigo}
            assert not any(p.origen in otros or p.destino in otros for p in pares)
            assert ParDeFormatos(codigo, codigo) not in pares


# --- El comando -----------------------------------------------------------------------------


class TestElComando:
    @pytest.mark.parametrize("formato", ["geoparquet", "flatgeobuf"])
    def test_escribe_con_el_controlador_al_parcial_y_sin_reproyectar(self, formato, tmp_path):
        clase, controlador, extension = NUEVOS[formato]
        plan = clase().plan(_trabajo(tmp_path, formato))
        argv = plan.argv
        assert argv[1:3] == ("-f", controlador)
        parcial = tmp_path / f"lotes.parcial{extension}"
        assert argv[3] == str(parcial) == str(ruta_parcial(plan.ruta_de_salida))
        assert str(tmp_path / f"lotes{extension}") not in argv
        # El CRS va dentro del archivo: no se reproyecta ni se etiqueta por omisión.
        assert "-t_srs" not in argv and "-a_srs" not in argv
        assert not plan.posteriores

    def test_reproyecta_solo_si_lo_piden(self, tmp_path):
        plan = motores.MotorOgrFlatgeobuf().plan(
            _trabajo(tmp_path, "flatgeobuf", target_crs_code="4326")
        )
        assert _valores(plan.argv, "-t_srs") == ["EPSG:4326"]

    def test_pmtiles_pasa_los_zooms_y_no_acepta_un_t_srs_aparte(self, tmp_path):
        trabajo = _trabajo(
            tmp_path,
            "pmtiles",
            target_crs_code="32719",
            options={"zoom_minimo": 2, "zoom_maximo": 16},
        )
        argv = motores.MotorOgrPmtiles().plan(trabajo).argv
        assert argv[1:3] == ("-f", "PMTiles")
        assert _valores(argv, "-dsco") == ["MINZOOM=2", "MAXZOOM=16"]
        assert "-t_srs" not in argv

    def test_pmtiles_zoom_por_omision_y_valores_absurdos(self, tmp_path):
        por_omision = motores.MotorOgrPmtiles().plan(_trabajo(tmp_path, "pmtiles")).argv
        assert _valores(por_omision, "-dsco") == ["MINZOOM=0", "MAXZOOM=14"]

        absurdo = _trabajo(tmp_path, "pmtiles", options={"zoom_minimo": "diez", "zoom_maximo": 99})
        argv = motores.MotorOgrPmtiles().plan(absurdo).argv
        assert _valores(argv, "-dsco") == ["MINZOOM=0", "MAXZOOM=22"]

        invertido = _trabajo(tmp_path, "pmtiles", options={"zoom_minimo": 9, "zoom_maximo": 3})
        argv = motores.MotorOgrPmtiles().plan(invertido).argv
        assert _valores(argv, "-dsco") == ["MINZOOM=9", "MAXZOOM=9"]

    def test_pmtiles_etiqueta_el_origen_solo_si_una_persona_lo_declaro(self, tmp_path):
        propio = _trabajo(tmp_path, "pmtiles", source_crs_origin=crs_mod.INCRUSTADO)
        assert "-a_srs" not in motores.MotorOgrPmtiles().plan(propio).argv

        declarado = _trabajo(tmp_path, "pmtiles", source_crs_origin=crs_mod.DECLARADO)
        argv = motores.MotorOgrPmtiles().plan(declarado).argv
        assert _valores(argv, "-a_srs") == ["EPSG:32719"]

    def test_desde_un_formato_nuevo_hacia_uno_clasico_es_la_conversion_de_siempre(self, tmp_path):
        trabajo = TrabajoDeMentira(
            source_path=str(tmp_path / "lotes.fgb"),
            output_path=str(tmp_path / "lotes.gpkg"),
            target_format_code="gpkg",
        )
        argv = motores.MotorOgrFlatgeobuf().plan(trabajo).argv
        assert argv[1:3] == ("-f", "GPKG")
        assert argv[4] == str(tmp_path / "lotes.fgb")

    def test_las_opciones_de_pmtiles_las_declara_el_motor(self):
        opciones = motores.MotorOgrPmtiles().opciones(ParDeFormatos("gpkg", "pmtiles"))
        assert [o.nombre for o in opciones] == ["zoom_minimo", "zoom_maximo"]
        assert [o.por_defecto for o in opciones] == [0, 14]
        # El resto de pares conserva las opciones de siempre.
        clasicas = motores.MotorOgrPmtiles().opciones(ParDeFormatos("pmtiles", "gpkg"))
        assert "solo_geometria" in {o.nombre for o in clasicas}


# --- El CRS no se adivina (regla 3) -----------------------------------------------------------


class _Insp:
    def __init__(self, crs=crs_mod.SIN_CRS):
        self.crs = crs
        self.familia = "vector"


def _job(usuario, destino, origen="shp", **campos):
    return ConversionJob.objects.create(
        owner=usuario,
        source_path=f"/x/lotes.{origen}",
        source_name=f"lotes.{origen}",
        source_format_code=origen,
        target_format_code=destino,
        **campos,
    )


@pytest.fixture
def usuario(db):
    return get_user_model().objects.create_user("topografo", password="x" * 20)  # nosec B106


@pytest.mark.django_db
class TestElCrsNoSeAdivina:
    def test_pmtiles_sin_crs_se_detiene(self, usuario):
        with pytest.raises(runner.TrabajoFallido) as fallo:
            runner._exigir_crs(_job(usuario, "pmtiles"), _Insp())
        assert fallo.value.codigo == "crs-ausente"

    def test_pmtiles_desde_un_origen_que_lleva_su_crs_dentro_sigue_y_avisa(self, usuario):
        """Un GeoPackage trae su sistema aunque la inspección no lo lea: no se exige declararlo."""
        job = _job(usuario, "pmtiles", origen="gpkg")
        runner._exigir_crs(job, _Insp())  # no lanza
        assert any("tampoco lo tendra" in e.message for e in job.eventos.all())

    @pytest.mark.parametrize("destino", ["geoparquet", "flatgeobuf"])
    def test_los_que_no_reproyectan_solo_avisan(self, usuario, destino):
        job = _job(usuario, destino)
        runner._exigir_crs(job, _Insp())  # no lanza
        assert any("tampoco lo tendra" in e.message for e in job.eventos.all())

    def test_pmtiles_con_el_crs_declarado_a_mano_sigue_y_queda_en_la_bitacora(self, usuario):
        job = _job(
            usuario,
            "pmtiles",
            source_crs_origin=crs_mod.DECLARADO,
            source_crs_authority="EPSG",
            source_crs_code="32719",
        )
        runner._exigir_crs(job, _Insp())
        assert any("EPSG:32719" in e.message for e in job.eventos.all())

    def test_pmtiles_con_crs_conocido_no_dice_nada(self, usuario):
        job = _job(usuario, "pmtiles")
        runner._exigir_crs(job, _Insp(crs_mod.Crs("EPSG", "32719", origen=crs_mod.INCRUSTADO)))
        assert not list(job.eventos.all())


# --- El original no se toca (regla 5), en cada camino de fallo -------------------------------


def _huella(ruta: Path):
    return hashlib.sha256(ruta.read_bytes()).hexdigest(), ruta.stat().st_mtime_ns


@pytest.mark.django_db
class TestElOriginalNoSeToca:
    """Los tres desenlaces malos de un motor que devuelve 0: sin archivo, vacío y basura."""

    @pytest.fixture(autouse=True)
    def _entorno(self, monkeypatch, ogr_falso, registro):
        ogr_falso({"FLATGEOBUF"})
        # Sin `ogrinfo` en esta máquina (como en CI): la verificación lo pregunta y no puede.
        monkeypatch.setattr(motores, "_bin", lambda n: str(Path("no") / "existe" / n))

    @pytest.fixture
    def registro(self):
        guardado = registry.todos()
        registry.limpiar()
        yield
        registry.limpiar()
        for motor in guardado:
            registry.registrar(motor)

    def _correr(self, usuario, tmp_path, monkeypatch, codigo_python):
        origen = tmp_path / "lotes.geojson"
        origen.write_text('{"type": "FeatureCollection", "features": []}', newline="\n")
        antes = _huella(origen)

        class MotorQueMiente(motores.MotorOgrFlatgeobuf):
            def plan(self, trabajo):
                plan = super().plan(trabajo)
                parcial = str(ruta_parcial(plan.ruta_de_salida))
                return type(plan)(
                    argv=(sys.executable, "-c", codigo_python, parcial),
                    ruta_de_salida=plan.ruta_de_salida,
                    timeout_s=60,
                    emite_progreso=False,
                )

        registry.registrar(MotorQueMiente())
        job = ConversionJob.objects.create(
            owner=usuario,
            source_path=str(origen),
            source_name=origen.name,
            source_format_code="geojson",
            target_format_code="flatgeobuf",
            output_path=str(tmp_path / "lotes.fgb"),
        )
        runner.ejecutar(job)
        job.refresh_from_db()
        assert _huella(origen) == antes
        assert not (tmp_path / "lotes.fgb").exists(), "no se entrega lo que no verificó"
        assert not ruta_parcial(tmp_path / "lotes.fgb").exists()
        return job

    def test_sale_con_codigo_cero_y_sin_archivo(self, usuario, tmp_path, monkeypatch):
        job = self._correr(usuario, tmp_path, monkeypatch, "pass")
        assert job.status == ERROR and job.reason_code == "sin-salida"

    def test_sale_con_codigo_cero_y_el_archivo_vacio(self, usuario, tmp_path, monkeypatch):
        job = self._correr(
            usuario, tmp_path, monkeypatch, "import sys; open(sys.argv[1], 'wb').close()"
        )
        assert job.status == ERROR and job.reason_code == "salida-invalida"

    def test_sale_con_codigo_cero_y_basura_que_ogr_no_lee(self, usuario, tmp_path, monkeypatch):
        job = self._correr(
            usuario, tmp_path, monkeypatch, "import sys; open(sys.argv[1], 'wb').write(b'basura')"
        )
        assert job.status == ERROR and job.reason_code == "salida-invalida"


# --- Contra GDAL de verdad ---------------------------------------------------------------------

BIN_QGIS = Path(r"C:\Program Files\QGIS 4.0.2\bin")
sin_gdal = pytest.mark.skipif(
    shutil.which("ogrinfo") is None and not BIN_QGIS.exists(),
    reason="GDAL no esta en esta maquina",
)

#: Tres lotes de 100 × 100 m en UTM 19 sur (EPSG:32719): el resultado se conoce de antemano.
LOTES = [
    ("L1", 1, 495000.0, 7318000.0),
    ("L2", 2, 495200.0, 7318000.0),
    ("L3", 3, 495400.0, 7318000.0),
]


def _geojson_sintetico(ruta: Path) -> None:
    def lote(x, y):
        return [[[x, y], [x + 100, y], [x + 100, y + 100], [x, y + 100], [x, y]]]

    coleccion = {
        "type": "FeatureCollection",
        "crs": {"type": "name", "properties": {"name": "urn:ogc:def:crs:EPSG::32719"}},
        "features": [
            {
                "type": "Feature",
                "properties": {"nombre": nombre, "numero": numero},
                "geometry": {"type": "Polygon", "coordinates": lote(x, y)},
            }
            for nombre, numero, x, y in LOTES
        ],
    }
    ruta.write_text(json.dumps(coleccion), encoding="utf-8", newline="\n")


def _ogrinfo(ruta: Path, *banderas: str) -> dict:
    """`ogrinfo -json`: otro programa que el que escribió el archivo."""
    carpeta = str(BIN_QGIS) if BIN_QGIS.exists() else ""
    ejecutable = str(Path(carpeta) / "ogrinfo.exe") if carpeta else "ogrinfo"
    salida = subprocess.run(  # noqa: S603 - argumentos fijos; el programa es de GDAL
        [ejecutable, "-json", *banderas, "-al", str(ruta)],
        check=True, capture_output=True, text=True, timeout=120,
        env=os.environ | motores.entorno_de_gdal(),
    )  # fmt: skip
    return json.loads(salida.stdout)


def _vertices(coordenadas):
    """Todos los pares (x, y) de una geometría, sea Polygon o MultiPolygon."""
    if coordenadas and isinstance(coordenadas[0], (int, float)):
        yield tuple(coordenadas[:2])
        return
    for hijo in coordenadas:
        yield from _vertices(hijo)


@pytest.mark.oraculo
@sin_gdal
@pytest.mark.django_db
class TestContraGdalDeVerdad:
    @pytest.fixture(autouse=True)
    def _gdal_de_qgis(self, settings):
        if BIN_QGIS.exists():
            settings.GDAL_BIN = str(BIN_QGIS)
        cache.clear()
        guardado = registry.todos()
        registry.limpiar()
        motores.registrar_todos()
        yield
        registry.limpiar()
        for motor in guardado:
            registry.registrar(motor)
        cache.clear()

    def _convertir(self, usuario, tmp_path, destino, origen=None, **campos):
        origen = origen or tmp_path / "lotes.geojson"
        if not origen.exists():
            _geojson_sintetico(origen)
        antes = _huella(origen)
        job = ConversionJob.objects.create(
            owner=usuario,
            source_path=str(origen),
            source_name=origen.name,
            source_format_code=campos.pop("origen_codigo", "geojson"),
            source_crs_authority="EPSG",
            source_crs_code="32719",
            target_format_code=destino,
            output_path=str(tmp_path / f"lotes{NUEVOS[destino][2]}"),
            **campos,
        )
        resultado = runner.ejecutar(job)
        job.refresh_from_db()
        assert resultado.estado == "done", job.reason_detail
        assert _huella(origen) == antes
        salida = Path(job.output_path)
        assert salida.is_file() and not ruta_parcial(salida).exists()
        return job, salida

    @pytest.mark.parametrize("destino", ["geoparquet", "flatgeobuf"])
    def test_recuento_geometria_crs_y_atributos(self, usuario, tmp_path, destino):
        _, salida = self._convertir(usuario, tmp_path, destino)

        resumen = _ogrinfo(salida, "-so")["layers"][0]
        assert resumen["featureCount"] == 3
        assert resumen["geometryFields"][0]["type"] == "Polygon"
        wkt = resumen["geometryFields"][0]["coordinateSystem"]["wkt"]
        assert 'ID["EPSG",32719]' in wkt.replace(" ", "").replace("\n", "")

        entidades = _ogrinfo(salida, "-features")["layers"][0]["features"]
        assert sorted(
            (f["properties"]["nombre"], f["properties"]["numero"]) for f in entidades
        ) == [
            ("L1", 1),
            ("L2", 2),
            ("L3", 3),
        ]
        # Las coordenadas llegan intactas: el primer lote empieza donde se dijo (esquina SO).
        primero = next(f for f in entidades if f["properties"]["nombre"] == "L1")
        assert primero["geometry"]["coordinates"][0][0] == [495000.0, 7318000.0]

    def test_pmtiles_conserva_atributos_y_pasa_a_web_mercator(self, usuario, tmp_path):
        _, salida = self._convertir(usuario, tmp_path, "pmtiles")
        capa = _ogrinfo(salida, "-features")["layers"][0]
        wkt = capa["geometryFields"][0]["coordinateSystem"]["wkt"]
        assert "Pseudo-Mercator" in wkt
        # Las entidades se parten por tesela: al menos las tres, nunca menos.
        assert len(capa["features"]) >= 3
        assert {f["properties"]["nombre"] for f in capa["features"]} == {"L1", "L2", "L3"}

    def test_pmtiles_sale_dentro_de_la_caja_que_dice_la_proyeccion(self, usuario, tmp_path):
        """La caja de salida, vuelta a UTM 19 sur por pyproj, cubre los tres lotes de entrada."""
        from pyproj import Transformer

        _, salida = self._convertir(usuario, tmp_path, "pmtiles")
        capa = _ogrinfo(salida, "-features")["layers"][0]
        puntos = [p for f in capa["features"] for p in _vertices(f["geometry"]["coordinates"])]
        xs, ys = [p[0] for p in puntos], [p[1] for p in puntos]
        vuelta = Transformer.from_crs(3857, 32719, always_xy=True)
        este_min, norte_min = vuelta.transform(min(xs), min(ys))
        este_max, norte_max = vuelta.transform(max(xs), max(ys))
        assert este_min == pytest.approx(495000.0, abs=5)
        assert norte_min == pytest.approx(7318000.0, abs=5)
        assert este_max == pytest.approx(495500.0, abs=5)
        assert norte_max == pytest.approx(7318100.0, abs=5)

    @pytest.mark.parametrize("origen_codigo", ["flatgeobuf", "geoparquet"])
    def test_de_ida_y_vuelta_a_geopackage(self, usuario, tmp_path, origen_codigo):
        """Un archivo nuevo se lee de vuelta con el mismo recuento y los mismos atributos."""
        _, intermedio = self._convertir(usuario, tmp_path, origen_codigo)
        job = ConversionJob.objects.create(
            owner=usuario,
            source_path=str(intermedio),
            source_name=intermedio.name,
            source_format_code=origen_codigo,
            source_crs_authority="EPSG",
            source_crs_code="32719",
            target_format_code="gpkg",
            output_path=str(tmp_path / "vuelta.gpkg"),
        )
        resultado = runner.ejecutar(job)
        job.refresh_from_db()
        assert resultado.estado == "done", job.reason_detail
        capa = _ogrinfo(Path(job.output_path), "-features")["layers"][0]
        assert sorted(f["properties"]["nombre"] for f in capa["features"]) == ["L1", "L2", "L3"]
