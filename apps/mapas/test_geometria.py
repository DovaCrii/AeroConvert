"""La cuenta del plano, sin GDAL ni PDF: valores que se saben de antemano."""

from __future__ import annotations

import pytest

from apps.mapas import geometria, plantilla
from apps.visor.testing import WKT_LOCAL, WKT_UTM_19S, WKT_WGS84

CAJA = (345000.0, 6294900.0, 345400.0, 6295100.0)  # 400 m × 200 m


class TestMedida:
    def test_utm_mide_un_metro_por_unidad(self):
        m = geometria.medida_del_sistema(WKT_UTM_19S, (345200, 6295000))
        assert (m.m_por_unidad_x, m.m_por_unidad_y, m.es_geografico) == (1.0, 1.0, False)

    def test_en_grados_un_grado_de_latitud_mide_unos_111_km(self):
        m = geometria.medida_del_sistema(WKT_WGS84, (-70.66, -33.47))
        assert m.es_geografico
        assert 110_500 < m.m_por_unidad_y < 111_500
        # y el de longitud, el coseno de la latitud de eso
        assert 92_000 < m.m_por_unidad_x < 93_500

    @pytest.mark.parametrize("wkt", ["", "   ", WKT_LOCAL, "esto no es un wkt"])
    def test_sin_sistema_que_ubique_se_detiene(self, wkt):
        with pytest.raises(geometria.SinCrs):
            geometria.medida_del_sistema(wkt, (0, 0))


class TestVista:
    def medida(self):
        return geometria.Medida(1.0, 1.0, False, "m")

    def test_elige_la_mayor_escala_normal_en_que_cabe(self):
        # Marco de 200 × 150 mm: 400 m caben a 1:2000 (200 mm), 200 m a 1:2000 (100 mm).
        v = geometria.calcular_vista(CAJA, (200.0, 150.0), self.medida())
        assert v.escala == 2000
        assert not v.recortada

    def test_la_vista_esta_centrada_y_mide_lo_que_dice_la_escala(self):
        v = geometria.calcular_vista(CAJA, (200.0, 150.0), self.medida())
        assert (v.xmin + v.xmax) / 2 == pytest.approx(345200.0)
        assert (v.ymin + v.ymax) / 2 == pytest.approx(6295000.0)
        assert v.ancho == pytest.approx(200.0 / 1000 * 2000)  # 400 m
        assert v.alto == pytest.approx(150.0 / 1000 * 2000)  # 300 m

    def test_una_escala_pedida_que_no_cabe_recorta_y_lo_dice(self):
        v = geometria.calcular_vista(CAJA, (200.0, 150.0), self.medida(), escala=1000)
        assert v.recortada and v.escala == 1000

    def test_la_ampliacion_agranda_lo_que_se_enseña(self):
        v = geometria.calcular_vista(CAJA, (200.0, 150.0), self.medida(), ampliacion=6.0)
        assert v.ancho >= 400 * 6

    def test_sin_extension_no_hay_vista(self):
        with pytest.raises(ValueError):
            geometria.calcular_vista((1, 1, 1, 1), (10, 10), self.medida())


class TestGrilla:
    @pytest.mark.parametrize(
        ("extension", "divisiones", "esperado"),
        [(400, 5, 100), (400, 4, 100), (300, 5, 100), (95, 5, 20), (0.5, 5, 0.1), (7000, 5, 2000)],
    )
    def test_el_paso_es_redondo(self, extension, divisiones, esperado):
        assert geometria.intervalo_de_grilla(extension, divisiones) == pytest.approx(esperado)

    def test_las_marcas_son_multiplos_del_paso_dentro_del_rango(self):
        assert geometria.marcas(345010, 345390, 100) == [345100, 345200, 345300]
        assert geometria.marcas(0, 1, 0.25) == [0, 0.25, 0.5, 0.75, 1]

    def test_el_rotulo_lleva_los_decimales_justos(self):
        assert geometria.rotulo(345100.0, 100, geografico=False) == "345100"
        assert geometria.rotulo(10.25, 0.25, geografico=False) == "10.25"
        assert geometria.rotulo(-70.5, 0.5, geografico=True) == "-70.5°"


class TestBarra:
    @pytest.mark.parametrize("escala", [100, 500, 2500, 5000, 100000])
    @pytest.mark.parametrize("maximo", [40.0, 56.0, 130.0])
    def test_la_barra_cabe_y_su_total_es_redondo(self, escala, maximo):
        largo, texto, tramos = geometria.barra_de_escala(escala, maximo)
        assert largo <= maximo * 1.000001
        assert largo > maximo / 11  # no se queda diminuta
        assert tramos in (2, 4)
        numero = float(texto.split()[0])
        assert numero > 0

    def test_el_largo_es_el_total_a_la_escala(self):
        largo, texto, _ = geometria.barra_de_escala(2000, 100.0)
        assert texto == "200 m"
        assert largo == pytest.approx(100.0)  # 200 m a 1:2000 = 100 mm


def test_los_rotulos_crecen_con_el_papel():
    assert geometria.factor_de_texto(297.0) == pytest.approx(1.0)
    assert geometria.factor_de_texto(1189.0) > 2.4


def test_los_papeles_son_los_de_la_norma_y_los_de_la_lamina_de_documentos():
    """Duplicados a propósito (frontera de documentos): esta prueba los mantiene juntos."""
    from apps.documents import dxf_lamina

    assert plantilla.PAPELES_MM == dxf_lamina.PAPELES_MM
