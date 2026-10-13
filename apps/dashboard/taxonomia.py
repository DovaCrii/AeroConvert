"""Una sola forma de agrupar las herramientas (F13.1).

## Por qué existe

Había **dos clasificaciones que no coincidían**. La portada y el lateral agrupaban con
`acciones.CATEGORIAS` (planos · gnss · documentos · texto) y el índice de `/documentos/` con
`views.GRUPOS` (componer · transformar · marcar · proteger · texto), así que la misma herramienta
vivía en dos grupos distintos según la pantalla; los catálogos de Plant 3D estaban en «Sacar texto»;
y GNSS era un grupo de una sola herramienta con casi su mismo nombre. Con las más de 60 herramientas
que traen las fases 14 y 15, cada una habría reinventado el menú.

Aquí vive **el único árbol**: ocho grupos, cada uno con un **identificador estable**, y la
asignación de cada herramienta a uno. La portada, el lateral y los índices de `/documentos/` lo
leen de aquí, y `test_taxonomia.py` impide que una herramienta nueva quede sin grupo.

## El identificador es estable; el título no

`data-recuerda` guarda en el navegador qué grupos dejó abiertos cada persona. Si la clave saliera
del título, **renombrar un grupo borraría lo que cada quien había dejado abierto**. Por eso se
guarda con el `id`, que no cambia aunque el título sí.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Grupo:
    id: str
    titulo: str
    #: Una frase de «para qué sirve»: lo que la persona tiene entre manos cuando lo busca.
    cuando: str
    #: La pantalla a la que lleva el encabezado del grupo, por nombre de URL. Vacío si no tiene.
    seccion: str
    #: Un grupo de una sola herramienta es una anomalía que `test_taxonomia.py` señala, salvo que
    #: se declare aquí: GNSS lo es porque hoy hay un solo tipo de dato de receptor que convertir.
    admite_uno: bool = False
    #: El símbolo del grupo (`static/img/icons.svg`): el que se ve con el lateral reducido.
    icono: str = "icon-todas"


#: Los ocho grupos, **en el orden en que se piensan**: primero lo que se entrega a otro programa,
#: luego la topografía (datos GNSS y vuelos de dron, F20.1), luego el trabajo sobre documentos y, al
#: final, lo que sale del archivo.
GRUPOS: tuple[Grupo, ...] = (
    Grupo(
        "entregar",
        "Entregar a un programa",
        "Cuando el archivo tiene que abrir en un programa concreto.",
        "dashboard:convertir",
        icono="icon-destino",
    ),
    Grupo(
        "gnss",
        "Topografía",
        "Lo que se mide en campo y se posprocesa: receptor, trayectoria y fotos de un vuelo.",
        "documents:vuelos",
        icono="icon-vuelo",
    ),
    Grupo(
        "organizar",
        "Organizar PDF",
        "Cuando sobran, faltan o están desordenadas las hojas.",
        "documents:inicio",
        icono="icon-pdf-organizar",
    ),
    Grupo(
        "convertir",
        "Convertir documentos",
        "Cuando el documento hace falta en otro formato.",
        "documents:inicio",
        icono="icon-pdf-office",
    ),
    Grupo(
        "optimizar",
        "Optimizar y reconocer",
        "Cuando el PDF pesa mucho o no se puede buscar.",
        "documents:inicio",
        icono="icon-pdf-comprimir",
    ),
    Grupo(
        "revisar",
        "Revisar, firmar y proteger",
        "Cuando el documento va a salir de la oficina.",
        "documents:inicio",
        icono="icon-pdf-proteger",
    ),
    Grupo(
        "texto",
        "Texto, tablas y Markdown",
        "Cuando el contenido tiene que salir del archivo.",
        "documents:texto",
        icono="icon-texto-tabla",
    ),
    Grupo(
        "planta",
        "Imagen, video y planta",
        "Catálogos de planta y, más adelante, imágenes y video.",
        "documents:texto",
        icono="icon-catalogo",
    ),
)

POR_ID: dict[str, Grupo] = {g.id: g for g in GRUPOS}


@dataclass(frozen=True)
class Modulo:
    """Un módulo de producto (F21.1, D11): la forma de navegar lo geoespacial.

    Los **grupos conservan sus `id`** (hay pruebas y enlaces guardados que dependen de ellos); el
    módulo es una capa encima: agrupa grupos y, cuando aún no hay con qué llenarlo, se muestra
    **apagado con motivo y alternativa** (regla 4), nunca oculto.
    """

    id: str
    titulo: str
    cuando: str
    icono: str
    #: Los `id` de grupo que viven dentro.
    grupos: tuple[str, ...] = ()
    #: Si no lleva grupos, a dónde va (nombre de URL). Vacío si no tiene pantalla propia.
    enlace: str = ""
    #: Código estable de `apps/jobs/motivos.py` si el módulo aún no existe. Vacío si existe.
    motivo: str = ""
    #: ``True`` para la sección aparte de documentos (etapa 1 de la separación, F21.11).
    aparte: bool = False


#: Los módulos **en el orden del flujo**: archivo bruto → transformar → procesar → ver → mapa →
#: lámina → automatizar. «Topografía» (F20.1) vive dentro de Procesar (posproceso GNSS y vuelos) y
#: «Documentos» es una sección aparte al final, hasta que viva en su propio repositorio.
MODULOS: tuple[Modulo, ...] = (
    Modulo(
        "transformar",
        "Transformar",
        "Cambiar el formato o el sistema de referencia de ráster, nubes y vectores.",
        "icon-convertir",
        grupos=("entregar",),
    ),
    Modulo(
        "procesar",
        "Procesar",
        "Trabajar los datos medidos: topografía, receptor y fotos de un vuelo.",
        "icon-vuelo",
        grupos=("gnss",),
    ),
    Modulo(
        "ver",
        "Ver",
        "Mirar un archivo sobre el mapa antes de entregarlo.",
        "icon-mapa",
        enlace="visor:inicio",
    ),
    Modulo(
        "mapa",
        "Mapa",
        "Planos en PDF de una ortofoto: ortofoto, puntos de control y ubicación.",
        "icon-mapa",
        enlace="mapas:inicio",
    ),
    Modulo(
        "lamina",
        "Lámina",
        "Componer una lámina técnica lista para imprimir.",
        "icon-pdf-organizar",
        motivo="modulo-lamina-pendiente",
    ),
    Modulo(
        "automatizar",
        "Automatizar",
        "Repetir un flujo completo sobre muchos archivos.",
        "icon-historial",
        motivo="modulo-automatizar-pendiente",
    ),
    Modulo(
        "documentos",
        "Documentos",
        "PDF, Office, texto y tablas: herramientas aparte de lo geoespacial.",
        "icon-pdf-office",
        grupos=("organizar", "convertir", "optimizar", "revisar", "texto", "planta"),
        aparte=True,
    ),
)

MODULO_POR_ID: dict[str, Modulo] = {m.id: m for m in MODULOS}

#: El módulo de cada grupo (cada grupo, en exactamente uno).
MODULO_DE_GRUPO: dict[str, str] = {g: m.id for m in MODULOS for g in m.grupos}

#: A qué grupo pertenece cada herramienta de documentos, por su `id` en `herramientas.py`.
DE_DOCUMENTOS: dict[str, str] = {
    "unir": "organizar",
    "organizar": "organizar",
    "dividir": "organizar",
    "tamano": "organizar",
    "comparar": "revisar",
    "imagenes": "convertir",
    "imagenes_lote": "convertir",
    "escanear": "convertir",
    "dxf_lamina": "convertir",
    "a_imagenes": "convertir",
    "extraer_imagenes": "convertir",
    "office": "convertir",
    "a_word": "convertir",
    "comprimir": "optimizar",
    "ocr": "optimizar",
    "pdf_a": "optimizar",
    "reparar": "optimizar",
    "html_a_pdf": "texto",
    "numerar": "revisar",
    "marca": "revisar",
    "proteger": "revisar",
    "redactar": "revisar",
    "formularios": "revisar",
    "firma_visible": "revisar",
    "firmar": "revisar",
    "verificar_firmas": "revisar",
    "metadatos": "revisar",
    "md_excel": "texto",
    "md_csv": "texto",
    "md_word": "texto",
    "md_pdf": "texto",
    "md_epub": "texto",
    "md_html": "texto",
    "md_a_pdf": "texto",
    "a_epub": "texto",
    "telemetria": "gnss",
    "fotos_dron": "gnss",
    "vuelo_dron": "gnss",
    "video": "gnss",
    "portada": "texto",
    "catalogo_excel": "planta",
    "excel_catalogo": "planta",
}

#: Los índices de `/documentos/`: cada uno enseña **un trozo del mismo árbol**, en el mismo orden.
INDICES: dict[str, tuple[str, ...]] = {
    "documentos": ("organizar", "convertir", "optimizar", "revisar"),
    "texto": ("texto", "planta"),
    "vuelos": ("gnss",),
}


def grupo_de_documento(herramienta_id: str) -> str:
    """El grupo de una herramienta de documentos. Una que no esté asignada **levanta**: es mejor
    que la prueba falle a que la herramienta aparezca en un grupo por defecto que nadie eligió."""
    try:
        return DE_DOCUMENTOS[herramienta_id]
    except KeyError as fallo:
        raise KeyError(
            f"La herramienta «{herramienta_id}» no tiene grupo: añádala a `DE_DOCUMENTOS` en "
            "`apps/dashboard/taxonomia.py`."
        ) from fallo


def grupo_de_perfil(perfil) -> str:
    """El grupo de un perfil de destino: GNSS para los de posproceso, entregar para los demás."""
    from apps.formats import catalogo as catalogo_mod

    return "gnss" if catalogo_mod.GNSS in perfil.familias else "entregar"
