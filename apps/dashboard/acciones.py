"""Todo lo que sabe hacer esta aplicación, en una sola lista y buscable.

## Por qué hacía falta

Las capacidades estaban repartidas en tres pantallas que no se hablan: «Convertir» para lo
geoespacial, «PDF» para los once de documentos, y «Compatibilidad» para la matriz de 189
celdas. Quien llega con un archivo en la mano y una intención —«necesito juntar estos planos
y numerarlos»— tiene que saber de antemano en cuál de las tres mirar.

Esto le da la vuelta: **una lista de lo que se puede hacer, agrupada por el tipo de trabajo,
y con un buscador**. No sustituye a las tres pantallas; es la puerta que lleva a ellas.

## Lo que NO es

No es la matriz de capacidades. La matriz contesta «¿puedo llevar este formato exacto a este
otro?» y tiene que enseñar las 189 celdas, apagadas incluidas. Esto contesta «¿qué quiero
hacer?», que es una pregunta con veinte respuestas, no con ciento ochenta y nueve.

De ahí que lo geoespacial entre aquí **por perfil de destino** —«llevarlo a Civil 3D»— y no
por par de formatos: el perfil es la forma en que alguien piensa el problema, y la elección
del formato concreto ya la hace la aplicación.
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlencode

from django.urls import reverse

from . import taxonomia


def sin_tildes(texto: str) -> str:
    """En minúsculas y sin acentos ni eñes, para comparar.

    **No es un detalle de idioma: es un fallo que se veía.** «quitar contraseña» —escrito como
    lo escribe cualquiera, con eñe— no encontraba nada, porque los sinónimos están escritos sin
    acentos y la comparación era literal. Cero resultados se lee como «no se puede», que era
    falso.

    Se normaliza a NFD y se tiran las marcas diacríticas: así «contraseña» y «contrasena»,
    «numeración» y «numeracion», son la misma cosa a efectos de buscar.
    """
    plano = unicodedata.normalize("NFD", texto.lower())
    return "".join(c for c in plano if unicodedata.category(c) != "Mn")


@dataclass(frozen=True)
class Accion:
    """Una cosa que se puede hacer, dicha como la diría quien la necesita."""

    id: str
    nombre: str
    que_hace: str
    #: Qué entrega. Es la pregunta de antes de pulsar, y casi ninguna interfaz la contesta.
    sale: str
    categoria: str
    #: El nombre de la URL, para `reverse()`. Vacío si hoy no lleva a ninguna parte.
    url: str
    icono: str
    #: La familia de color. Ver `--av-fam-*` en `app.css`.
    familia: str
    disponible: bool = True
    motivo: str = ""
    #: Palabras por las que alguien la buscaría y que **no** están en el nombre. Es lo que
    #: hace que «excel» encuentre «Hoja de cálculo a Markdown», o «achurar» encuentre la
    #: marca de agua. Sin esto, un buscador solo sirve a quien ya sabe cómo se llama.
    palabras: tuple[str, ...] = field(default_factory=tuple)
    #: Lo que hay que llevarse en la cadena de consulta para que el enlace no pierda la
    #: elección. Ver `enlace`.
    consulta: dict[str, str] = field(default_factory=dict)
    #: El propósito, debajo del nombre, cuando el nombre es el de un programa: «Para dibujar y
    #: diseñar». La gente busca por programa, pero tiene que seguir viendo para qué sirve.
    para: str = ""

    @property
    def texto_de_busqueda(self) -> str:
        return sin_tildes(
            " ".join((self.nombre, self.para, self.que_hace, self.sale, *self.palabras))
        )

    @property
    def enlace(self) -> str:
        """A dónde lleva la tarjeta, **con la elección dentro**.

        Se resuelve aquí y no con `{% url %}` en la plantilla porque seis de estas acciones
        van al mismo sitio y lo único que las distingue es la consulta. Con `{% url %}` la
        plantilla tendría que saber cuáles llevan parámetros y cuáles no; aquí lo sabe cada
        acción, que es quien lo sabe de verdad.
        """
        if not self.url:
            return ""
        destino = reverse(self.url)
        return f"{destino}?{urlencode(self.consulta)}" if self.consulta else destino


#: El nombre corto de cada formato de salida, para la línea de «Sale:».
#:
#: No sale de `catalogo.FORMATOS[x].nombre` a propósito: allí viven los nombres completos
#: —«Cloud Optimized GeoTIFF», «LAZ compressed point cloud»— que son los correctos en la
#: matriz de compatibilidad y demasiado largos para una tarjeta. Esto es presentación, y
#: vive en la capa de presentación.
SIGLAS = {
    "cog": "COG",
    "geotiff": "GeoTIFF",
    "gpkg": "GeoPackage",
    "copc": "COPC",
    "laz": "LAZ",
    "shp": "Shapefile",
    "geojson": "GeoJSON",
    "geoparquet": "GeoParquet",
    "flatgeobuf": "FlatGeobuf",
    "pmtiles": "PMTiles",
    "kmz": "KMZ",
    "landxml": "LandXML",
    "dxf": "DXF",
    "rinex": "RINEX",
}

#: Cómo se llama la tarjeta de un perfil cuando no es solo el nombre del programa. Nadie lleva un
#: crudo GNSS «a Posproceso»: lo que quiere es pasarlo a RINEX. **Los demás son el programa**
#: («QGIS», «Civil 3D / AutoCAD»): la gente busca por programa, y para qué sirve va debajo.
NOMBRES_DE_ACCION = {"posproceso": "T02, T04 y crudos a RINEX"}

#: Para qué sirve cada programa, en una línea: el subtítulo de su tarjeta (F13.2).
PARA_DE_PERFIL = {
    "civil3d": "Para dibujar y diseñar",
    "qgis": "Para analizar y hacer mapas",
    "arcgis": "Para cartografía profesional",
    "google-earth": "Para ver en el globo",
    "web": "Para publicar en la web",
    "aerobim": "Para modelos BIM",
    "posproceso": "Para posprocesar con RTKLIB o PPP",
}

#: Lo que se escribe para llegar a un perfil, además de su id. Los geoespaciales comparten las
#: palabras de siempre; el de posproceso habla de otra cosa y buscarlo por «ortofoto» sería
#: encontrarlo donde no es.
PALABRAS_DE_PERFIL = {
    "posproceso": (
        "rinex",
        "gnss",
        "gps",
        "trimble",
        "t02",
        "t04",
        "receptor",
        "ppp",
        "crudo",
        "datos de un receptor",
    ),
}

#: Los nombres que tuvo cada programa, para que quien los recuerde siga encontrándolos.
PALABRAS_DE_NOMBRES_VIEJOS = {
    "civil3d": ("diseno y planos", "planos", "diseno", "llevarlo a civil"),
    "qgis": ("analisis y mapas", "analisis", "mapas", "llevarlo a qgis"),
    "arcgis": ("cartografia", "llevarlo a arcgis"),
    "google-earth": ("ver en el globo", "globo", "llevarlo a google earth"),
    "web": ("publicar en la web", "publicar", "llevarlo a visor"),
    "aerobim": ("modelos bim", "bim", "modelos", "llevarlo a aerobim"),
}

#: Un símbolo por perfil, y **distinguible**, no solo distinto.
#:
#: Los seis llevaban la misma diana y el mismo azul. Seis tarjetas idénticas salvo por su
#: título obligan a leer los seis títulos para encontrar uno: el icono dejaba de informar y
#: solo ocupaba sitio.
ICONOS_DE_PERFIL = {
    "civil3d": "icon-destino-plano",
    "qgis": "icon-destino-capas",
    "arcgis": "icon-destino-globo",
    "google-earth": "icon-destino-chincheta",
    "web": "icon-destino-ventana",
    "aerobim": "icon-destino-cubo",
    "posproceso": "icon-destino-satelite",
}


def _salidas_de(perfil) -> str:
    """Los formatos a los que lleva un perfil, sin repetir y en orden de probabilidad.

    Antes las seis tarjetas decían «el formato que ese programa abre», las seis, ocupando dos
    líneas cada una. Una línea que no distingue una tarjeta de otra no está informando.

    El dato ya estaba: `formato_destino` más `destinos_por_familia`. Lo que faltaba era
    decirlo.
    """
    codigos = [perfil.formato_destino, *perfil.destinos_por_familia.values()]
    vistos: list[str] = []
    for codigo in codigos:
        if codigo and codigo not in vistos:
            vistos.append(codigo)
    return " · ".join(SIGLAS.get(c, c.upper()) for c in vistos)


def _de_los_perfiles() -> list[Accion]:
    """Lo geoespacial, **por dónde tiene que abrir** y no por formato.

    Es como está planteada la pantalla de convertir desde el principio: se elige el programa
    de destino y los ajustes se ponen solos. Aquí se repite esa forma de preguntar, porque es
    la que coincide con la de quien tiene el archivo.

    **Y la elección viaja en el enlace.** Las seis iban a `dashboard:convertir` a secas, así
    que pulsar «Llevarlo a QGIS» tiraba justo lo único que la tarjeta había preguntado y
    dejaba a quien la pulsó en la pantalla genérica, eligiendo otra vez.
    """
    from apps.targets import perfiles as perfiles_mod

    return [
        Accion(
            id=f"perfil-{perfil.id}",
            nombre=NOMBRES_DE_ACCION.get(perfil.id, perfil.nombre),
            para=PARA_DE_PERFIL.get(perfil.id, ""),
            que_hace=perfil.descripcion,
            sale=_salidas_de(perfil),
            categoria=taxonomia.grupo_de_perfil(perfil),
            url="dashboard:convertir",
            consulta={"destino": perfil.id},
            icono=ICONOS_DE_PERFIL.get(perfil.id, "icon-destino"),
            familia="gnss" if taxonomia.grupo_de_perfil(perfil) == "gnss" else "destino",
            palabras=(
                *PALABRAS_DE_PERFIL.get(
                    perfil.id, ("ortofoto", "nube de puntos", "raster", "vectorial", perfil.id)
                ),
                *PALABRAS_DE_NOMBRES_VIEJOS.get(perfil.id, ()),
            ),
        )
        for perfil in perfiles_mod.PERFILES.values()
    ]


def _de_los_documentos() -> list[Accion]:
    """Las de documentos y texto, con su disponibilidad de verdad.

    **Sin número escrito aquí**, y es a propósito: decía «las once» cuando ya eran dieciocho.
    Quien las cuenta es `estado_de_herramientas`, que además es quien las tiene.
    """
    from apps.documents.views import estado_de_herramientas

    #: Por qué alguien las buscaría sin usar su nombre.
    SINONIMOS = {
        "unir": ("juntar", "combinar", "fusionar", "merge", "un solo archivo"),
        "organizar": (
            "ordenar",
            "reordenar",
            "girar",
            "rotar",
            # Sin «quitar» a secas: «quitar la contraseña de un PDF» es de Proteger, y esta
            # herramienta empataba con ella y Tino dejaba de contestar (lo cazó `apps/tino`).
            "borrar paginas",
            "eliminar paginas",
            "duplicar",
            "repetir",
            "miniaturas",
        ),
        "dividir": ("separar", "partir", "extraer", "split", "sacar paginas"),
        "imagenes": ("fotos", "escaneo", "jpg", "png", "monografia"),
        "a_imagenes": ("exportar", "lamina", "captura", "jpg", "png"),
        "metadatos": (
            "autor del pdf",
            "quien lo hizo",
            "propiedades del documento",
            "datos ocultos",
            "limpiar antes de enviar",
            "xmp",
        ),
        "extraer_imagenes": ("fotos del pdf", "sacar las fotos", "logotipos", "recuperar fotos"),
        "comparar": (
            "diferencias",
            "que cambio",
            "revision a y b",
            "cotejar",
            "version nueva",
            "lado a lado",
        ),
        "tamano": (
            "recortar",
            "recortar margenes",
            "sobrante en blanco",
            "cambiar a a4",
            "pasar a a3",
            "reducir la hoja",
            "carta",
        ),
        "firmar": (
            "firma digital",
            "firmar con certificado",
            "certificado digital",
            "firma electronica",
            "pades",
        ),
        "verificar_firmas": (
            "verificar firmas",
            "revisar firmas",
            "firmas de un pdf",
            "validar firma",
            "quien firmo",
        ),
        "firma_visible": (
            "firmar",
            "firma escaneada",
            "poner mi firma",
            "rubrica",
            "visto bueno",
        ),
        "formularios": (
            "rellenar",
            "campos",
            "acroform",
            "aplanar",
            "llenar un formulario",
            "casillas",
        ),
        "reparar": (
            "pdf danado",
            "no abre",
            "archivo corrupto",
            "recuperar paginas",
            "descarga cortada",
            "arreglar el pdf",
        ),
        "html_a_pdf": (
            "pagina web a pdf",
            "guardar la pagina",
            "htm",
            "imprimir una pagina web",
            "sitio web",
        ),
        "redactar": (
            "tachar",
            "censurar",
            "ocultar un nombre",
            "datos personales",
            "anonimizar",
            "rut",
        ),
        "telemetria": (
            "srt",
            "gpx",
            "kml",
            "vuelo del dron",
            "recorrido del dron",
            "dji",
            "traza",
        ),
        "portada": (
            "caratula",
            "portada de oferta",
            "portada de procedimiento",
            "plan de licitacion",
            "jej",
            "membrete",
        ),
        "dxf_lamina": (
            "dxf a pdf",
            "plano a pdf",
            "lamina del plano",
            "imprimir un plano",
            "plano dxf",
        ),
        "vuelo_dron": (
            "ppk del dron",
            "uas sync",
            "corregir un vuelo",
            "corregir vuelo",
            "ppk dron",
            "procesamiento de trayectoria",
            "procesar trayectoria",
            "geoetiquetar fotos",
            "posicion corregida de las fotos",
            "trayectoria de trimble",
        ),
        "fotos_dron": (
            "fotos del dron",
            "quitar gps",
            "quitar la posicion de las fotos",
            "exif de fotos",
            "posiciones de las fotos",
            "fotos a kmz",
        ),
        "imagenes_lote": (
            "heic a jpg",
            "webp a jpg",
            "achicar fotos",
            "reducir fotos",
            "fotos por lote",
            "cambiar formato de imagen",
            "comprimir fotos",
        ),
        "escanear": (
            "escanear con el telefono",
            "escanear un documento",
            "foto de una hoja",
            "fotos de hojas",
            "enderezar una hoja",
            "corregir la perspectiva",
            "escaner del celular",
        ),
        "numerar": ("foliar", "paginacion", "numeracion", "numeros de pagina"),
        "marca": ("borrador", "confidencial", "sello", "estampar", "watermark"),
        "proteger": ("contrasena", "clave", "cifrar", "desbloquear", "aes"),
        "office": ("word", "excel", "powerpoint", "docx", "xlsx", "pptx"),
        "a_word": ("editar", "docx", "reflow"),
        "comprimir": ("aligerar", "reducir", "bajar peso", "pesa mucho", "no entra en el correo"),
        # Casi nadie escribe «OCR» buscando esto: escribe lo que le pasa, que es que no puede
        # buscar dentro de un escaneo.
        "ocr": (
            "ocr",
            "reconocer el texto de un escaneo",
            "escaneo",
            "escaneado",
            "reconocer texto",
            "buscar dentro",
            "copiar el texto",
            "seleccionar texto",
        ),
        "video": (
            "video",
            "fotogramas",
            "frames",
            "sacar fotos de un video",
            "comprimir video",
            "recortar video",
            "quitar el audio",
            "mp4",
        ),
        "pdf_a": ("pdf/a", "pdfa", "pdf de archivo", "archivar un pdf", "archivo a largo plazo"),
        # Texto y tablas. «md» y «markdown» en todas, porque quien busca escribe una u otra.
        "md_excel": ("md", "markdown", "xlsx", "hoja de calculo", "tabla", "pegar en un correo"),
        "md_csv": ("md", "markdown", "tabla", "separado por comas", "punto y coma"),
        "md_word": ("md", "markdown", "docx", "texto plano"),
        "md_pdf": ("md", "markdown", "sacar el texto", "copiar el texto"),
        "md_epub": ("md", "markdown", "libro", "ebook", "capitulos"),
        "md_html": ("md", "markdown", "pagina web", "htm", "limpiar"),
        "md_a_pdf": ("md", "markdown", "imprimir", "entregar", "maquetar"),
        "a_epub": ("epub", "libro electronico", "ebook", "kindle", "lector de libros"),
        # Los catálogos se llamaban «de tubería»: se sigue encontrando por la palabra vieja.
        "catalogo_excel": ("tuberia", "catalogo de tuberia", "plant 3d", "mdb", "access"),
        "excel_catalogo": ("tuberia", "catalogo de tuberia", "plant 3d", "mdb", "access"),
    }

    return [
        Accion(
            id=f"pdf-{h['id']}",
            nombre=h["nombre"],
            que_hace=h["que_hace"],
            sale=h["sale"],
            # El grupo sale de la taxonomía única, no de un campo de la herramienta: así hay un
            # solo sitio donde decidir dónde vive cada una. Ver `taxonomia.py`.
            categoria=taxonomia.grupo_de_documento(h["id"]),
            url=h["url"] if h["disponible"] else "",
            consulta=h.get("consulta", {}),
            icono=h["icono"],
            familia=h["familia"],
            disponible=h["disponible"],
            motivo=h.get("motivo", ""),
            palabras=SINONIMOS.get(h["id"], ()),
        )
        for h in estado_de_herramientas()
    ]


#: Búsquedas de ejemplo para la portada, y **cada una demuestra un truco distinto**.
#:
#: No son decoración: un buscador con truco que nadie descubre es un buscador que no sirve.
#: Los tres que tiene este —la palabra de quien busca, el par de formatos, y el contenido del
#: archivo— no se adivinan escribiendo en una caja vacía.
#:
#: Las cubre `test_los_ejemplos_de_la_portada_devuelven_algo`: un ejemplo que no encuentra nada
#: es peor que ninguno, porque enseña que el buscador no funciona.
EJEMPLOS = (
    ("juntar planos", "Encuentra «Unir PDF» sin que ninguna de las dos palabras esté en su nombre"),
    ("tif a jp2", "Escribe los dos formatos y contesta si se puede"),
    ("quitar contraseña", "Encuentra la herramienta por lo que hace, no por cómo se llama"),
    ("excel", "Todo lo que sale de una hoja de cálculo o entra en ella"),
)


def todas() -> list[Accion]:
    return [*_de_los_perfiles(), *_de_los_documentos()]


#: Qué herramientas de documentos aceptan un archivo, según su extensión (F13.8, «archivo
#: primero»). Es una tabla y no una propiedad de cada herramienta porque la pregunta es la
#: inversa —«qué hago con esto»— y porque `test_para_el_archivo` vigila que cada id exista.
#: Los geoespaciales no están aquí: su ficha ya ofrece destinos (`_destinos_para`).
HERRAMIENTAS_POR_EXTENSION = {
    ".pdf": (
        "reparar",
        "tamano",
        "comparar",
        "formularios",
        "firma_visible",
        "firmar",
        "verificar_firmas",
        "redactar",
        "unir",
        "organizar",
        "dividir",
        "comprimir",
        "ocr",
        "pdf_a",
        "numerar",
        "marca",
        "proteger",
        "formularios",
        "metadatos",
        "a_imagenes",
        "extraer_imagenes",
        "a_word",
        "md_pdf",
        "a_epub",
    ),
    ".png": ("imagenes", "imagenes_lote"),
    ".jpg": ("imagenes", "imagenes_lote", "escanear"),
    ".jpeg": ("imagenes", "imagenes_lote", "escanear"),
    ".webp": ("imagenes_lote",),
    ".heic": ("imagenes_lote", "escanear"),
    ".tif": ("imagenes_lote",),
    ".tiff": ("imagenes_lote",),
    ".doc": ("office", "md_word"),
    ".docx": ("office", "md_word", "a_epub"),
    ".xls": ("office", "md_excel"),
    ".xlsx": ("office", "md_excel", "excel_catalogo"),
    ".ppt": ("office",),
    ".pptx": ("office",),
    ".csv": ("md_csv",),
    ".epub": ("md_epub",),
    ".html": ("md_html", "html_a_pdf", "a_epub"),
    ".htm": ("md_html", "html_a_pdf", "a_epub"),
    ".md": ("md_a_pdf", "a_epub"),
    ".srt": ("telemetria",),
    ".mrk": ("vuelo_dron",),
    ".dxf": ("dxf_lamina",),
    ".mdb": ("catalogo_excel",),
    ".accdb": ("catalogo_excel",),
    ".mp4": ("video",),
    ".mov": ("video",),
}


def para_el_archivo(nombre: str) -> list[Accion]:
    """Las herramientas de documentos que aplican a **ese** archivo, por su extensión.

    Las apagadas salen también, con su motivo (regla 4 de `AGENTS.md`): una herramienta que
    aplica pero hoy no puede, no desaparece.
    """
    sufijo = Path(nombre).suffix.lower()
    ids = {f"pdf-{i}" for i in HERRAMIENTAS_POR_EXTENSION.get(sufijo, ())}
    return [a for a in _de_los_documentos() if a.id in ids]


# --- Buscar por par de formatos --------------------------------------------
#
# El catálogo está ordenado por intención —«Llevarlo a QGIS»— y eso cubre a quien llega con un
# archivo y una necesidad. Pero **no cubre a quien ya sabe exactamente lo que quiere**: escribir
# «tif a jp2» no encontraba nada, aunque la aplicación sepa hacerlo desde la primera fase.
#
# La respuesta no es meter las 189 combinaciones en el catálogo: eso es la matriz, y existe.
# Es que el **buscador** entienda la pregunta y lleve al sitio, que es lo que Nielsen Norman
# llama convertir la búsqueda en navegación — cuando lo escrito señala a una sola cosa, se va
# a esa cosa en vez de devolver una lista.

#: Cómo nombra la gente a un formato cuando no usa su código. La clave es el código.
APODOS = {
    "geotiff": ("tif", "tiff", "geotif", "raster"),
    "bigtiff": ("tif grande", "tiff grande"),
    "cog": ("tif en la nube", "cloud optimized"),
    "jp2": ("jpeg2000", "jpeg 2000", "j2k", "jp2000"),
    "jpeg": ("jpg", "foto"),
    "png": ("imagen sin perdida",),
    "ecw": ("hexagon", "erdas"),
    "mrsid": ("sid", "lizardtech"),
    "img": ("erdas imagine",),
    "asc": ("ascii grid", "grid"),
    "shp": ("shapefile", "shape"),
    "gpkg": ("geopackage", "paquete"),
    "geojson": ("json geografico",),
    "geoparquet": ("parquet", "duckdb", "geopandas"),
    "flatgeobuf": ("fgb", "flat geobuf"),
    "pmtiles": ("teselas vectoriales", "protomaps", "mapa web sin servidor"),
    "kml": ("google earth",),
    "kmz": ("google earth comprimido",),
    "dxf": ("autocad", "cad", "dibujo"),
    "landxml": ("puntos cogo", "topografia"),
    "las": ("nube de puntos",),
    "laz": ("nube comprimida",),
    "copc": ("nube en la nube", "cloud optimized point cloud"),
    "puntos": ("libreta", "libreta de puntos", "csv de puntos"),
    "trimble_t0x": ("t01", "t02", "t04", "trimble", "crudo de receptor", "crudo gnss"),
    "rinex": ("gnss", "gps", "posproceso", "ppp", "observaciones gnss"),
    "rinex_obs": ("rinex", "obs", "cambiar version de rinex", "observaciones gnss"),
    "ubx": ("ublox", "u-blox", "ardusimple", "crudo gnss"),
    "sbf": ("septentrio", "crudo gnss"),
    "novatel": ("novatel", "oem7", "crudo gnss"),
    "rt17": ("trimble rt17", "flujo trimble", "crudo gnss"),
    "rtcm3": ("rtcm", "correcciones", "base", "crudo gnss"),
    "binex": ("unavco", "crudo gnss"),
    "javad": ("javad", "greis", "crudo gnss"),
}


#: Por qué vía se reconoció un formato. **Solo desempata entre textos igual de largos.**
#:
#: `.tif` es extensión de `geotiff`, de `cog` y de `bigtiff` a la vez, así que «tif» a secas
#: tiene tres dueños posibles y hay que elegir: quien escribe «un tif» quiere decir el clásico,
#: que es el apodo declarado arriba. Sin esto salía `cog`, que es lo que devolvía el orden del
#: diccionario — o sea, el azar.
_POR_CODIGO, _POR_APODO, _POR_NOMBRE, _POR_EXTENSION_ = 0, 1, 2, 3


def _sin_signos(texto: str) -> str:
    """Todo lo que no sea letra o número pasa a ser un espacio, y los espacios se colapsan.

    **Un signo de interrogación bastaba para que no se reconociera nada.** La búsqueda mira
    palabras completas —«jp2» rodeado de espacios— y «¿tif a jp2?» deja el código pegado al
    cierre, así que no lo encontraba: «tif a jp2» contestaba y «¿tif a jp2?» no. Salió al
    escribir a Tino, que recibe preguntas enteras y no dos palabras sueltas.

    Se aplica **a los dos lados**, a lo escrito y a lo buscable: un nombre del catálogo como
    «Survey point file (PNEZD/PENZD)» también lleva signos, y normalizar solo uno de los dos
    lados lo dejaría fuera.
    """
    return " ".join("".join(c if c.isalnum() else " " for c in texto).split())


def _indice_de_formatos() -> list[tuple[str, str]]:
    """Pares `(texto buscable, código)`, en el orden en que hay que probarlos.

    **Primero por longitud y solo después por vía**, y ese orden no es intercambiable: «jpeg
    2000» tiene que ganar a «jpeg» aunque «jpeg» sea un código exacto y «jpeg 2000» solo un
    apodo. Al revés, «jpeg» se comería las cuatro primeras letras y dejaría un «2000» suelto
    que no es nada.
    """
    from apps.formats import catalogo

    def limpio(texto: str) -> str:
        return _sin_signos(sin_tildes(texto))

    entradas: list[tuple[str, str, int]] = []
    for codigo, formato in catalogo.FORMATOS.items():
        entradas.append((limpio(codigo), codigo, _POR_CODIGO))
        entradas.append((limpio(str(formato.nombre)), codigo, _POR_NOMBRE))
        for extension in formato.extensiones:
            entradas.append((limpio(extension.lstrip(".")), codigo, _POR_EXTENSION_))
        for apodo in APODOS.get(codigo, ()):
            entradas.append((limpio(apodo), codigo, _POR_APODO))

    ordenadas = sorted({e for e in entradas if e[0]}, key=lambda e: (-len(e[0]), e[2]))
    return [(texto, codigo) for texto, codigo, _ in ordenadas]


def formatos_nombrados(busqueda: str) -> list[str]:
    """Los códigos de formato que se reconocen en lo escrito, en el orden en que aparecen.

    **Se busca por palabras completas**, no por trozos: sin eso «asc» aparecería dentro de
    cualquier frase que lo lleve pegado a otra letra, y «las» —que es un formato de nube de
    puntos— saldría en «las páginas», o sea en media aplicación.

    Lo que se marca como gastado es **la palabra, no sus espacios**. Con los espacios dentro,
    dos formatos pegados compartían el de en medio: en «geotiff jpeg2000», el primero se
    quedaba con el espacio y el segundo dejaba de encontrarse. La búsqueda devolvía uno solo y
    por tanto ninguna respuesta.
    """
    texto = " " + _sin_signos(sin_tildes(busqueda)) + " "
    hallados: list[tuple[int, str]] = []
    gastado = [False] * len(texto)

    for aguja, codigo in _indice_de_formatos():
        desde = 0
        while (pos := texto.find(f" {aguja} ", desde)) != -1:
            inicio, fin = pos + 1, pos + 1 + len(aguja)
            if not any(gastado[inicio:fin]):
                for i in range(inicio, fin):
                    gastado[i] = True
                hallados.append((inicio, codigo))
            desde = pos + 1

    vistos: list[str] = []
    for _, codigo in sorted(hallados):
        if codigo not in vistos:
            vistos.append(codigo)
    return vistos


@dataclass(frozen=True)
class Conversion:
    """La respuesta directa a «¿puedo pasar de esto a esto otro?»."""

    origen: str
    destino: str
    nombre_origen: str
    nombre_destino: str
    se_puede: bool
    motivo: str = ""
    sugerencia: str = ""


def conversion_pedida(busqueda: str) -> Conversion | None:
    """`None` si lo escrito no nombra dos formatos.

    Dos y no uno: con uno solo no hay pregunta que contestar —«jp2» a secas puede ser origen o
    destino— y adivinar cuál de los dos es sería contestar otra cosa.
    """
    from apps.engines import registry
    from apps.engines.base import ParDeFormatos
    from apps.formats import catalogo

    codigos = formatos_nombrados(busqueda)
    if len(codigos) < 2:
        return None

    origen, destino = codigos[0], codigos[1]
    celda = registry.celda(ParDeFormatos(origen, destino))
    return Conversion(
        origen=origen,
        destino=destino,
        nombre_origen=str(catalogo.FORMATOS[origen].nombre),
        nombre_destino=str(catalogo.FORMATOS[destino].nombre),
        se_puede=celda.se_puede,
        motivo=celda.mensaje,
        sugerencia=celda.sugerencia,
    )


#: Palabras que no distinguen nada, y que **estropeaban la búsqueda por dar puntos gratis**.
#:
#: La coincidencia es por subcadena, así que «de» aparece dentro de casi todas las fichas y
#: «la» dentro de «láminas», «plano», «archivo»… Con «quitar la contraseña de un pdf», las
#: veinte herramientas empataban gracias a «la», «de» y «un», y la única que de verdad
#: contestaba —«Proteger PDF»— quedaba indistinguible del resto.
#:
#: No se notó antes porque los ejemplos de la portada son dos palabras sueltas. Se notó al
#: escribir a Tino, que recibe frases enteras.
VACIAS = frozenset(
    {
        "a",
        "al",
        "de",
        "del",
        "el",
        "la",
        "las",
        "lo",
        "los",
        "un",
        "una",
        "unos",
        "unas",
        "y",
        "o",
        "en",
        "con",
        "para",
        "por",
        "que",
        "se",
        "su",
        "sus",
        "mi",
        "este",
        "esta",
        "esto",
        "eso",
        "como",
        "hay",
        "es",
        "son",
        "me",
        "te",
        "le",
        "les",
        "no",
        "si",
    }
)


def buscar(busqueda: str = "") -> list[Accion]:
    """Las acciones que encajan con lo escrito, sin agrupar.

    **Todas las palabras tienen que aparecer, en cualquier orden y en cualquier campo.** Es
    lo que hace que «juntar pdf» encuentre «Unir PDF» aunque ninguna de las dos palabras esté
    en su nombre — «juntar» está en los sinónimos y «pdf» en la descripción.

    Vive aparte de `por_categoria` desde que Tino también pregunta: **un ayudante que busque
    distinto que el buscador daría dos respuestas a la misma pregunta**, que es peor que no
    tener ayudante.
    """
    terminos = terminos_utiles(busqueda)
    catalogo = todas()
    encontradas = [a for a in catalogo if all(t in a.texto_de_busqueda for t in terminos)]

    # **Si exigir todas no deja nada, se devuelve lo que más se acerca.**
    #
    # «juntar planos» daba cero: «juntar» está en «Unir PDF» y «planos» en la descripción de
    # otra herramienta, así que ninguna las tenía las dos. Y cero resultados se lee como «no se
    # puede» —que era falso— en la búsqueda más natural del mundo.
    #
    # Se puntúa cada acción por **cuántos términos acierta** y se devuelven las del máximo. No
    # es «cualquiera de las palabras», que soltaría media aplicación: si algo acierta dos, las
    # que aciertan una no salen. Y si el máximo es cero, no sale nada — «xilofono» sigue sin
    # devolver resultados, que es la respuesta correcta.
    if terminos and not encontradas:
        aciertos = puntuar(busqueda)
        techo = max(aciertos.values(), default=0)
        if techo:
            encontradas = [a for a in catalogo if aciertos[a.id] == techo]

    return encontradas


def terminos_utiles(busqueda: str) -> list[str]:
    """Lo escrito, sin tildes, sin signos y **sin las palabras que no distinguen nada**."""
    crudos = _sin_signos(sin_tildes(busqueda)).split()
    return [t for t in crudos if t and t not in VACIAS]


def puntuar(busqueda: str) -> dict[str, int]:
    """Cuántos términos útiles acierta cada acción, por identificador."""
    terminos = terminos_utiles(busqueda)
    return {a.id: sum(t in a.texto_de_busqueda for t in terminos) for a in todas()}


def mejor(busqueda: str) -> Accion | None:
    """La acción que contesta, **o nada si no hay una que destaque**.

    Existe para Tino, y la regla que la define es la que separa un ayudante de un adivino:
    devolver el primero de una lista empatada es contestar al azar con cara de seguridad.

    Dos condiciones, y las dos hacen falta:

    1. **Que gane sola.** Un empate no es una respuesta: es el catálogo otra vez, y el
       catálogo ya está a un clic.
    2. **Que acierte lo suficiente.** Con «me falla al abrir el vuelo tif en el equipo del
       cliente» alguna herramienta acierta un término suelto y queda sola en lo alto — sola,
       pero por casualidad. Se exige acertar al menos dos términos y al menos la mitad de
       los que se escribieron.
    """
    terminos = terminos_utiles(busqueda)
    if not terminos:
        return None

    disponibles = {a.id: a for a in todas() if a.disponible}
    aciertos = {i: n for i, n in puntuar(busqueda).items() if i in disponibles}
    if not aciertos:
        return None

    techo = max(aciertos.values())
    if techo < 2 or techo * 2 < len(terminos):
        return None

    ganadoras = [i for i, n in aciertos.items() if n == techo]
    return disponibles[ganadoras[0]] if len(ganadoras) == 1 else None


def por_categoria(busqueda: str = "") -> list[dict]:
    """Lo mismo que `buscar`, agrupado para la pantalla.

    Una categoría sin resultados no se pinta: un encabezado sobre un hueco hace pensar que
    algo se rompió.
    """
    encontradas = buscar(busqueda)

    grupos = []
    for grupo in taxonomia.GRUPOS:
        clave, titulo, cuando, seccion = grupo.id, grupo.titulo, grupo.cuando, grupo.seccion
        dentro = [a for a in encontradas if a.categoria == clave]
        if dentro:
            grupos.append(
                {
                    "clave": clave,
                    "titulo": titulo,
                    "cuando": cuando,
                    "icono": grupo.icono,
                    "modulo": taxonomia.MODULO_POR_ID[taxonomia.MODULO_DE_GRUPO[clave]],
                    "seccion": reverse(seccion) if seccion else "",
                    "acciones": dentro,
                }
            )
    return grupos
