"""El pegamento del plano, con GDAL de mentira (el CI no tiene GDAL): reglas 1, 3, 4 y 5.

Qué hace GDAL de verdad y qué lee PDFium del PDF lo miden las pruebas `oraculo`.
"""

from __future__ import annotations

import hashlib
import os

import pytest

from apps.engines.base import Disponibilidad
from apps.jobs.motivos import MOTIVOS
from apps.mapas import servicio
from apps.visor import motor
from apps.visor.testing import info_de_gdal

CAJETIN = servicio.cajetin_de("Cliente de prueba", "Obra de prueba", "2026-10-13", "B")


def huella(ruta):
    return hashlib.sha256(ruta.read_bytes()).hexdigest(), ruta.stat().st_mtime_ns


def hacer(tif, **cambios):
    datos = {
        "ruta": tif,
        "nombre_archivo": tif.name,
        "plantilla_id": "ortofoto",
        "papel": "a3",
        "cajetin": CAJETIN,
    }
    datos.update(cambios)
    return servicio.generar(**datos)


@pytest.fixture
def original(tif_de_obra):
    return tif_de_obra, huella(tif_de_obra)


class TestElPlano:
    @pytest.mark.parametrize("plantilla", ["ortofoto", "ubicacion"])
    @pytest.mark.parametrize("papel", ["a4", "a0"])
    def test_sale_un_pdf_y_el_original_queda_igual(
        self, original, gdal_de_mentira, plantilla, papel
    ):
        tif, antes = original
        pdf = hacer(tif, plantilla_id=plantilla, papel=papel)
        assert pdf.startswith(b"%PDF-") and pdf.rstrip().endswith(b"%%EOF")
        assert huella(tif) == antes
        assert not list(tif.parent.glob("*.aux.xml"))
        assert gdal_de_mentira.contar("gdalwarp") == 1

    def test_el_corte_se_pide_sin_reprojectar(self, original, gdal_de_mentira):
        hacer(original[0])
        argumentos = next(a for n, a in gdal_de_mentira.llamadas if n == "gdalwarp")
        assert "-t_srs" not in argumentos  # el plano queda en el sistema del archivo
        assert "-te" in argumentos and "-dstalpha" in argumentos

    def test_con_puntos_confirmados(self, original, gdal_de_mentira):
        pdf = hacer(
            original[0],
            plantilla_id="puntos_de_control",
            texto_de_puntos="PC-01; 345100; 6295000",
            puntos_en_el_sistema_del_archivo=True,
        )
        assert pdf.startswith(b"%PDF-")

    def test_no_queda_ningun_parcial_junto_al_original(self, original, gdal_de_mentira):
        hacer(original[0])
        assert [p.name for p in original[0].parent.iterdir()] == ["ortofoto.tif"]


class TestSeDetiene:
    def verificar_fallo(self, tif, antes, codigo, **cambios):
        with pytest.raises(servicio.ErrorDeMapa) as fallo:
            hacer(tif, **cambios)
        assert fallo.value.codigo == codigo
        assert codigo in MOTIVOS
        assert huella(tif) == antes  # regla 5: también por el camino de fallo
        assert not list(tif.parent.glob("*.parcial*"))
        return fallo.value

    def test_sin_gdal_esta_apagado_con_motivo_y_alternativa(self, original, monkeypatch):
        monkeypatch.setattr(
            motor,
            "disponibilidad",
            lambda: Disponibilidad.no("sin-gdal", "No hay GDAL.", sugerencia="Instálelo."),
        )
        error = self.verificar_fallo(*original, "sin-gdal")
        assert error.sugerencia == "Instálelo."

    def test_sin_sistema_de_referencia_no_se_adivina(self, original, gdal_de_mentira):
        gdal_de_mentira.info = info_de_gdal(wkt=None)
        self.verificar_fallo(*original, "capa-sin-crs")
        assert gdal_de_mentira.contar("gdalwarp") == 0  # ni siquiera se intentó cortar

    def test_sistema_local_tampoco(self, original, gdal_de_mentira):
        from apps.visor.testing import WKT_LOCAL

        gdal_de_mentira.info = info_de_gdal(wkt=WKT_LOCAL)
        self.verificar_fallo(*original, "capa-sin-crs")

    def test_gdal_que_sale_con_codigo_cero_y_sin_archivo(self, original, gdal_de_mentira):
        gdal_de_mentira.escribir = False
        self.verificar_fallo(*original, "sin-salida")

    def test_gdal_que_deja_un_archivo_que_no_es_png(self, original, gdal_de_mentira):
        gdal_de_mentira.contenido = b"esto no es un png"
        self.verificar_fallo(*original, "salida-invalida")

    def test_gdal_que_falla_ya_al_leer_la_ficha(self, original, gdal_de_mentira):
        gdal_de_mentira.fallar_con = motor.ErrorDeGdal("se rompió", "origen-no-legible")
        self.verificar_fallo(*original, "origen-no-legible")

    def test_un_png_de_otro_tamano_no_pasa(self, original, gdal_de_mentira):
        from apps.visor.testing import png_de

        gdal_de_mentira.contenido = png_de(100)
        self.verificar_fallo(*original, "salida-invalida")

    @pytest.mark.parametrize(
        "cambios",
        [{"papel": "a9"}, {"plantilla_id": "no-existe"}, {"escala": 1}, {"escala": 10**9}],
    )
    def test_parametros_invalidos(self, original, gdal_de_mentira, cambios):
        self.verificar_fallo(*original, "mapa-parametros-invalidos", **cambios)

    def test_puntos_sin_confirmar_el_sistema(self, original, gdal_de_mentira):
        self.verificar_fallo(
            *original,
            "mapa-puntos-sin-sistema",
            plantilla_id="puntos_de_control",
            texto_de_puntos="A; 1; 2",
        )

    def test_puntos_con_la_casilla_pero_en_un_archivo_en_grados(self, original, gdal_de_mentira):
        from apps.visor.testing import WKT_WGS84

        gdal_de_mentira.info = info_de_gdal(
            wkt=WKT_WGS84, geotransform=[-70.67, 0.0001, 0, -33.47, 0, -0.0001]
        )
        self.verificar_fallo(
            *original,
            "mapa-puntos-en-grados",
            plantilla_id="puntos_de_control",
            texto_de_puntos="A; 1; 2",
            puntos_en_el_sistema_del_archivo=True,
        )

    def test_puntos_mal_escritos_dicen_la_linea(self, original, gdal_de_mentira):
        error = self.verificar_fallo(
            *original,
            "mapa-puntos-invalidos",
            plantilla_id="puntos_de_control",
            texto_de_puntos="A; 1; 2\nB; uno; 3",
            puntos_en_el_sistema_del_archivo=True,
        )
        assert "línea 2" in str(error)

    def test_sin_ningun_punto(self, original, gdal_de_mentira):
        self.verificar_fallo(
            *original,
            "mapa-sin-puntos",
            plantilla_id="puntos_de_control",
            texto_de_puntos="  ",
            puntos_en_el_sistema_del_archivo=True,
        )


class TestVerificarPdf:
    def test_un_archivo_que_no_es_pdf_no_pasa(self, tmp_path):
        malo = tmp_path / "x.pdf"
        malo.write_bytes(b"no soy un pdf")
        with pytest.raises(servicio.ErrorDeMapa) as fallo:
            servicio.verificar_pdf(malo, "a4", [])
        assert fallo.value.codigo == "salida-invalida"

    def test_sin_archivo(self, tmp_path):
        with pytest.raises(servicio.ErrorDeMapa) as fallo:
            servicio.verificar_pdf(tmp_path / "nada.pdf", "a4", [])
        assert fallo.value.codigo == "sin-salida"

    def test_papel_de_otro_tamano_no_pasa(self, original, gdal_de_mentira, tmp_path, monkeypatch):
        pdf = hacer(original[0], papel="a4")
        archivo = tmp_path / "a4.pdf"
        archivo.write_bytes(pdf)
        with pytest.raises(servicio.ErrorDeMapa):
            servicio.verificar_pdf(archivo, "a3", [])
        servicio.verificar_pdf(archivo, "a4", ["Plano ortofoto", "Sistema de referencia"])

    def test_si_falta_un_texto_no_pasa(self, original, gdal_de_mentira, tmp_path):
        archivo = tmp_path / "a4.pdf"
        archivo.write_bytes(hacer(original[0], papel="a4"))
        with pytest.raises(servicio.ErrorDeMapa):
            servicio.verificar_pdf(archivo, "a4", ["texto que no está"])


def test_el_cajetin_se_limpia():
    c = servicio.cajetin_de("Ana\n\tPérez\x00", "x" * 500)
    assert c.cliente == "Ana Pérez"
    assert len(c.proyecto) == servicio.LARGO_MAXIMO_DE_CAMPO


def test_os_replace_es_lo_que_deja_el_pdf(monkeypatch, original, gdal_de_mentira):
    vistos = []
    real = os.replace
    monkeypatch.setattr(servicio.os, "replace", lambda a, b: (vistos.append((a, b)), real(a, b)))
    hacer(original[0])
    assert any(str(a).endswith("plano.pdf.parcial") for a, _ in vistos)
