"""Los motivos por los que un trabajo no sale, con codigo estable.

## Por que un codigo ademas del mensaje

El mensaje es para la persona y cambia: se reescribe, se traduce, se afina. El codigo es
para el sistema y no cambia nunca -- lo consultan las pruebas, la interfaz para elegir que
ofrecer, y quien lea la bitacora dentro de un ano. Es el mismo criterio que ya usa
`AeroBim/services/api/apps/documents/conversion.py`, y su vocabulario se hereda entero en
vez de inventar otro paralelo.

## Y por que reintentar es `False` por omision

Porque casi nada de lo que falla aqui mejora repitiendolo. Reintentar `sin-clave-ecw` tres
veces es gastar el tiempo de alguien confirmando lo mismo. Solo es reintentable lo que
depende de algo que puede cambiar solo: un archivo que otro programa tenia abierto, un
antivirus que estaba mirando, un obrero que murio.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Motivo:
    codigo: str
    mensaje: str
    sugerencia: str = ""


def _m(codigo: str, mensaje: str, sugerencia: str = "") -> tuple[str, Motivo]:
    return codigo, Motivo(codigo, mensaje, sugerencia)


MOTIVOS: dict[str, Motivo] = dict(
    [
        # --- Falta una herramienta -----------------------------------------
        _m("sin-motor", "Ningún motor sabe hacer esta conversión."),
        _m(
            "motor-no-disponible",
            "El motor existe pero no esta instalado en esta máquina.",
            "Revisa INSTALL.md.",
        ),
        _m(
            "sin-driver-ecw",
            "Esta instalacion de GDAL no trae el controlador ECW.",
            "Se necesita una compilacion de GDAL con la SDK de Hexagon.",
        ),
        _m(
            "sin-driver-mrsid",
            "Esta instalación de GDAL no trae el controlador MrSID.",
            "Se necesita una compilación de GDAL con la SDK de LizardTech.",
        ),
        _m(
            "sin-clave-ecw",
            "El controlador ECW esta, pero escribir exige una clave OEM de Hexagon.",
            "Configura AEROCONVERT_ECW_ENCODE_KEY, o usa COG o JP2.",
        ),
        _m(
            "sin-binario-ecw",
            "AEROCONVERT_ECW_BIN apunta a un archivo que no existe.",
            "Corrige la ruta o deja la variable vacia.",
        ),
        _m(
            "sin-driver-geoparquet",
            "Esta instalación de GDAL no trae el controlador Parquet, que es el que escribe "
            "GeoParquet.",
            "Hace falta un GDAL 3.5 o posterior compilado con Arrow y Parquet. Mientras tanto "
            "sirven GeoPackage y GeoJSON.",
        ),
        _m(
            "sin-driver-flatgeobuf",
            "Esta instalación de GDAL no trae el controlador FlatGeobuf.",
            "Hace falta un GDAL 3.1 o posterior. Mientras tanto sirven GeoPackage y GeoJSON.",
        ),
        _m(
            "sin-driver-pmtiles",
            "Esta instalación de GDAL no trae el controlador PMTiles.",
            "Hace falta un GDAL 3.8 o posterior. Mientras tanto sirven GeoPackage y GeoJSON.",
        ),
        _m(
            "sin-escritura-ogr",
            "El controlador está en esta instalación de GDAL, pero solo sabe leer: no crea "
            "archivos.",
            "Hace falta otra compilación de GDAL que lo escriba. Mientras tanto sirven GeoPackage "
            "y GeoJSON.",
        ),
        _m("sin-conversor", "No hay conversor configurado para este formato."),
        _m(
            "sin-driver-pdal",
            "Esta compilación de PDAL no trae ese controlador.",
            "Los controladores se fijan al compilar. El de QGIS no incluye E57.",
        ),
        _m(
            "formato-propietario",
            "Es un formato cerrado y no hay ningún lector abierto.",
            "Expórtalo desde el programa que lo escribió a un formato de intercambio.",
        ),
        _m(
            "proj-descolocado",
            "GDAL no encuentra su base de datos PROJ.",
            "PROJ_DATA tiene que apuntar a una carpeta con proj.db.",
        ),
        # --- El par no se puede --------------------------------------------
        _m("par-no-soportado", "Ese formato de destino no se puede escribir."),
        _m(
            "crs-destino-fijo",
            "Ese formato se escribe siempre en un sistema fijo y no admite pedirle otro.",
            "Quite el sistema de destino, o use GeoPackage o FlatGeobuf.",
        ),
        _m("extension-no-convertible", "No se convierte esa extensión."),
        _m("formato-no-reconocido", "No se pudo reconocer el formato del archivo."),
        # --- Sistema de referencia -----------------------------------------
        _m(
            "crs-ausente",
            "El archivo no declara sistema de referencia y esta conversión lo necesita.",
            "Declara el EPSG. Adivinarlo es peor que no tenerlo.",
        ),
        _m("crs-invalido", "El código EPSG declarado no existe."),
        _m(
            "crs-en-grados",
            "El destino necesita metros y el origen está en grados. Hay que reproyectar.",
        ),
        _m(
            "crs-distintos",
            "Las imágenes del mosaico no están todas en el mismo sistema de referencia.",
            "Reproyecte cada una al mismo sistema antes de unirlas: unir sin hacerlo las deja "
            "fuera de lugar.",
        ),
        _m(
            "recorte-vacio",
            "El polígono de recorte no toca el archivo: saldría una salida sin datos.",
            "Compruebe que el polígono y el archivo estén en el mismo lugar y que el sistema de "
            "referencia declarado del polígono sea el que es.",
        ),
        # --- Entrada y salida ----------------------------------------------
        _m("origen-no-legible", "No se pudo leer el archivo de origen."),
        _m("origen-bloqueado", "El archivo de origen esta abierto en otro programa."),
        _m(
            "original-modificado",
            "El archivo de origen cambió mientras se convertía; la salida no se entrega.",
            "Vuelva a lanzar el trabajo cuando nada esté escribiendo en el original.",
        ),
        _m("salida-bloqueada", "El archivo de destino esta abierto en otro programa."),
        _m(
            "solo-marcador-en-la-nube",
            "El archivo figura en la carpeta pero su contenido no esta descargado.",
            "Abrelo en el Explorador o marca «Conservar siempre en este dispositivo».",
        ),
        _m("ruta-demasiado-larga", "La ruta pasa del limite practico de Windows."),
        _m("ruta-no-permitida", "La ruta esta fuera de las carpetas permitidas."),
        _m("sin-espacio", "No hay espacio suficiente en el disco de destino."),
        _m("memoria-insuficiente", "El proceso se quedo sin memoria."),
        _m("excede-tope", "El archivo pasa del tope de tamaño de este servidor."),
        # --- Resultado -------------------------------------------------------
        _m("sin-salida", "El motor termino sin escribir ningún archivo."),
        _m("salida-invalida", "El archivo salio, pero no paso la verificacion."),
        _m("error-del-motor", "El motor termino con error."),
        # --- Tiempo y ciclo de vida ------------------------------------------
        _m("sin-avance", "El motor lleva demasiado tiempo sin dar senales."),
        _m("tardo-demasiado", "La conversión agoto su presupuesto de tiempo."),
        _m("cancelado-por-el-usuario", "Se cancelo."),
        _m("interrumpido", "El proceso que lo ejecutaba desaparecio."),
        # --- GNSS ------------------------------------------------------------
        #
        # El convertidor de Trimble sale con código 0 y dice «Success» con un archivo cortado,
        # con basura y hasta vacío. Lo que decide si sirvió es lo que hay en los archivos.
        _m(
            "sin-conversor-trimble",
            "No hay convertidor de Trimble en esta máquina.",
            "Es «Convert To RINEX», de licencia propia. Lo trae Trimble Business Center.",
        ),
        _m(
            "sin-rtklib",
            "No hay RTKLIB (convbin) en esta máquina.",
            "Es de código abierto. En Ubuntu: sudo apt install rtklib, "
            "o AEROCONVERT_RTKLIB_CONVBIN.",
        ),
        _m(
            "sin-rnx2rtkp",
            "No hay RTKLIB (rnx2rtkp) en esta máquina, que es lo que corrige la trayectoria.",
            "Es de código abierto. En Ubuntu: sudo apt install rtklib, "
            "o AEROCONVERT_RTKLIB_RNX2RTKP. Mientras tanto sirve la trayectoria que exportó "
            "Trimble Business Center.",
        ),
        _m(
            "sin-wine",
            "El convertidor de Trimble es de Windows y aquí no hay Wine para correrlo.",
            "sudo apt install wine, y un prefijo propio en AEROCONVERT_WINEPREFIX.",
        ),
        _m(
            "crudo-incompleto",
            "El archivo del receptor está cortado: termina a mitad de un bloque.",
            "Cópielo otra vez desde el receptor. Convertirlo así daría un RINEX más corto "
            "sin avisar de nada.",
        ),
        _m(
            "rinex-invalido",
            "El convertidor escribió algo que no es un RINEX que se pueda leer.",
        ),
        _m(
            "rinex-sin-epocas",
            "El RINEX salió sin una sola época de observación.",
            "Suele ser un archivo que no es de un receptor, o uno vacío por dentro.",
        ),
        # --- Alturas (F15.2) --------------------------------------------------
        #
        # La referencia vertical, como el CRS, no se adivina: el modelo de geoide se declara.
        _m(
            "geoide-no-declarado",
            "No se declaró el modelo de geoide, y sin él una altura ortométrica no se puede "
            "pasar a elipsoidal ni al revés.",
            "Declare cuál usó quien midió (EGM2008, EGM96…). No hay uno por omisión: la diferencia "
            "entre modelos pasa de un metro en algunos lugares.",
        ),
        _m(
            "geoide-desconocido",
            "Ese modelo de geoide no está en el catálogo de AeroConvert.",
            "Los modelos que se saben usar son EGM2008 y EGM96.",
        ),
        _m(
            "sin-grilla-geoide",
            "No hay en esta máquina la grilla del modelo de geoide pedido.",
            "Ponga la grilla de PROJ (us_nga_egm08_25.tif o us_nga_egm96_15.tif) en una carpeta y "
            "AEROCONVERT_PROJ_GRILLAS en el .env. Mientras tanto, exporte la altura elipsoidal "
            "desde el programa que la calculó.",
        ),
        _m(
            "altura-ausente",
            "La posición no trae altura que convertir.",
        ),
        _m(
            "fuera-de-la-grilla",
            "La posición cae fuera de la cobertura de la grilla del geoide.",
            "Compruebe que las coordenadas y su sistema de referencia son los correctos.",
        ),  # --- Documentos ------------------------------------------------------
        #
        # Las herramientas de PDF pasan por la cola desde la fase 9 y traen sus propios
        # motivos. Los tres de «sin-» son **la herramienta de fuera que falta**, con el mismo
        # trato que el resto de la casa: se dice cuál y no se esconde el botón.
        _m("documento-invalido", "El documento no se pudo abrir o no es lo que dice ser."),
        _m("contrasena-incorrecta", "La contraseña no abre el documento."),
        _m(
            "falta-la-contrasena",
            "La contraseña ya no está: por seguridad no se guarda, y hay que volver a escribirla.",
        ),
        _m(
            "demasiadas-paginas",
            "El documento pasa del tope de páginas de esta herramienta.",
            "Pártalo antes con «Dividir PDF».",
        ),
        _m("sin-office", "Esta máquina no tiene Office, que es lo que hace esta conversión."),
        _m("sin-access", "Esta máquina no tiene el motor de Access que abre los catálogos."),
        _m(
            "sin-plantillas",
            "Este servidor no tiene las plantillas de portada de la empresa.",
            "Copie las dos plantillas Word a una carpeta y ponga su ruta en "
            "AEROCONVERT_PLANTILLAS_JEJ.",
        ),
        _m(
            "sin-ffmpeg",
            "Esta máquina no tiene FFmpeg (o le falta ffprobe), que es lo que trabaja el video.",
            "sudo despliegue/instalar_faltantes.sh",
        ),
        _m(
            "sin-ghostscript",
            "Esta máquina no tiene Ghostscript, que es lo que escribe el PDF/A.",
            "sudo despliegue/instalar_faltantes.sh (en Windows lo trae QGIS).",
        ),
        _m(
            "sin-tesseract",
            "Esta máquina no tiene Tesseract, que es lo que reconoce el texto.",
            "sudo apt install tesseract-ocr tesseract-ocr-spa",
        ),
        # --- Ver en el mapa (F19) --------------------------------------------------------------
        #
        # «No se dibuja» es **una negativa con motivo**, no un error: el archivo existe y es
        # legible, pero ponerlo sobre un mapa sin saber dónde está sería inventarlo (regla 3).
        _m(
            "sin-gdal",
            "Esta máquina no tiene GDAL, que es lo que corta la imagen en teselas.",
            "Instale GDAL (QGIS lo trae) y apunte AEROCONVERT_GDAL_BIN a su carpeta bin.",
        ),
        _m(
            "capa-sin-crs",
            "El archivo no declara un sistema de referencia que lo ubique en la Tierra, así que "
            "no se dibuja sobre el mapa.",
            "Si conoce el sistema, declárelo al convertirlo. Adivinarlo es peor que no tenerlo.",
        ),
        _m(
            "capa-sin-georreferencia",
            "El archivo no trae su matriz de transformación: es una imagen, no una capa.",
            "Georreferéncielo en QGIS o con el programa que lo hizo y vuelva a abrirlo.",
        ),
        _m(
            "capa-fuera-del-mapa",
            "La capa queda fuera de lo que Web Mercator puede dibujar (pasa de los 85,05° de "
            "latitud o cruza el antimeridiano).",
            "La ficha del archivo en «Convertir» la sitúa sobre una retícula de coordenadas.",
        ),
        _m("tesela-fuera-de-la-cuadricula", "Esa tesela no existe o no tiene más detalle."),
        _m(
            "cache-no-disponible",
            "La caché de teselas no se pudo leer o escribir.",
            "Avise a quien administra el equipo para que revise el disco.",
        ),
        _m("coordenadas-no-validas", "La longitud o la latitud están fuera de rango."),
        # --- Terreno (F19.4) ------------------------------------------------------------------
        _m(
            "sin-gdaldem",
            "A este GDAL le falta gdaldem, que es lo que calcula el sombreado y los colores por "
            "cota.",
            "Complete la instalación de GDAL (QGIS trae gdaldem). La imagen en grises, la cota "
            "bajo el cursor y el perfil siguen disponibles.",
        ),
        _m(
            "capa-no-es-dem",
            "Este archivo no es un modelo de elevación (una sola banda entera o flotante), así que "
            "no tiene sombreado, cota ni perfil.",
            "Para ver una ortofoto use la imagen normal.",
        ),
        _m("parametros-no-validos", "Un parámetro de la petición está fuera de rango."),
        # --- Varias capas y mapa base propio (F19.3 y F19.5) ---------------
        _m(
            "vuelo-sin-crs",
            "Este vuelo no declara el sistema de coordenadas de sus puntos, así que no se dibuja "
            "sobre el mapa: ubicarlo con uno supuesto sería inventar dónde voló.",
            "Vuelva a correr «Procesamiento de trayectoria» declarando el sistema, o "
            "midiéndolo con las posiciones de Trimble.",
        ),
        _m(
            "vuelo-sin-trayectoria",
            "Este vuelo no trae recorrido (con posiciones RTK de las fotos no hay trayectoria): "
            "unir las fotos en orden sería inventar uno.",
            "Se ven los puntos de las fotos.",
        ),
        _m(
            "vuelo-sin-puntos-de-control",
            "Este vuelo no trae puntos de control.",
            "Los puntos de control se muestran cuando el vuelo los incluye.",
        ),
        _m(
            "vuelo-sin-fotos-con-posicion",
            "Ninguna foto de este vuelo tiene posición, así que no hay puntos que dibujar.",
            "Revise las posiciones de Trimble y los disparos del vuelo.",
        ),
        _m(
            "vuelo-no-encontrado",
            "Ese vuelo ya no está, o no es suyo.",
            "Elija uno de los vuelos terminados de su lista.",
        ),
        _m(
            "vuelo-ilegible",
            "El resultado de este vuelo no trae datos para el mapa.",
            "Vuelva a correr «Procesamiento de trayectoria».",
        ),
        _m(
            "mapa-base-no-valido",
            "Este mapa base no se puede usar: no está donde dice, está fuera de las carpetas "
            "permitidas o no es un GeoTIFF o COG.",
            "Quien administra el equipo lo corrige en AEROCONVERT_VISOR_MAPA_BASE. Mientras tanto "
            "el fondo es la retícula de coordenadas.",
        ),
        _m(
            "sin-clave-ia",
            "Preguntar fuera está apagado: falta la clave de la API.",
            "Tino contesta lo que esta máquina sabe. Quien administra el equipo pone "
            "AEROCONVERT_TINO_API_KEY en el .env del servidor.",
        ),
        _m(
            "ia-apagada",
            "Preguntar fuera está apagado: Tino no está encendido o no se dijo a quién preguntar.",
            "Tino contesta lo que esta máquina sabe. Se enciende con AEROCONVERT_TINO_VISIBLE.",
        ),
        _m(
            "ia-sin-pregunta",
            "No queda nada que preguntar: lo que usted escribió eran rutas, nombres o "
            "coordenadas, y eso no sale de este equipo.",
            "Escriba la pregunta sin ellos, por ejemplo «¿qué sistema de referencia usa Chile?».",
        ),
        _m(
            "ia-limite",
            "Ya hizo las consultas que se permiten por minuto o por día.",
            "Espere un minuto. Mientras tanto Tino sigue contestando lo que esta máquina sabe.",
        ),
        # --- Módulos de producto que aún no existen (F21.1) -----------------
        _m(
            "modulo-mapa-pendiente",
            "El módulo Mapa (capas y simbología) aún no está construido.",
            "Mientras tanto, mire el archivo en Ver, o entregue la capa a QGIS desde Transformar.",
        ),
        _m(
            "modulo-lamina-pendiente",
            "El módulo Lámina (láminas técnicas de mapa) aún no está construido.",
            "Mientras tanto, exporte la capa y componga la lámina en QGIS.",
        ),
        _m(
            "modulo-automatizar-pendiente",
            "El módulo Automatizar (flujos repetidos sobre muchos archivos) aún no existe.",
            "Mientras tanto, repita la conversión desde Transformar con un preajuste guardado.",
        ),
        _m(
            "ia-no-disponible",
            "El servicio de fuera no contestó (clave rechazada, límite de uso, caída o plazo).",
            "Tino contesta con lo que esta máquina sabe. Pruebe más tarde, o que quien "
            "administra corra «manage.py tino_probar».",
        ),
    ]
)


#: **Terminó bien, pero sin archivo, o con algo que decir.** No son fallos y no van en
#: `MOTIVOS`: el trabajo queda `HECHO`, y esto dice por qué no hay descarga o qué hay que
#: leer antes de usarla.
#:
#: Existen porque la cola suponía que «hecho» es «hay un archivo», y tres herramientas de
#: documentos contestan con otra cosa legítima. Comprimir un PDF que ya venía comprimido lo
#: engordaría, y entregar eso sería la peor respuesta; un escaneo no tiene texto que sacar;
#: y un catálogo puede escribirse con filas que no cuadraban.
DESENLACES: dict[str, Motivo] = dict(
    [
        _m(
            "no-valio-la-pena",
            "Ya estaba comprimido: comprimirlo otra vez lo habría hecho más grande, así que "
            "no se ha tocado.",
        ),
        _m(
            "sin-texto-que-sacar",
            "El PDF no tiene texto: es un escaneo, una imagen de un texto.",
            "Pásele antes por «Reconocer texto (OCR)».",
        ),
        _m(
            "sin-imagenes",
            "El PDF no lleva ninguna imagen incrustada que valga la pena sacar.",
            "Si lo que quiere es cada página como imagen, use «PDF a imágenes».",
        ),
        _m(
            "nada-que-redactar",
            "Ningún texto de la lista aparece en el documento, y no se pidió ningún área: no hay "
            "nada que tachar.",
            "Compruebe la ortografía, o que el PDF tenga texto y no sea un escaneo.",
        ),
        _m(
            "sin-diferencias",
            "Los dos PDF se ven iguales: no hay ninguna página que difiera.",
            "Si esperaba cambios, compruebe que son las dos versiones que quería comparar.",
        ),
        _m("con-avisos", "Hecho, con avisos que conviene leer antes de usarlo."),
    ]
)

#: Lo unico que mejora repitiendolo. Es una lista explicita, no una regla: que un motivo
#: nuevo NO sea reintentable por omision es la decision correcta.
REINTENTABLES: frozenset[str] = frozenset(
    {"origen-bloqueado", "salida-bloqueada", "sin-avance", "tardo-demasiado", "interrumpido"}
)


def es_reintentable(codigo: str) -> bool:
    return codigo in REINTENTABLES


def mensaje(codigo: str) -> str:
    motivo = MOTIVOS.get(codigo)
    return motivo.mensaje if motivo else codigo
