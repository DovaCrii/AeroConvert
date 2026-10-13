"""El plano contra otros lectores (regla 2): PDFium lee el PDF, GDAL lee el GeoTIFF.

Se corren con `uv run pytest -m oraculo apps/mapas` y quedan deseleccionadas en el gate (el CI no
tiene GDAL). El archivo es un **GeoTIFF sintético** de 400 × 200 m en EPSG:32719 (esquina
noroeste en 345 000, 6 295 100), un tablero de colores que se distingue del fondo gris del plano.

## Quién comprueba qué

- **Los textos** (título, escala, sistema, cajetín, rótulos de la grilla): PDFium (`pypdfium2`), no
  reportlab, que es quien los escribió.
- **El tamaño del papel**: `PdfPage.get_size()` de PDFium, contra la norma ISO 216.
- **La escala**: la separación en milímetros de dos rótulos de la grilla **leída del PDF**, por la
  escala **leída del PDF**, debe dar la diferencia de coordenadas de esos mismos rótulos. Y la barra
  gráfica (trazos del PDF) debe medir su total a esa escala.
- **La grilla contra la imagen**: se dibuja la página con PDFium y se mide dónde caen los píxeles de
  color de la ortofoto; su borde izquierdo, derecho y superior deben coincidir con los rótulos de
  `gdalinfo -json` (`cornerCoordinates`) interpolados entre los rótulos de la grilla (≤ 1 mm de
  papel: a 1:2000 son 2 m de terreno).
- **El centro en WGS 84** que el plano escribe: `gdaltransform`.
- **El original no se toca**: `sha256` y `mtime` tras todo.
"""

from __future__ import annotations

import hashlib
import json
import re

import numpy as np
import pytest

from apps.mapas import plantilla, servicio
from apps.visor import motor
from apps.visor.testing import crear_geotiff_sintetico, herramienta_externa

pdfium = pytest.importorskip("pypdfium2")

pytestmark = [
    pytest.mark.oraculo,
    pytest.mark.skipif(
        motor.ejecutable("gdalwarp") is None or motor.ejecutable("gdalinfo") is None,
        reason="Sin GDAL en esta máquina: se corre donde esté instalado.",
    ),
]

PT_A_MM = 25.4 / 72
CAJETIN = servicio.cajetin_de("Cliente de prueba", "Obra de prueba", "2026-10-13", "B")
PUNTOS = "PC-01; 345120.500; 6295030.250; 521.3\nPC-02; 345300; 6294990\nFUERA; 100; 100"


@pytest.fixture
def obra(tmp_path, settings):
    settings.RAICES_PERMITIDAS = str(tmp_path)
    settings.MODO = settings.MODO_TALLER
    settings.VISOR_CACHE = str(tmp_path / "cache-visor")
    settings.VISOR_CACHE_MAX_MB = 64
    carpeta = tmp_path / "obra"
    carpeta.mkdir()
    return carpeta


@pytest.fixture
def tif(obra):
    return crear_geotiff_sintetico(obra / "ortofoto.tif")


def _huella(ruta):
    return hashlib.sha256(ruta.read_bytes()).hexdigest(), ruta.stat().st_mtime_ns


def _plano(tif, plantilla_id="ortofoto", papel="a3", **cambios):
    datos = {
        "ruta": tif,
        "nombre_archivo": tif.name,
        "plantilla_id": plantilla_id,
        "papel": papel,
        "cajetin": CAJETIN,
    }
    if plantilla_id == "puntos_de_control":
        datos.update(texto_de_puntos=PUNTOS, puntos_en_el_sistema_del_archivo=True)
    datos.update(cambios)
    return servicio.generar(**datos)


def _pagina(pdf: bytes):
    return pdfium.PdfDocument(pdf)[0]


def _texto(pagina) -> str:
    return pagina.get_textpage().get_text_range()


def _centro_de(pagina, cadena: str, desde: int = 0) -> tuple[float, float]:
    """El centro `(x, y)` en mm (desde la esquina inferior izquierda) de la primera aparición de
    `cadena`, como la ve PDFium."""
    buscador = pagina.get_textpage().search(cadena)
    encontrada = buscador.get_next()
    assert encontrada is not None, f"PDFium no encuentra «{cadena}»"
    indice, cuantas = encontrada
    cajas = [pagina.get_textpage().get_charbox(i) for i in range(indice, indice + cuantas)]
    izq = min(c[0] for c in cajas)
    der = max(c[2] for c in cajas)
    abajo = min(c[1] for c in cajas)
    arriba = max(c[3] for c in cajas)
    return (izq + der) / 2 * PT_A_MM, (abajo + arriba) / 2 * PT_A_MM


def _rotulos(pagina, digitos: int) -> list[tuple[float, float, float]]:
    """Los rótulos de grilla de `digitos` cifras que PDFium lee: `(valor, x_mm, y_mm)`, por valor.

    Los de seis cifras son estes (UTM 19S, 345 000 a 345 400) y los de siete, nortes."""
    patron = rf"(?<![\d.])\d{{{digitos}}}(?![\d.])"
    valores = sorted({int(v) for v in re.findall(patron, _texto(pagina))})
    salida = []
    for valor in valores:
        x, y = _centro_de(pagina, str(valor))
        salida.append((float(valor), x, y))
    assert len(salida) >= 2, f"PDFium lee menos de dos rótulos de {digitos} cifras"
    return salida


def _esquinas_de_gdalinfo(tif):
    crudo = motor.correr("gdalinfo", ["-json", str(tif)], plazo_s=60).salida
    esquinas = json.loads(crudo)["cornerCoordinates"]
    return esquinas["upperLeft"], esquinas["lowerRight"]


def _bbox_de_color_en_mm(pagina, escala_de_dibujo: float):
    """Dónde caen, en mm del papel (origen abajo a la izquierda), los píxeles **de color**."""
    mapa = pagina.render(scale=escala_de_dibujo).to_numpy().astype(int)
    saturacion = mapa[..., :3].max(axis=2) - mapa[..., :3].min(axis=2)
    ys, xs = np.nonzero(saturacion > 60)
    assert xs.size > 1000, "no se ve la ortofoto en la página"
    mm_por_px = PT_A_MM / escala_de_dibujo
    alto_mm = mapa.shape[0] * mm_por_px
    return (
        xs.min() * mm_por_px,
        alto_mm - (ys.max() + 1) * mm_por_px,
        (xs.max() + 1) * mm_por_px,
        alto_mm - ys.min() * mm_por_px,
    )


def _escala_de(texto: str) -> int:
    m = re.search(r"Escala 1:(\d+)", texto)
    assert m, "el PDF no dice su escala"
    return int(m.group(1))


class TestTextos:
    def test_los_textos_obligatorios_estan_en_el_pdf(self, tif):
        texto = _texto(_pagina(_plano(tif)))
        for esperado in (
            "Plano ortofoto",
            "Escala 1:",
            "Norte de cuadrícula",
            "Leyenda",
            "Sistema de referencia",
            "WGS 84 / UTM zone 19S",
            "EPSG:32719",
            "Cliente de prueba",
            "Obra de prueba",
            "2026-10-13",
            "ortofoto.tif",
        ):
            assert esperado in texto, esperado
        assert re.search(r"Revisi.n\s*B", texto.replace("\r\n", " "))

    @pytest.mark.parametrize("papel", ["a4", "a3", "a2", "a1", "a0"])
    def test_el_papel_mide_lo_que_dice_la_norma(self, tif, papel):
        ancho_pt, alto_pt = _pagina(_plano(tif, papel=papel)).get_size()
        ancho, alto = plantilla.PAPELES_MM[papel]
        assert ancho_pt * PT_A_MM == pytest.approx(ancho, abs=0.5)
        assert alto_pt * PT_A_MM == pytest.approx(alto, abs=0.5)

    def test_el_centro_en_wgs84_es_el_de_gdaltransform(self, tif):
        texto = _texto(_pagina(_plano(tif, "ubicacion")))
        m = re.search(r"Lat (-?\d+\.\d+).+Lon (-?\d+\.\d+)", texto.replace("\r\n", " "))
        assert m
        # `CRS:84` es WGS 84 en orden lon, lat: sin el orden de ejes de EPSG:4326.
        salida = herramienta_externa(
            "gdaltransform",
            ["-s_srs", "EPSG:32719", "-t_srs", "CRS:84"],
            entrada="345200 6295000\n",
        ).stdout.split()
        lon, lat = float(salida[0]), float(salida[1])
        assert float(m.group(1)) == pytest.approx(lat, abs=1e-5)
        assert float(m.group(2)) == pytest.approx(lon, abs=1e-5)


class TestEscalaYGrilla:
    @pytest.mark.parametrize("papel", ["a4", "a3", "a1"])
    def test_la_separacion_de_los_rotulos_es_la_escala(self, tif, papel):
        pagina = _pagina(_plano(tif, papel=papel))
        escala = _escala_de(_texto(pagina))
        estes = _rotulos(pagina, 6)
        nortes = _rotulos(pagina, 7)
        (e1, x1, _), (e2, x2, _) = estes[0], estes[-1]
        (n1, _, y1), (n2, _, y2) = nortes[0], nortes[-1]
        # La separación entre rótulos medida en el PDF, por la escala que el PDF declara, debe dar
        # la diferencia de coordenadas que los mismos rótulos escriben.
        assert (x2 - x1) / 1000 * escala == pytest.approx(e2 - e1, rel=0.003)
        assert abs(y2 - y1) / 1000 * escala == pytest.approx(n2 - n1, rel=0.005)

    def test_la_barra_grafica_mide_su_total_a_esa_escala(self, tif):
        pagina = _pagina(_plano(tif, papel="a3"))
        texto = _texto(pagina)
        escala = _escala_de(texto)
        total = re.search(r"(\d+(?:\.\d+)?) (km|m)\b", texto[texto.index("Escala") :])
        assert total
        total_m = float(total.group(1)) * (1000 if total.group(2) == "km" else 1)
        factor = (420.0 / 297.0) ** 0.7
        tramos = []
        for objeto in pagina.get_objects(filter=[pdfium.raw.FPDF_PAGEOBJ_PATH]):
            izq, abajo, der, arriba = objeto.get_pos()
            alto_mm, ancho_mm = (arriba - abajo) * PT_A_MM, (der - izq) * PT_A_MM
            # Los tramos de la barra: rectángulos de 1,7 × factor mm de alto (más el trazo).
            if 1.7 * factor <= alto_mm <= 2.5 * factor and ancho_mm > 3.0:
                tramos.append((izq, der))
        assert tramos, "no se encuentra la barra de escala en el PDF"
        largo_mm = (max(t[1] for t in tramos) - min(t[0] for t in tramos)) * PT_A_MM - 0.3
        assert largo_mm / 1000 * escala == pytest.approx(total_m, rel=0.01)

    @pytest.mark.parametrize("papel", ["a4", "a3", "a1"])
    def test_la_imagen_cae_donde_dicen_los_rotulos_y_gdalinfo(self, tif, papel):
        """Las esquinas de la imagen en la página dibujada, contra `gdalinfo` y la grilla."""
        pagina = _pagina(_plano(tif, papel=papel))
        escala = _escala_de(_texto(pagina))
        (este_o, norte_n), (este_e, norte_s) = _esquinas_de_gdalinfo(tif)
        izq, abajo, der, arriba = _bbox_de_color_en_mm(pagina, 3.0)
        # Metros por mm de papel, y la posición de un rótulo conocido como ancla.
        m_por_mm = escala / 1000.0
        ancla_e, ancla_x, _ = _rotulos(pagina, 6)[0]
        ancla_n, _, ancla_y = _rotulos(pagina, 7)[0]
        esperado_izq = ancla_x + (este_o - ancla_e) / m_por_mm
        esperado_der = ancla_x + (este_e - ancla_e) / m_por_mm
        esperado_arriba = ancla_y + (norte_n - ancla_n) / m_por_mm
        esperado_abajo = ancla_y + (norte_s - ancla_n) / m_por_mm
        for medido, esperado in (
            (izq, esperado_izq),
            (der, esperado_der),
            (arriba, esperado_arriba),
            (abajo, esperado_abajo),
        ):
            assert medido == pytest.approx(esperado, abs=1.0), (papel, medido, esperado)

    def test_una_escala_pedida_manda_sobre_la_automatica(self, tif):
        pagina = _pagina(_plano(tif, papel="a3", escala=1000))
        assert _escala_de(_texto(pagina)) == 1000
        (e1, x1, _), (e2, x2, _) = _rotulos(pagina, 6)[0], _rotulos(pagina, 6)[-1]
        assert (x2 - x1) == pytest.approx(e2 - e1, rel=0.003)  # a 1:1000, 1 m = 1 mm


class TestPuntos:
    def test_cada_punto_cae_en_su_coordenada(self, tif):
        pagina = _pagina(_plano(tif, "puntos_de_control", papel="a3"))
        texto = _texto(pagina)
        escala = _escala_de(texto)
        ancla_e, ancla_x, _ = _rotulos(pagina, 6)[0]
        ancla_n, _, ancla_y = _rotulos(pagina, 7)[0]
        m_por_mm = escala / 1000.0
        # La placa del nombre empieza ~2,3 mm (× factor) a la derecha del símbolo, y el centro
        # de la palabra está a la mitad de su ancho: se compara el borde izquierdo del nombre.
        factor = (420.0 / 297.0) ** 0.7
        for nombre, este, norte in (
            ("PC-01", 345120.5, 6295030.25),
            ("PC-02", 345300.0, 6294990.0),
        ):
            buscador = pagina.get_textpage().search(nombre)
            indice, _ = buscador.get_next()
            caja = pagina.get_textpage().get_charbox(indice)
            izquierda_mm = caja[0] * PT_A_MM
            esperado_x = ancla_x + (este - ancla_e) / m_por_mm + 2.3 * factor
            assert izquierda_mm == pytest.approx(esperado_x, abs=1.0), nombre
            centro_y = (caja[1] + caja[3]) / 2 * PT_A_MM
            esperado_y = ancla_y + (norte - ancla_n) / m_por_mm + 0.95 * factor + 0.85 * factor
            assert centro_y == pytest.approx(esperado_y, abs=1.5), nombre

    def test_el_punto_fuera_del_plano_se_dice_y_no_se_dibuja(self, tif):
        texto = _texto(_pagina(_plano(tif, "puntos_de_control")))
        assert "fuera de este plano" in texto
        assert "Puntos de control (3)" in texto


class TestReglas:
    def test_sin_sistema_de_referencia_se_detiene(self, obra):
        sin_crs = crear_geotiff_sintetico(obra / "sin-crs.tif", epsg=None)
        antes = _huella(sin_crs)
        with pytest.raises(servicio.ErrorDeMapa) as fallo:
            _plano(sin_crs)
        assert fallo.value.codigo == "capa-sin-crs"
        assert _huella(sin_crs) == antes

    def test_el_original_no_cambia_tras_hacer_los_tres_planos(self, tif):
        antes = _huella(tif)
        for plan in ("ortofoto", "puntos_de_control", "ubicacion"):
            _plano(tif, plan, papel="a4")
        assert _huella(tif) == antes
        assert not list(tif.parent.glob("*.aux.xml"))
        assert [p.name for p in tif.parent.iterdir()] == ["ortofoto.tif"]

    def test_un_archivo_en_grados_rotula_en_grados(self, obra):
        geografico = crear_geotiff_sintetico(
            obra / "grados.tif", epsg="EPSG:4326", caja=(-70.6700, -33.4700, -70.6600, -33.4780)
        )
        pagina = _pagina(_plano(geografico, papel="a4"))
        texto = _texto(pagina)
        assert "°" in texto and "Unidades: grados" in texto and "EPSG:4326" in texto
        assert "en grados la escala varía" in texto.replace("\r\n", " ")
