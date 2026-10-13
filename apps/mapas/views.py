"""Mapa automático (F21.5): tres planos en PDF de una ortofoto, con marco, grilla y cajetín.

## Quién puede qué

Las dos vistas piden **sesión** (`login_required`, 302 a la entrada). `inicio` es de solo lectura
(`require_GET`); `plano` hace un cómputo y devuelve un PDF, y por eso es `POST` (con CSRF): los
datos del cajetín —cliente, proyecto— no deben quedar en una dirección ni en el historial del
navegador. El archivo llega por `entrada.resolver`, la puerta única: una ruta de la carpeta
compartida **dentro de las raíces permitidas** o el resultado de un trabajo **de quien pregunta**.
Lo que no pasa por ahí es un **403** con su código (`ruta-no-permitida`), como en el visor.

## Nada sale del equipo (D5)

El corte lo hace GDAL del propio archivo y el PDF lo compone reportlab aquí. No hay mapa base de
internet, ni teselas, ni peticiones de salida; el JavaScript es el del explorador de carpetas.

## Los estados

Cada uno dice por qué y qué hacer, y ninguno sugiere un sistema de referencia «probable»: GDAL
ausente (`sin-gdal`), archivo que no se abre, **archivo sin sistema** (`capa-sin-crs`: el plano se
detiene), puntos sin confirmar o en grados, y el plano hecho (que se descarga).
"""

from __future__ import annotations

import logging
from pathlib import Path

from django.contrib.auth.decorators import login_required
from django.http import HttpResponse
from django.shortcuts import render
from django.utils.http import content_disposition_header
from django.views.decorators.http import require_GET, require_POST

from apps.core import entrada as entrada_mod
from apps.core import modo as modo_mod
from apps.jobs.motivos import MOTIVOS
from apps.visor import cache, motor
from apps.visor import capa as capa_mod

from . import plantilla as plantilla_mod
from . import servicio

registro = logging.getLogger(__name__)

EXTENSIONES = (".tif", ".tiff")
_SOLO_TIFF = "El plano parte de un GeoTIFF o un COG (.tif o .tiff)."

#: El código HTTP de cada motivo con el que el plano no sale. Lo que no está aquí es 422: la
#: petición se entendió, pero con este archivo o estos datos no se puede.
ESTADO_DE_MOTIVO = {"sin-gdal": 503, "ruta-no-permitida": 403, "tardo-demasiado": 504}


def _contexto() -> dict:
    return {
        "seccion": "mapas",
        "etiqueta_seccion": "Mapa",
        "titulo_pagina": "Planos de una ortofoto",
        "proposito": (
            "Un PDF listo para imprimir, de A4 a A0: la ortofoto, sus puntos de control o su "
            "ubicación, con grilla de coordenadas, norte, escala y cajetín. Todo se hace en este "
            "equipo."
        ),
        "plantillas": list(plantilla_mod.todas().values()),
        "papeles": [(k, plantilla_mod.ETIQUETAS_PAPEL[k]) for k in plantilla_mod.PAPELES_MM],
    }


def _es_tif(ruta) -> bool:
    return Path(ruta).suffix.lower() in EXTENSIONES


def _abrir(request, contexto: dict, texto: str):
    """`(origen, None)` o `(None, respuesta)`: el archivo por la puerta única."""
    try:
        origen = entrada_mod.resolver(texto, usuario=request.user)
    except modo_mod.RutaNoPermitida as fallo:
        contexto.update(error=str(fallo), codigo_error=fallo.codigo)
        return None, render(request, "mapas/inicio.html", contexto, status=403)
    if not _es_tif(origen.ruta) or not Path(origen.ruta).is_file():
        contexto.update(
            error=_SOLO_TIFF if not _es_tif(origen.ruta) else "Ese archivo ya no está.",
            codigo_error="formato-no-reconocido"
            if not _es_tif(origen.ruta)
            else "origen-no-legible",
        )
        return None, render(request, "mapas/inicio.html", contexto, status=422)
    return origen, None


def _con_motivo(contexto: dict, codigo: str, mensaje: str) -> None:
    motivo = MOTIVOS.get(codigo)
    contexto.update(
        error=mensaje or (motivo.mensaje if motivo else codigo),
        codigo_error=codigo,
        sugerencia=motivo.sugerencia if motivo else "",
    )


@login_required
@require_GET
def inicio(request):
    contexto = _contexto()
    texto = (request.GET.get("ruta") or "").strip()
    if not texto:
        contexto["propios"] = _resultados_propios(request.user)
        return render(request, "mapas/inicio.html", contexto)

    disponibilidad = motor.disponibilidad()
    if not disponibilidad.disponible:
        contexto["gdal"] = disponibilidad
        return render(request, "mapas/inicio.html", contexto, status=503)

    origen, respuesta = _abrir(request, contexto, texto)
    if respuesta is not None:
        return respuesta
    try:
        capa = capa_mod.con_cache(origen.ruta, cache.clave_de(origen.ruta))
    except (motor.ErrorDeGdal, OSError) as fallo:
        codigo = getattr(fallo, "codigo", "origen-no-legible")
        _con_motivo(contexto, codigo, str(fallo) if codigo != "origen-no-legible" else "")
        return render(request, "mapas/inicio.html", contexto, status=422)

    contexto.update(capa=capa, nombre_origen=origen.nombre, token=origen.token)
    if not capa.dibujable:
        _con_motivo(contexto, capa.motivo, "")
        return render(request, "mapas/inicio.html", contexto, status=422)
    return render(request, "mapas/inicio.html", contexto)


def _escala_pedida(texto: str) -> int | None:
    limpio = (texto or "").strip().lower().removeprefix("1:").replace(".", "").replace(" ", "")
    if not limpio:
        return None
    if not (limpio.isascii() and limpio.isdigit()):
        raise servicio.ErrorDeMapa(
            "La escala va como un número, por ejemplo 1000.", "mapa-parametros-invalidos"
        )
    return int(limpio)


@login_required
@require_POST
def plano(request):
    contexto = _contexto()
    texto = (request.POST.get("ruta") or "").strip()
    origen, respuesta = _abrir(request, contexto, texto)
    if respuesta is not None:
        return respuesta
    datos = {
        "plantilla": request.POST.get("plantilla", ""),
        "papel": request.POST.get("papel", ""),
        "escala": request.POST.get("escala", ""),
        "cliente": request.POST.get("cliente", ""),
        "proyecto": request.POST.get("proyecto", ""),
        "fecha": request.POST.get("fecha", ""),
        "revision": request.POST.get("revision", ""),
        "puntos": request.POST.get("puntos", ""),
        "confirma": bool(request.POST.get("puntos_en_el_sistema_del_archivo")),
    }
    contexto.update(valores=datos, nombre_origen=origen.nombre, token=origen.token)
    try:
        contenido = servicio.generar(
            ruta=Path(origen.ruta),
            nombre_archivo=origen.nombre,
            plantilla_id=datos["plantilla"],
            papel=datos["papel"],
            cajetin=servicio.cajetin_de(
                datos["cliente"], datos["proyecto"], datos["fecha"], datos["revision"]
            ),
            escala=_escala_pedida(datos["escala"]),
            texto_de_puntos=datos["puntos"],
            puntos_en_el_sistema_del_archivo=datos["confirma"],
        )
    except servicio.ErrorDeMapa as fallo:
        _con_motivo(contexto, fallo.codigo, str(fallo))
        if fallo.sugerencia:
            contexto["sugerencia"] = fallo.sugerencia
        try:
            contexto["capa"] = capa_mod.con_cache(origen.ruta, cache.clave_de(origen.ruta))
        except (motor.ErrorDeGdal, OSError):
            pass
        return render(
            request, "mapas/inicio.html", contexto, status=ESTADO_DE_MOTIVO.get(fallo.codigo, 422)
        )

    nombre = f"{Path(origen.nombre).stem}-{datos['plantilla']}-{datos['papel']}.pdf"
    respuesta = HttpResponse(contenido, content_type="application/pdf")
    respuesta["Content-Disposition"] = content_disposition_header(True, nombre)
    respuesta["Cache-Control"] = "private, no-store"
    return respuesta


def _resultados_propios(usuario) -> list[dict]:
    """Las salidas de trabajos **propios** que son una imagen: lo mismo que ofrece el visor."""
    from apps.visor import views as visor_views

    return visor_views._resultados_propios(usuario)
