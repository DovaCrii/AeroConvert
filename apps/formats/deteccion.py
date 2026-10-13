"""Que hay dentro de este archivo, y cuanto nos fiamos de la respuesta.

Tres pasos, del mas barato al mas caro, y cada uno solo **confirma o contradice** al
anterior:

1. **Por firma.** 64 KiB y unos microsegundos. Es lo unico que distingue un BigTIFF de un
   TIFF clasico, que comparten extension y son formatos distintos para quien los abre.
2. **Por extension.** Solo cuando la firma calla: ASC, XYZ y DEM son texto plano y no
   tienen firma. La confianza baja a `extension`, y eso se muestra.
3. **Por GDAL.** Autoritativo, y **opcional**: si no esta instalado, la confianza baja;
   nunca hace fallar la inspeccion.

**Una discrepancia entre firma y extension no es un error.** Un `.tif` que por dentro es un
JP2 renombrado existe, pasa, y lo unico razonable es creerle a la firma y decirlo en la
ficha.
"""

from __future__ import annotations

import hashlib
import os
import re
import struct
from dataclasses import dataclass, field
from pathlib import Path

from . import catalogo, tiff
from . import crs as crs_mod
from . import landxml as landxml_mod
from . import las as las_mod
from . import pdf as pdf_mod
from . import puntos as puntos_mod
from . import rinex as rinex_mod
from . import trimble as trimble_mod

#: Cuanto se lee para reconocer la firma.
BYTES_DE_FIRMA = 65_536

CONFIANZA_FIRMA = "firma"
CONFIANZA_GDAL = "gdal"
CONFIANZA_EXTENSION = "extensión"
CONFIANZA_DESCONOCIDA = "desconocido"

ETIQUETAS_CONFIANZA = {
    CONFIANZA_FIRMA: "reconocido por su contenido",
    CONFIANZA_GDAL: "reconocido por GDAL",
    CONFIANZA_EXTENSION: "supuesto por la extensión",
    CONFIANZA_DESCONOCIDA: "no reconocido",
}


class OrigenIlegible(Exception):
    def __init__(self, mensaje: str, codigo: str) -> None:
        super().__init__(mensaje)
        self.codigo = codigo


@dataclass(frozen=True)
class Acompanante:
    ruta: Path
    extension: str
    presente: bool
    #: `True` si su ausencia pierde informacion, no solo comodidad.
    imprescindible: bool


@dataclass(frozen=True)
class Inspeccion:
    """Todo lo que se sabe del archivo sin abrir la imagen."""

    ruta: Path
    nombre: str
    bytes_totales: int
    codigo_formato: str
    confianza: str
    crs: crs_mod.Crs
    acompanantes: tuple[Acompanante, ...] = ()
    #: Presente solo cuando el archivo es un TIFF o BigTIFF.
    tiff: tiff.CabeceraTiff | None = None
    #: Presente solo cuando el archivo es un LAS, LAZ o COPC.
    las: las_mod.CabeceraLas | None = None
    #: Presente solo cuando el archivo es una libreta de puntos (PNEZD y compañía).
    puntos: puntos_mod.CabeceraPuntos | None = None
    #: Presente solo cuando el archivo es un LandXML.
    landxml: landxml_mod.CabeceraLandXml | None = None
    #: Presente solo cuando el archivo es un PDF.
    pdf: pdf_mod.CabeceraPdf | None = None
    #: Presente solo cuando el archivo es un crudo de Trimble (T00, T01, T02, T04).
    trimble: trimble_mod.CabeceraTrimble | None = None
    avisos: tuple[str, ...] = ()
    detalles: dict = field(default_factory=dict)

    @property
    def formato(self) -> catalogo.Formato | None:
        return catalogo.FORMATOS.get(self.codigo_formato)

    @property
    def familia(self) -> str:
        formato = self.formato
        return formato.familia if formato else ""

    @property
    def reconocido(self) -> bool:
        return self.confianza != CONFIANZA_DESCONOCIDA

    @property
    def etiqueta_confianza(self) -> str:
        return ETIQUETAS_CONFIANZA[self.confianza]

    @property
    def faltan_imprescindibles(self) -> tuple[Acompanante, ...]:
        return tuple(a for a in self.acompanantes if a.imprescindible and not a.presente)


def por_firma(cabecera: bytes, nombre: str = "") -> str | None:
    """El codigo de formato que dice la firma, o `None`.

    El orden importa: BigTIFF y TIFF clasico se diferencian en un solo byte, asi que se
    comparan las firmas completas y no un prefijo.

    ## Una firma puede ser de varios formatos, y ahi decide la extension

    Un GeoPackage, un MBTiles y un GeoPackage raster **son los tres una base SQLite**, con
    los mismos dieciseis bytes al principio. Un KMZ y un DOCX **son los dos un ZIP**. Sin
    mirar el nombre, gana el que este antes en el catalogo: un `.gpkg` vectorial se
    reconocia como `gpkg_raster` -- familia equivocada, veredictos equivocados y destinos
    equivocados -- y eso le pasaba a los GeoPackage que produce esta misma aplicacion.

    Cuando varios candidatos empatan, se prefiere el que ademas cuadre con la extension.
    No es adivinar: es usar el segundo dato que hay. Y si ni asi se decide, gana el
    primero, que es lo que se hacia antes.
    """
    for codigo in ("bigtiff", "geotiff"):
        for firma in catalogo.FORMATOS[codigo].firmas:
            if cabecera.startswith(firma):
                return codigo

    candidatos = [
        formato
        for formato in catalogo.FORMATOS.values()
        if formato.codigo not in ("bigtiff", "geotiff", "cog")
        and any(cabecera.startswith(firma) for firma in formato.firmas)
    ]
    if not candidatos:
        return None
    if len(candidatos) == 1:
        return candidatos[0].codigo

    sufijo = Path(nombre).suffix.lower()
    por_nombre = [f for f in candidatos if sufijo and sufijo in f.extensiones]
    if len(por_nombre) == 1:
        return por_nombre[0].codigo

    # Siguen empatados -- `.gpkg` lo reclaman el vectorial y el raster -- asi que decide
    # quien mire dentro. Ver `_afinar_gpkg()`.
    return (por_nombre or candidatos)[0].codigo


def _afinar_gpkg(ruta: Path, supuesto: str) -> str:
    """Vectorial o raster: eso solo lo dice mirar dentro.

    Un GeoPackage es una base SQLite con una tabla `gpkg_contents` que declara qué guarda:
    `features` es vectorial y `tiles` es raster. La extensión es la misma para los dos, así
    que sin esta consulta hay que elegir a ciegas — y elegir mal cambia la familia entera:
    los destinos que se ofrecen, los veredictos y hasta el motor.

    Si no se puede abrir, se queda lo que dijera la firma. Un archivo ilegible no es motivo
    para negarse a inspeccionarlo: para eso está la confianza.
    """
    import sqlite3

    try:
        # Solo lectura y sin crear nada: `mode=ro` falla si el archivo no existe en vez de
        # inventar una base vacía.
        with sqlite3.connect(f"file:{ruta}?mode=ro", uri=True, timeout=2) as conexion:
            tipos = {
                fila[0] for fila in conexion.execute("SELECT DISTINCT data_type FROM gpkg_contents")
            }
    except sqlite3.Error:
        return supuesto

    if "features" in tipos:
        return "gpkg"
    if tipos & {"tiles", "2d-gridded-coverage"}:
        return "gpkg_raster"
    return supuesto


def por_extension(nombre: str) -> str | None:
    """El formato mas probable segun la extension, cuando la firma no dice nada.

    Cuando varios formatos comparten extension se prefiere el de lectura mas comun. Es una
    suposicion, y por eso la confianza que la acompana es `extension`.
    """
    sufijo = Path(nombre).suffix.lower()
    candidatos = catalogo.por_extension(sufijo)
    if not candidatos:
        return None
    legibles = [f for f in candidatos if f.admite_lectura]
    return (legibles or list(candidatos))[0].codigo


def archivos_acompanantes(ruta: Path, codigo_formato: str) -> tuple[Acompanante, ...]:
    """Los archivos que viajan al lado, y si estan.

    Importa mas de lo que parece: en modo nube hay que subirlos juntos, y **un `.tif` sin
    su `.prj` es un `.tif` sin georreferencia**. El sintoma es que la salida sale bien pero
    esta en el sitio equivocado, que es el peor sintoma que existe.
    """
    formato = catalogo.FORMATOS.get(codigo_formato)
    if formato is None or not formato.acompanantes:
        return ()

    # Un `.prj` solo es imprescindible si el formato no lleva el CRS dentro.
    imprescindibles = set()
    if not formato.lleva_crs_incrustado:
        imprescindibles.update({".prj", ".tfw", ".jgw", ".pgw", ".j2w", ".wld"})
    if codigo_formato == "shp":
        imprescindibles.update({".shx", ".dbf", ".prj"})

    base = ruta.with_suffix("")
    encontrados = []
    for extension in sorted(formato.acompanantes):
        # `.aux.xml` cuelga del nombre completo, no del tronco: `x.tif.aux.xml`.
        candidata = (
            ruta.with_name(ruta.name + extension)
            if extension.startswith(".aux")
            else base.with_suffix(extension)
        )
        encontrados.append(
            Acompanante(
                ruta=candidata,
                extension=extension,
                presente=candidata.exists(),
                imprescindible=extension in imprescindibles,
            )
        )
    return tuple(encontrados)


def _crs_de_prj(ruta: Path) -> crs_mod.Crs:
    prj = ruta.with_suffix(".prj")
    if not prj.exists():
        return crs_mod.SIN_CRS
    try:
        return crs_mod.desde_wkt(prj.read_text(encoding="utf-8", errors="replace"))
    except OSError:
        return crs_mod.SIN_CRS


@dataclass
class _Hallazgos:
    """Lo que va quedando de mirar un archivo, paso a paso. Solo lo usa `inspeccionar`."""

    codigo: str | None
    confianza: str
    avisos: list[str] = field(default_factory=list)
    crs: crs_mod.Crs = crs_mod.SIN_CRS
    tiff: object = None
    las: object = None
    puntos: object = None
    landxml: object = None
    pdf: object = None
    trimble: object = None

    def descartar(self, aviso: str) -> None:
        """No era lo que su extensión o su firma prometían: se queda sin formato y se dice."""
        self.codigo = ""
        self.confianza = CONFIANZA_DESCONOCIDA
        self.avisos.append(aviso)


def inspeccionar(ruta: str | Path) -> Inspeccion:
    """Lee la cabecera y devuelve lo que se sabe. **No abre la imagen.**

    Levanta `OrigenIlegible` con motivo de codigo estable cuando ni siquiera se puede
    mirar: no existe, no hay permiso, es una carpeta, o es un marcador de OneDrive.
    """
    ruta = Path(ruta)

    tamano, cabecera = _leer_el_principio(ruta)
    hallazgos = _reconocer_el_formato(ruta, cabecera)

    # Cada lector mira solo su formato; el orden es el de siempre, y uno puede dejar al
    # archivo sin formato (`descartar`) antes de que le toque al siguiente.
    _leer_tiff(ruta, hallazgos)
    _leer_las(ruta, hallazgos)
    _leer_libreta(ruta, hallazgos)
    _leer_pdf(ruta, hallazgos)
    _leer_trimble(ruta, hallazgos)
    _leer_rinex(ruta, hallazgos)
    _leer_landxml(ruta, hallazgos)
    _leer_crs_vectorial(ruta, hallazgos)
    _resolver_el_crs_restante(ruta, hallazgos)

    codigo = hallazgos.codigo
    return Inspeccion(
        ruta=ruta,
        nombre=ruta.name,
        bytes_totales=tamano,
        codigo_formato=codigo or "",
        confianza=hallazgos.confianza,
        crs=hallazgos.crs,
        acompanantes=archivos_acompanantes(ruta, codigo or ""),
        tiff=hallazgos.tiff,
        las=hallazgos.las,
        puntos=hallazgos.puntos,
        landxml=hallazgos.landxml,
        pdf=hallazgos.pdf,
        trimble=hallazgos.trimble,
        avisos=tuple(hallazgos.avisos),
        detalles={},
    )


def _leer_el_principio(ruta: Path) -> tuple[int, bytes]:
    """Tamaño y primeros bytes del archivo, o `OrigenIlegible` con su motivo."""
    if not ruta.exists():
        raise OrigenIlegible(f"No hay ningún archivo en {ruta}.", "origen-no-legible")
    if ruta.is_dir():
        raise OrigenIlegible(f"{ruta} es una carpeta, no un archivo.", "origen-no-legible")

    try:
        tamano = ruta.stat().st_size
    except OSError as fallo:
        raise OrigenIlegible(f"No se pudo leer {ruta}: {fallo}", "origen-no-legible") from fallo

    if _es_marcador_en_la_nube(ruta):
        raise OrigenIlegible(
            f"{ruta.name} figura en la carpeta pero su contenido no esta descargado "
            "(OneDrive con Archivos a Peticion). Abrelo una vez en el Explorador, o marca "
            "«Conservar siempre en este dispositivo», y vuelve a intentarlo.",
            "solo-marcador-en-la-nube",
        )

    if tamano == 0:
        raise OrigenIlegible(f"{ruta.name} tiene 0 bytes.", "origen-no-legible")

    try:
        with open(ruta, "rb") as archivo:
            cabecera = archivo.read(BYTES_DE_FIRMA)
    except PermissionError as fallo:
        raise OrigenIlegible(
            f"{ruta.name} esta abierto en otro programa o no hay permiso de lectura.",
            "origen-bloqueado",
        ) from fallo
    except OSError as fallo:
        raise OrigenIlegible(
            f"No se pudo leer {ruta.name}: {fallo}", "origen-no-legible"
        ) from fallo
    return tamano, cabecera


def _reconocer_el_formato(ruta: Path, cabecera: bytes) -> _Hallazgos:
    """Firma, extensión y la discrepancia entre ambas. Un VRT con otra extensión no se acepta."""
    avisos: list[str] = []
    codigo = por_firma(cabecera, ruta.name)
    confianza = CONFIANZA_FIRMA

    if codigo in ("gpkg", "gpkg_raster"):
        codigo = _afinar_gpkg(ruta, codigo)

    if codigo is None:
        codigo = por_extension(ruta.name)
        confianza = CONFIANZA_EXTENSION if codigo else CONFIANZA_DESCONOCIDA
    else:
        supuesto = por_extension(ruta.name)
        formato_firma = catalogo.FORMATOS[codigo]
        if supuesto and supuesto != codigo:
            supuesta = catalogo.FORMATOS[supuesto]
            # Compartir extension no es discrepancia: `.tif` es geotiff y bigtiff a la vez.
            if not (formato_firma.extensiones & supuesta.extensiones):
                avisos.append(
                    f"La extensión dice {supuesta.nombre} pero el contenido es "
                    f"{formato_firma.nombre}. Gana el contenido."
                )

    # **B-04: GDAL decide el controlador por el contenido, no por la extensión.** Un VRT
    # guardado como `falso.asc` o `falso.tif` lo abre el controlador VRT en `gdalinfo` y en
    # `gdal_translate` (medido en p340 con GDAL 3.12.2, 2026-10-06), y un VRT nombra otros
    # archivos del disco como fuente. Un VRT solo se acepta si se declara como tal.
    if codigo != "vrt" and cabecera.lstrip(b"\xef\xbb\xbf \t\r\n").startswith(b"<VRTDataset"):
        avisos.append(
            f"{ruta.name} es un mosaico virtual (VRT) con otra extensión. Un VRT apunta a otros "
            "archivos del disco, así que solo se acepta con la extensión .vrt."
        )
        codigo = None
        confianza = CONFIANZA_DESCONOCIDA

    return _Hallazgos(codigo=codigo, confianza=confianza, avisos=avisos)


def _leer_tiff(ruta: Path, h: _Hallazgos) -> None:
    if h.codigo not in ("geotiff", "bigtiff", "cog"):
        return
    try:
        h.tiff = tiff.leer_cabecera(ruta)
    # `ArithmeticError`: una etiqueta DOUBLE con inf o nan hace `int()` levantar
    # `OverflowError`, que no es un `ValueError`.
    except (tiff.NoEsTiff, OSError, ValueError, ArithmeticError) as fallo:
        h.avisos.append(f"Empieza como un TIFF pero la cabecera no se pudo leer: {fallo}")
        return

    cabecera_tiff = h.tiff
    h.codigo = "bigtiff" if cabecera_tiff.es_bigtiff else "geotiff"
    if cabecera_tiff.epsg:
        h.crs = crs_mod.epsg(cabecera_tiff.epsg, origen=crs_mod.INCRUSTADO)
    if cabecera_tiff.es_bigtiff and not cabecera_tiff.necesitaba_bigtiff:
        # La coma decimal, no el punto: el resto de la ficha dice «466,2 MB» y
        # «2,56 cm/px», y mezclar las dos convenciones en la misma tarjeta se nota.
        gigas = f"{cabecera_tiff.bytes_sin_comprimir / 1e9:.2f}".replace(".", ",")
        h.avisos.append(
            f"Es BigTIFF sin necesitarlo: sin comprimir ocupa {gigas} GB, muy por "
            "debajo del techo de 4 GB del TIFF clásico. Reescribirlo como clásico "
            "no pierde nada y lo abre mucho más software."
        )
    if cabecera_tiff.tiene_alfa:
        h.avisos.append(
            "Trae una banda alfa. Varios CAD la pintan como una banda gris más o "
            "dejan negro donde debería ser transparente."
        )


def _leer_las(ruta: Path, h: _Hallazgos) -> None:
    if h.codigo not in ("las", "laz", "copc"):
        return
    try:
        h.las = las_mod.leer_cabecera(ruta)
    # `struct.error` se cuela con un archivo truncado en el sitio justo.
    except (las_mod.NoEsLas, OSError, ValueError, struct.error) as fallo:
        h.avisos.append(f"Empieza como un LAS pero la cabecera no se pudo leer: {fallo}")
        return

    cabecera_las = h.las
    # **La firma no distingue las tres cosas: las tres empiezan por `LASF`.** Un LAZ
    # es un LAS con los datos comprimidos, y un COPC es un LAZ con un octree dentro.
    # Solo la cabecera lo dice, y para AeroBim la diferencia es entre poder abrir la
    # nube y no poder.
    if cabecera_las.es_copc:
        h.codigo = "copc"
    elif cabecera_las.comprimido:
        h.codigo = "laz"
    else:
        h.codigo = "las"

    if cabecera_las.epsg:
        h.crs = crs_mod.epsg(cabecera_las.epsg, origen=crs_mod.INCRUSTADO)
    elif cabecera_las.wkt:
        h.crs = crs_mod.desde_wkt(cabecera_las.wkt, origen=crs_mod.INCRUSTADO)

    if not cabecera_las.precision_suficiente_para_float32:
        h.avisos.append(
            "Las coordenadas son demasiado grandes para float32: pasarlas a "
            "precisión simple sin restar el desplazamiento de cabecera mueve los "
            "puntos unos 20 cm. Cualquier visor que lo haga mal se notará."
        )


def _leer_libreta(ruta: Path, h: _Hallazgos) -> None:
    if h.codigo != "puntos":
        return
    try:
        h.puntos = puntos_mod.leer(ruta)
    except (puntos_mod.NoEsArchivoDePuntos, OSError, ValueError) as fallo:
        # Un `.csv` que no es una libreta de puntos es un `.csv` cualquiera, y decirlo
        # es mejor que dejar la ficha en blanco: la extensión no promete nada.
        h.descartar(f"Tiene extensión de libreta de puntos pero no lo es: {fallo}")
        return

    cabecera_puntos = h.puntos
    h.avisos.extend(_avisos_de_puntos(cabecera_puntos))
    if not cabecera_puntos.leido_completo:
        h.avisos.append(
            "Es una libreta muy grande: el conteo y los límites son de las primeras "
            f"{puntos_mod.LINEAS_MAXIMAS_AL_INSPECCIONAR:,} líneas".replace(",", ".")
            + ". Convertirla la recorre entera."
        )


def _leer_pdf(ruta: Path, h: _Hallazgos) -> None:
    if h.codigo != "pdf":
        return
    try:
        h.pdf = pdf_mod.leer_cabecera(ruta)
    except pdf_mod.NoEsPdf as fallo:
        h.avisos.append(f"Empieza como un PDF pero no se pudo leer: {fallo}")
        return
    h.avisos.extend(_avisos_de_pdf(h.pdf))


def _leer_trimble(ruta: Path, h: _Hallazgos) -> None:
    if h.codigo != "trimble_t0x":
        return
    try:
        h.trimble = trimble_mod.leer_cabecera(ruta)
    except (trimble_mod.NoEsTrimble, OSError, ValueError) as fallo:
        # Cuatro bytes de firma los puede tener cualquier cosa. Si el bloque que debe
        # venir detras no esta, no es un crudo de Trimble y no se finge que lo sea.
        h.descartar(f"Empieza como un crudo de Trimble pero no lo es: {fallo}")
        return
    h.avisos.append(f"Dato crudo de {h.trimble.descripcion}.")


def _leer_rinex(ruta: Path, h: _Hallazgos) -> None:
    if h.codigo != "rinex_obs":
        return
    try:
        cabecera_rinex = rinex_mod.leer_cabecera(ruta)
        if not cabecera_rinex.es_observacion:
            raise rinex_mod.NoEsRinex("es de navegación, no de observación")
    except (rinex_mod.NoEsRinex, OSError, ValueError) as fallo:
        # `.obs` y `.rnx` los usan otros programas: la extensión no promete un RINEX.
        h.descartar(f"Tiene extensión de RINEX de observación pero no lo es: {fallo}")
        return
    h.avisos.append(
        f"RINEX {cabecera_rinex.version:.2f} de observación"
        + (f", receptor {cabecera_rinex.receptor}" if cabecera_rinex.receptor else "")
        + "."
    )


def _leer_landxml(ruta: Path, h: _Hallazgos) -> None:
    if h.codigo != "landxml":
        return
    try:
        h.landxml = landxml_mod.leer_cabecera(ruta)
    except landxml_mod.NoEsLandXml as fallo:
        # Un `.xml` que no es un LandXML es un `.xml` cualquiera. La extensión no
        # promete nada: la comparten media docena de formatos y todos los que no lo son.
        h.descartar(f"Tiene extensión .xml pero no es un LandXML: {fallo}")
        return

    cabecera_landxml = h.landxml
    if cabecera_landxml.epsg:
        # Lo escribe quien hizo el archivo: «EPSG:32719» y «abc» existen de verdad, y
        # un `int()` suelto convertía un dato mal escrito en un error 500.
        texto_epsg = str(cabecera_landxml.epsg).strip().upper().removeprefix("EPSG:")
        if texto_epsg.isdigit():
            h.crs = crs_mod.epsg(int(texto_epsg), origen=crs_mod.INCRUSTADO)
        else:
            h.avisos.append(
                f"El LandXML dice epsgCode «{cabecera_landxml.epsg}», que no es un "
                "número de EPSG: no se usa. Declare el sistema al convertir."
            )
    h.avisos.extend(_avisos_de_landxml(cabecera_landxml))


#: Cuánto de un GeoJSON se mira buscando su miembro `crs`. Suele ser de lo primero que se escribe.
BYTES_DE_GEOJSON = 1_048_576
_CRS_DE_GEOJSON = re.compile(rb'"crs"\s*:\s*\{.*?"name"\s*:\s*"([^"]+)"', re.DOTALL)
_EPSG_EN_NOMBRE = re.compile(r"(?:EPSG:{1,2}|EPSG/0/)(\d{3,6})\s*$", re.IGNORECASE)


def crs_de_geojson(ruta: Path) -> crs_mod.Crs:
    """El sistema que **declara** el miembro `crs` de un GeoJSON; `SIN_CRS` si no lo declara.

    Un GeoJSON sin `crs` queda sin sistema leído, aunque la norma (RFC 7946) diga WGS 84: es lo
    que el archivo no dice, y una libreta de coordenadas UTM guardada como GeoJSON sin `crs` no
    está en 4326. Quien sepa que lo está, lo declara. `OGC:CRS84` (4326 con longitud primero)
    sí se reconoce: lo escribe el archivo.
    """
    try:
        with open(ruta, "rb") as archivo:
            cabeza = archivo.read(BYTES_DE_GEOJSON)
    except OSError:
        return crs_mod.SIN_CRS
    coincidencia = _CRS_DE_GEOJSON.search(cabeza)
    if not coincidencia:
        return crs_mod.SIN_CRS
    nombre = coincidencia.group(1).decode("utf-8", errors="replace").strip()
    if nombre.upper().endswith("CRS84"):
        return crs_mod.epsg(4326, origen=crs_mod.INCRUSTADO)
    epsg_ = _EPSG_EN_NOMBRE.search(nombre)
    if not epsg_:
        return crs_mod.SIN_CRS
    try:
        return crs_mod.epsg(int(epsg_.group(1)), origen=crs_mod.INCRUSTADO)
    except ValueError:
        return crs_mod.SIN_CRS


def crs_de_geopackage(ruta: Path) -> crs_mod.Crs:
    """El sistema de las capas de un GeoPackage vectorial, leído de sus tablas.

    `srs_id` 0 (cartesiano sin definir) y -1 (geográfico sin definir) son **ausencia**, no un
    sistema. Si las capas no coinciden entre sí, no se elige ninguna: sin CRS leído.
    """
    import sqlite3

    try:
        with sqlite3.connect(f"file:{ruta}?mode=ro", uri=True, timeout=2) as conexion:
            ids = {fila[0] for fila in conexion.execute("SELECT srs_id FROM gpkg_geometry_columns")}
            if len(ids) != 1:
                return crs_mod.SIN_CRS
            srs_id = ids.pop()
            if srs_id is None or srs_id <= 0:
                return crs_mod.SIN_CRS
            fila = conexion.execute(
                "SELECT organization, organization_coordsys_id, definition "
                "FROM gpkg_spatial_ref_sys WHERE srs_id = ?",
                (srs_id,),
            ).fetchone()
    except sqlite3.Error:
        return crs_mod.SIN_CRS
    if fila is None:
        return crs_mod.SIN_CRS
    organizacion, codigo, definicion = fila
    if str(organizacion or "").upper() == "EPSG" and codigo and int(codigo) > 0:
        return crs_mod.epsg(int(codigo), origen=crs_mod.INCRUSTADO)
    if definicion and str(definicion).strip().lower() != "undefined":
        return crs_mod.desde_wkt(str(definicion), origen=crs_mod.INCRUSTADO)
    return crs_mod.SIN_CRS


def _leer_crs_vectorial(ruta: Path, h: _Hallazgos) -> None:
    """GeoPackage y GeoJSON llevan su sistema **dentro**: se lee, no se supone."""
    if h.crs.conocido:
        return
    if h.codigo == "gpkg":
        h.crs = crs_de_geopackage(ruta)
    elif h.codigo == "geojson":
        h.crs = crs_de_geojson(ruta)


def _resolver_el_crs_restante(ruta: Path, h: _Hallazgos) -> None:
    """Lo que no trajo el archivo: el `.prj` de al lado y, al final, lo que impone el formato."""
    if not h.crs.conocido:
        h.crs = _crs_de_prj(ruta)

    if not h.crs.conocido:
        # Lo que impone el formato. Un KML **solo** existe en EPSG:4326, así que decirlo no
        # es adivinar: es leer la norma. Va el último para que no pise nada de lo que traiga
        # el archivo, aunque en estos formatos no puede haber otra cosa.
        formato = catalogo.FORMATOS.get(h.codigo or "")
        if formato is not None and formato.crs_fijo:
            h.crs = crs_mod.epsg(int(formato.crs_fijo), origen=crs_mod.POR_NORMA)


def _avisos_de_pdf(cabecera: pdf_mod.CabeceraPdf) -> list[str]:
    """Lo que hay que decir de un PDF.

    El que importa es el del PDF cifrado: se reconoce, se cuenta como PDF, y no se puede
    hacer nada con él. Decirlo aquí evita que alguien lo componga y descubra el problema
    al final.
    """
    if cabecera.cifrado:
        return [
            "Pide contraseña, así que no se puede leer ni componer. Ábralo con la clave y "
            "guárdelo sin ella."
        ]

    avisos = [f"Contiene {cabecera.resumen}."]
    if cabecera.mezcla_orientaciones:
        avisos.append(
            "Mezcla hojas verticales y apaisadas. Al unirlo con otros conviene mirar la "
            "lista de páginas antes: girar una lámina no pierde nada, pero dejarla al "
            "revés se ve en el papel."
        )
    avisos.extend(cabecera.avisos)
    return avisos


def _avisos_de_landxml(cabecera: landxml_mod.CabeceraLandXml) -> list[str]:
    """Lo que hay que decir de un LandXML.

    El aviso que importa es el del archivo que **solo** trae superficies o alineamientos: se
    reconoce, se sabe qué tiene dentro, y aun así no hay conversión que ofrecer. Callarlo
    dejaría a alguien pulsando un botón que va a fallar; decirlo aquí lo evita.
    """
    avisos = [f"Contiene {cabecera.resumen}."]

    if cabecera.solo_trae_lo_que_no_se_convierte:
        avisos.append(
            "Hoy solo se convierten los puntos de un LandXML. Las superficies y los "
            "alineamientos se reconocen y se cuentan, pero no se traducen todavía: hacerlo "
            "sin un archivo real con el que contrastarlo produciría una superficie que "
            "parece correcta y no lo es."
        )

    if cabecera.tiene_puntos and not cabecera.epsg:
        avisos.append(
            "No declara <CoordinateSystem>, así que el archivo no dice dónde están sus "
            "puntos. Hay que declarar el EPSG."
        )

    avisos.extend(cabecera.avisos)
    return avisos


def _avisos_de_puntos(cabecera: puntos_mod.CabeceraPuntos) -> list[str]:
    """Lo que hay que decir de una libreta de puntos, y en qué tono.

    El aviso importante es el del orden ambiguo, y se escribe con la consecuencia y no con
    el diagnóstico: «hay que elegir el orden» no mueve a nadie, «si se elige mal los puntos
    caen a 9.650 km» sí. La cifra sale del propio archivo.
    """
    avisos: list[str] = []

    if cabecera.hay_que_preguntar:
        kilometros = f"{cabecera.distancia_si_se_invierte_m / 1000:.0f}".replace(",", ".")
        avisos.append(
            f"No se puede deducir si el archivo es {cabecera.orden.upper()} o "
            f"{cabecera.orden_alternativo.upper()}: las dos columnas de coordenadas caben "
            "como este UTM. Hay que elegirlo a mano, y elegir mal no da ningún error: "
            f"deja los puntos a unos {kilometros} km de donde van."
        )
    else:
        avisos.append(
            f"Orden de columnas {cabecera.orden.upper()}, "
            f"{cabecera.etiqueta_certeza}. Compruébelo en la vista previa antes de "
            "convertir."
        )

    if cabecera.lineas_ignoradas:
        avisos.append(
            f"{cabecera.lineas_ignoradas} línea(s) no se pudieron interpretar y se van a "
            "quedar fuera."
        )

    return avisos


#: Atributo de Windows para un archivo cuyo contenido vive en la nube y no en el disco.
#: OneDrive con Archivos a Peticion lo pone, y el archivo *parece* estar ahi. Es la causa
#: mas confundible de "en mi PC abre y en el suyo no", asi que tiene motivo propio en vez
#: de acabar como `formato-no-reconocido`.
FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS = 0x00400000
FILE_ATTRIBUTE_OFFLINE = 0x00001000


def _es_marcador_en_la_nube(ruta: Path) -> bool:
    if os.name != "nt":
        return False
    try:
        atributos = ruta.stat().st_file_attributes  # type: ignore[attr-defined]
    except (AttributeError, OSError):
        return False
    return bool(atributos & (FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS | FILE_ATTRIBUTE_OFFLINE))


def huella(ruta: Path, *, trozo: int = 1_048_576, progreso=None) -> str:
    """`sha256` del archivo, por trozos.

    Por trozos y no de golpe porque estos archivos son de gigabytes y `read()` entero
    tumbaria el proceso. `progreso` recibe la fraccion completada: en un archivo grande la
    huella tarda minutos y **tiene que verse**, o parece que la aplicacion se colgo.
    """
    total = ruta.stat().st_size or 1
    leidos = 0
    digestor = hashlib.sha256()
    with open(ruta, "rb") as archivo:
        while True:
            datos = archivo.read(trozo)
            if not datos:
                break
            digestor.update(datos)
            leidos += len(datos)
            if progreso is not None:
                progreso(leidos / total)
    return digestor.hexdigest()
