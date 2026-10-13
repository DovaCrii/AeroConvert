"""Las plantillas JSON y la lista de puntos de control."""

from __future__ import annotations

import json

import pytest

from apps.formats.crs import DECLARADO, Crs
from apps.mapas import plantilla, puntos

CRS = Crs("EPSG", "32719", origen=DECLARADO)


class TestPlantillas:
    def test_hay_los_tres_planos_del_mvp(self):
        assert set(plantilla.todas()) == {"ortofoto", "puntos_de_control", "ubicacion"}
        assert {p.tipo for p in plantilla.todas().values()} == set(plantilla.TIPOS)

    def test_cada_plano_lleva_marco_grilla_norte_escala_leyenda_crs_y_cajetin(self):
        for p in plantilla.todas().values():
            for elemento in ("marco", "grilla", "norte", "escala", "leyenda", "crs", "cajetin"):
                assert p.lleva(elemento), (p.id, elemento)

    def test_salen_de_a4_a_a0(self):
        for p in plantilla.todas().values():
            assert p.papeles == ("a4", "a3", "a2", "a1", "a0")

    def test_son_json_y_no_el_formato_de_otro_programa(self):
        archivos = list(plantilla.CARPETA.iterdir())
        assert archivos and all(a.suffix == ".json" for a in archivos)
        for a in archivos:
            json.loads(a.read_text(encoding="utf-8"))

    @pytest.mark.parametrize(
        "cambio",
        [
            {"tipo": "otro"},
            {"papeles": ["a9"]},
            {"elementos": ["marco", "rayos"]},
            {"panel_mm": 5},
            {"ampliacion": 0.2},
            {"grilla": {"divisiones": 1}},
        ],
    )
    def test_una_plantilla_mal_hecha_se_rechaza(self, cambio):
        datos = json.loads((plantilla.CARPETA / "ortofoto.json").read_text(encoding="utf-8"))
        datos.update(cambio)
        with pytest.raises(plantilla.PlantillaInvalida):
            plantilla._de_dict(datos, "x.json")

    def test_falta_un_campo(self):
        with pytest.raises(plantilla.PlantillaInvalida):
            plantilla._de_dict({"id": "x"}, "x.json")


class TestPuntos:
    def test_lee_con_punto_y_coma_y_coma_decimal(self):
        lista = puntos.leer("PC-01; 345120,5; 6295030,25; 521,3\nPC-02;1;2", CRS)
        assert [p.nombre for p in lista] == ["PC-01", "PC-02"]
        assert (lista[0].este_m, lista[0].norte_m, lista[0].cota_m) == (345120.5, 6295030.25, 521.3)
        assert lista[1].cota_m is None

    def test_cada_punto_sabe_su_sistema(self):
        assert puntos.leer("A 1 2", CRS)[0].punto.crs == CRS

    def test_lee_con_espacios_y_salta_encabezado_y_comentarios(self):
        lista = puntos.leer("nombre este norte\n# nota\nA 10 20\n\nB,30,40", CRS)
        assert [(p.nombre, p.este_m, p.norte_m) for p in lista] == [("A", 10, 20), ("B", 30, 40)]

    @pytest.mark.parametrize(
        ("texto", "linea"),
        [
            ("A; 1", 1),
            ("A; 1; 2\nB; x; 3", 2),
            ("A; 1; 2; abc", 1),
            ("A; 1; 2\nA; 3; 4", 2),
            ("N" * 40 + "; 1; 2", 1),
            ("; 1; 2", 1),
        ],
    )
    def test_una_linea_rota_dice_cual(self, texto, linea):
        with pytest.raises(puntos.PuntosInvalidos) as fallo:
            puntos.leer(texto, CRS)
        assert fallo.value.linea == linea

    def test_hay_un_maximo(self):
        texto = "\n".join(f"P{n}; {n}; {n}" for n in range(puntos.MAXIMO_DE_PUNTOS + 1))
        with pytest.raises(puntos.PuntosInvalidos):
            puntos.leer(texto, CRS)

    def test_vacio_da_lista_vacia(self):
        assert puntos.leer("  \n", CRS) == []
