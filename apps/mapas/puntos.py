"""Los puntos de control que la persona entrega para el plano (F21.5).

Una línea por punto: `nombre; este; norte` y, si se quiere, `; cota`. Separa `;` o tabulador (y
entonces la coma puede ser decimal, como se escribe en español), o espacios y comas si la línea no
trae `;`. Un encabezado se reconoce porque su este y norte no son números y se salta.

## Las coordenadas son del sistema del archivo, y eso se declara

El plano pinta cada punto **en el sistema de la imagen**. Si los puntos estaban en otro (WGS 84
cuando la ortofoto es UTM), caerían a cientos de kilómetros y el plano saldría vacío o, peor, con
puntos en un sitio plausible y equivocado. Por la regla 3 (el CRS no se adivina) la vista exige que
la persona **marque** que las coordenadas están en el mismo sistema que el archivo; sin marcarlo no
hay plano, y la marca no viene puesta de antemano.

Cada punto lleva su sistema: es un `PuntoConCrs`, no un par pelado. Como ese tipo guarda **metros**,
los puntos de control solo se admiten con un sistema proyectado; con grados el plano de puntos queda
apagado con su motivo y su alternativa.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from apps.formats.crs import Crs, PuntoConCrs

MAXIMO_DE_PUNTOS = 500
LARGO_MAXIMO_DE_NOMBRE = 24


class PuntosInvalidos(ValueError):
    """Una línea que no se entiende. `linea` cuenta desde 1 para que la persona la encuentre."""

    def __init__(self, mensaje: str, linea: int = 0):
        super().__init__(mensaje)
        self.linea = linea


@dataclass(frozen=True)
class PuntoDeControl:
    nombre: str
    punto: PuntoConCrs

    @property
    def este_m(self) -> float:
        return self.punto.x_m

    @property
    def norte_m(self) -> float:
        return self.punto.y_m

    @property
    def cota_m(self) -> float | None:
        return self.punto.z_m


_NUMERO = re.compile(r"^[+-]?\d+(?:[.,]\d+)?$")


def _numero(texto: str) -> float | None:
    limpio = texto.strip().replace(" ", "").replace(" ", "")
    if not _NUMERO.match(limpio):
        return None
    return float(limpio.replace(",", "."))


def _campos(linea: str) -> list[str]:
    if ";" in linea:
        return [c.strip() for c in linea.split(";")]
    if "\t" in linea:
        return [c.strip() for c in linea.split("\t")]
    return [c for c in re.split(r"[,\s]+", linea.strip()) if c]


def leer(texto: str, crs: Crs) -> list[PuntoDeControl]:
    """Los puntos del texto, todos en `crs`. Levanta `PuntosInvalidos` con la línea que falla."""
    puntos: list[PuntoDeControl] = []
    nombres: set[str] = set()
    for n, cruda in enumerate((texto or "").splitlines(), start=1):
        linea = cruda.strip()
        if not linea or linea.startswith("#"):
            continue
        campos = _campos(linea)
        if len(campos) < 3:
            raise PuntosInvalidos(
                "Se esperaba «nombre; este; norte» (y, si quiere, «; cota»).", linea=n
            )
        nombre = campos[0]
        este, norte = _numero(campos[1]), _numero(campos[2])
        if este is None or norte is None:
            if not puntos and n == 1:  # el encabezado de una planilla
                continue
            raise PuntosInvalidos("El este y el norte deben ser números.", linea=n)
        cota = None
        if len(campos) >= 4 and campos[3]:
            cota = _numero(campos[3])
            if cota is None:
                raise PuntosInvalidos("La cota debe ser un número.", linea=n)
        if not nombre or len(nombre) > LARGO_MAXIMO_DE_NOMBRE:
            raise PuntosInvalidos(
                f"El nombre va de 1 a {LARGO_MAXIMO_DE_NOMBRE} caracteres.", linea=n
            )
        if nombre in nombres:
            raise PuntosInvalidos(f"El nombre «{nombre}» está repetido.", linea=n)
        nombres.add(nombre)
        puntos.append(PuntoDeControl(nombre, PuntoConCrs(este, norte, crs, cota)))
        if len(puntos) > MAXIMO_DE_PUNTOS:
            raise PuntosInvalidos(f"Son demasiados: el máximo es {MAXIMO_DE_PUNTOS}.", linea=n)
    return puntos
