"""Las pantallas del mapa automático: sesión, 403 por vista nueva, y los estados con su motivo."""

from __future__ import annotations

import hashlib

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse

from apps.engines.base import Disponibilidad
from apps.visor import motor
from apps.visor.testing import info_de_gdal


def huella(ruta):
    """Regla 5: contenido y mtime del original, para compararlos tras cada camino."""
    return hashlib.sha256(ruta.read_bytes()).hexdigest(), ruta.stat().st_mtime_ns


pytestmark = pytest.mark.django_db

POST = {"plantilla": "ortofoto", "papel": "a4", "cliente": "Cliente de prueba"}


class TestSesion:
    @pytest.mark.parametrize("nombre", ["mapas:inicio", "mapas:plano"])
    def test_sin_sesion_va_a_la_entrada(self, client, nombre):
        r = (
            client.get(reverse(nombre))
            if nombre == "mapas:inicio"
            else client.post(reverse(nombre))
        )
        assert r.status_code == 302 and "/entrar/" in r["Location"]

    def test_el_plano_no_se_pide_por_get(self, con_sesion):
        assert con_sesion.get(reverse("mapas:plano")).status_code == 405


class TestAcceso403:
    """Una ruta fuera de las carpetas permitidas es 403 con su código, en las dos vistas."""

    def test_inicio(self, con_sesion, raiz_de_obra, tmp_path, gdal_de_mentira):
        fuera = tmp_path / "secreto.tif"
        fuera.write_bytes(b"II*\x00")
        antes = huella(fuera)
        r = con_sesion.get(reverse("mapas:inicio"), {"ruta": str(fuera)})
        assert huella(fuera) == antes
        assert r.status_code == 403
        assert b"ruta-no-permitida" in r.content

    def test_plano(self, con_sesion, raiz_de_obra, tmp_path, gdal_de_mentira):
        fuera = tmp_path / "secreto.tif"
        fuera.write_bytes(b"II*\x00")
        antes = huella(fuera)
        r = con_sesion.post(reverse("mapas:plano"), {**POST, "ruta": str(fuera)})
        assert huella(fuera) == antes
        assert r.status_code == 403
        assert not r.content.startswith(b"%PDF")

    def test_un_resultado_de_otra_persona_no_se_abre(self, con_sesion, gdal_de_mentira):
        otra = get_user_model().objects.create_user("beto")
        from apps.jobs.models import HECHO, ConversionJob

        trabajo = ConversionJob.objects.create(owner=otra, status=HECHO, output_path="x.tif")
        r = con_sesion.post(reverse("mapas:plano"), {**POST, "ruta": f"resultado:{trabajo.pk}"})
        assert r.status_code in (403, 404, 422)
        assert not r.content.startswith(b"%PDF")


class TestEstados:
    def test_la_portada_pide_el_archivo(self, con_sesion, gdal_de_mentira):
        r = con_sesion.get(reverse("mapas:inicio"))
        assert r.status_code == 200 and b"forma-mapa" in r.content

    def test_sin_gdal_esta_apagado_con_motivo_y_alternativa(
        self, con_sesion, tif_de_obra, monkeypatch
    ):
        monkeypatch.setattr(
            motor,
            "disponibilidad",
            lambda: Disponibilidad.no("sin-gdal", "No hay GDAL.", sugerencia="Instale QGIS."),
        )
        antes = huella(tif_de_obra)
        r = con_sesion.get(reverse("mapas:inicio"), {"ruta": str(tif_de_obra)})
        assert huella(tif_de_obra) == antes
        assert r.status_code == 503
        assert b'data-motivo="sin-gdal"' in r.content and b"Instale QGIS." in r.content

    def test_el_formulario_del_archivo(self, con_sesion, tif_de_obra, gdal_de_mentira):
        r = con_sesion.get(reverse("mapas:inicio"), {"ruta": str(tif_de_obra)})
        cuerpo = r.content.decode()
        assert r.status_code == 200
        assert "WGS 84 / UTM zone 19S" in cuerpo and "EPSG:32719" in cuerpo
        for plano in ("Plano ortofoto", "Plano de puntos de control", "Plano de ubicación"):
            assert plano in cuerpo
        assert 'name="puntos_en_el_sistema_del_archivo"' in cuerpo
        # La casilla no viene marcada: el sistema de los puntos no se da por supuesto.
        assert 'name="puntos_en_el_sistema_del_archivo" value="1"\n               >' in cuerpo or (
            "checked" not in cuerpo.split('name="puntos_en_el_sistema_del_archivo"')[1][:60]
        )

    def test_sin_sistema_el_plano_se_detiene_y_no_sugiere_uno(
        self, con_sesion, tif_de_obra, gdal_de_mentira
    ):
        gdal_de_mentira.info = info_de_gdal(wkt=None)
        r = con_sesion.get(reverse("mapas:inicio"), {"ruta": str(tif_de_obra)})
        assert r.status_code == 422
        assert b"capa-sin-crs" in r.content
        assert b"forma-plano" not in r.content  # no hay formulario que enviar

    def test_un_archivo_que_no_es_tiff(self, con_sesion, raiz_de_obra, gdal_de_mentira):
        dxf = raiz_de_obra / "plano.dxf"
        dxf.write_text("0\nEOF\n", newline="\n")
        r = con_sesion.get(reverse("mapas:inicio"), {"ruta": str(dxf)})
        assert r.status_code == 422 and b"formato-no-reconocido" in r.content


class TestElPdf:
    def test_se_descarga_un_pdf(self, con_sesion, tif_de_obra, gdal_de_mentira):
        r = con_sesion.post(reverse("mapas:plano"), {**POST, "ruta": str(tif_de_obra)})
        assert r.status_code == 200
        assert r["Content-Type"] == "application/pdf"
        assert "attachment" in r["Content-Disposition"]
        assert "ortofoto-ortofoto-a4.pdf" in r["Content-Disposition"]
        assert r["Cache-Control"] == "private, no-store"
        assert r.content.startswith(b"%PDF-")

    def test_el_original_no_cambia(self, con_sesion, tif_de_obra, gdal_de_mentira):
        antes = (tif_de_obra.read_bytes(), tif_de_obra.stat().st_mtime_ns)
        con_sesion.post(reverse("mapas:plano"), {**POST, "ruta": str(tif_de_obra)})
        con_sesion.post(reverse("mapas:plano"), {**POST, "papel": "a9", "ruta": str(tif_de_obra)})
        assert (tif_de_obra.read_bytes(), tif_de_obra.stat().st_mtime_ns) == antes

    def test_un_papel_invalido_dice_por_que(self, con_sesion, tif_de_obra, gdal_de_mentira):
        r = con_sesion.post(
            reverse("mapas:plano"), {**POST, "papel": "a9", "ruta": str(tif_de_obra)}
        )
        assert r.status_code == 422 and b"mapa-parametros-invalidos" in r.content

    def test_una_escala_que_no_es_numero(self, con_sesion, tif_de_obra, gdal_de_mentira):
        r = con_sesion.post(
            reverse("mapas:plano"), {**POST, "escala": "mil", "ruta": str(tif_de_obra)}
        )
        assert r.status_code == 422

    def test_la_escala_se_acepta_como_1_dos_puntos(self, con_sesion, tif_de_obra, gdal_de_mentira):
        r = con_sesion.post(
            reverse("mapas:plano"), {**POST, "escala": "1:2.000", "ruta": str(tif_de_obra)}
        )
        assert r.status_code == 200

    @pytest.mark.parametrize("escala", ["²", "①", "١٠٠٠", "1e3", "-5"])
    def test_una_escala_con_cifras_raras_es_422_y_no_500(
        self, con_sesion, tif_de_obra, gdal_de_mentira, escala
    ):
        antes = huella(tif_de_obra)
        r = con_sesion.post(
            reverse("mapas:plano"), {**POST, "escala": escala, "ruta": str(tif_de_obra)}
        )
        assert r.status_code == 422 and b"mapa-parametros-invalidos" in r.content
        assert huella(tif_de_obra) == antes

    def test_puntos_sin_confirmar_no_dan_plano(self, con_sesion, tif_de_obra, gdal_de_mentira):
        antes = huella(tif_de_obra)
        r = con_sesion.post(
            reverse("mapas:plano"),
            {
                **POST,
                "plantilla": "puntos_de_control",
                "puntos": "A; 345100; 6295000",
                "ruta": str(tif_de_obra),
            },
        )
        assert r.status_code == 422 and b"mapa-puntos-sin-sistema" in r.content
        assert huella(tif_de_obra) == antes
        # y lo que escribió la persona no se pierde
        assert b"345100" in r.content


def test_el_modulo_mapa_esta_encendido():
    from apps.dashboard import taxonomia

    modulo = taxonomia.MODULO_POR_ID["mapa"]
    assert modulo.enlace == "mapas:inicio" and not modulo.motivo
    assert reverse(modulo.enlace) == "/mapas/"
