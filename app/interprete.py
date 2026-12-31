"""
ALZE — interpretación de las fotos de reporte.

Lee una imagen guardada por el receptor (B4) y la convierte en capa cruda.
No inventa nada: lo que no se lee con certeza se queda en null y se marca.

Diseño:
  * La foto se prepara antes de mandarla (rotación EXIF, recorte del papel,
    contraste y escala). Sube el acierto y baja el costo: una foto recortada
    pesa menos que la original con mesa y piso incluidos.
  * Antes de leer, una REVISIÓN barata con la foto reducida: ¿es la hoja de
    reporte? ¿hacia dónde quedó el título? Al grupo llegan jergas, cajas y
    pantallas (321 de 540 fotos de octubre no eran hojas), y una hoja de lado
    se lee mal: la del 18-oct salió fechada en febrero por venir girada.
  * El encabezado también se lee dos veces, y la fecha se carea contra el
    día en que llegó la foto: una fecha mal leída manda el reporte a otra
    semana sin que nadie lo note.
  * Se interpreta BLOQUE POR BLOQUE, no toda la hoja de una vez, para que el
    modelo se concentre en menos celdas a la vez.
  * Con doble lectura activada, se interpreta dos veces por separado y se
    comparan: donde no coinciden, el valor queda en null y se marca la celda.
    Es más caro y mucho más confiable.
  * El cliente del modelo se recibe por parámetro para poder probar todo el
    camino sin gastar en llamadas reales.
"""
import base64
import json
import os
import re
import time
import unicodedata
from datetime import date, datetime, timedelta, timezone

import psycopg
from psycopg.rows import dict_row

DSN = os.environ.get("AVICOLA_DB_DSN") or next(
    l.split("=", 1)[1].strip() for l in open("/opt/avicola/.env", encoding="utf-8")
    if l.startswith("AVICOLA_DB_DSN="))

LADO_MAX = 2576          # el máximo que aprovecha la visión de alta resolución
LADO_REVISION = 1024     # para decir «es la hoja y está de lado» sobran píxeles
REINTENTOS = 3
DIR_CANONICAS = "/opt/avicola/datos/imagenes/canonicas"

# El cliente de sesión vive dentro del proyecto: no se instaló nada en el
# sistema, así que Odoo y el resto de la máquina quedan intactos.
HOME_CLIENTE = "/opt/avicola"
NODE_BIN = "/opt/avicola/node/bin/node"
BIN_CLAUDE = "/opt/avicola/herramientas/node_modules/.bin/claude"
CARPETA_TRABAJO = "/opt/avicola/datos/imagenes/trabajo"


# ===================================================================== base
def _cx():
    return psycopg.connect(DSN, row_factory=dict_row, autocommit=True)


def config(cx, clave, defecto=None):
    r = cx.execute("SELECT COALESCE(valor,valor_default) v FROM app.configuracion "
                   "WHERE clave=%s", (clave,)).fetchone()
    return r["v"] if r and r["v"] is not None else defecto


def opciones_de_cache(cx):
    """
    (¿usar caché?, (precio de escritura, precio de lectura)) desde Configuración (F30). Sólo el valor «true» la
    enciende: sin el parámetro, o con cualquier otro valor, se lee como antes de F30, sin caché.
    """
    cache = str(config(cx, "modelo.cache_prompt", "false") or "").strip().lower() == "true"
    return cache, (config(cx, "modelo.precio_cache_escritura_usd_m"), config(cx, "modelo.precio_cache_lectura_usd_m"))


def solo_suscripcion():
    """
    ¿Está puesto el candado de costo? Mientras lo esté, el sistema NO puede
    usar una llave de API aunque alguien la configure.

    Si la base no responde, se asume que SÍ está puesto: ante la duda, no se
    gasta. Un candado que se abre solo cuando algo falla no es un candado.
    """
    try:
        with _cx() as cx:
            return config(cx, "modelo.solo_suscripcion", "true") != "false"
    except Exception:
        return True


# ============================================================== preparación
def preparar_imagen(ruta: str, lado_max: int = LADO_MAX, recortar: bool = True) -> tuple[bytes, dict]:
    """
    Endereza, recorta y ajusta la foto antes de mandarla a leer.

    La lógica vive en `preparacion.py` porque no toca la base ni la
    configuración: así se puede probar contra fotos reales sin levantar nada
    y sin gastar plan, que es como se encontró que el giro iba al revés.
    """
    try:
        import preparacion
        return preparacion.preparar(ruta, lado_max=lado_max, recortar=recortar)
    except ImportError:
        return open(ruta, "rb").read(), {"preparada": False,
                                         "motivo": "falta el módulo de preparación"}


def tipo_imagen(datos: bytes) -> str:
    """Si la preparación falló se manda el original, y no siempre es JPEG."""
    if datos[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if datos[:4] == b"RIFF" and datos[8:12] == b"WEBP":
        return "image/webp"
    return "image/jpeg"


# ================================================================= esquemas
def _celdas(campos):
    return {"type": "array", "items": {"type": "object", "additionalProperties": False,
            "properties": {c: {"type": ["string", "null"]} for c in campos},
            "required": campos}}


ESQUEMA_ENCABEZADO = {
    "type": "object", "additionalProperties": False,
    "properties": {
        "seccion": {"type": ["string", "null"],
                    "description": "Código de la unidad: S01..S11, CC o CA"},
        "fecha": {"type": ["string", "null"], "description": "AAAA-MM-DD"},
        "encargado": {"type": ["string", "null"]},
        "supervisor": {"type": ["string", "null"]},
        "chofer": {"type": ["string", "null"]},
        "observaciones": {"type": ["string", "null"]},
        "legible": {"type": "boolean"},
        "confianza": {"type": "number"},
    },
    "required": ["seccion", "fecha", "encargado", "supervisor", "chofer",
                 "observaciones", "legible", "confianza"],
}

CAMPOS = {
    "produccion": ["caseta", "blanco_cajas", "blanco_restos", "roto1_cajas", "roto1_restos",
                   "roto2_cajas", "roto2_restos", "manchado_cajas", "manchado_restos",
                   "fragil1_cajas", "fragil1_restos", "fragil2_cajas", "fragil2_restos",
                   "yema_cajas", "yema_restos", "b1_cajas", "b1_restos",
                   "extra_cajas", "extra_restos", "total_cajas", "total_restos", "pct_prod"],
    "existencia": ["caseta", "edad", "ex_inicial", "entradas", "mortalidad",
                   "salidas", "ex_final", "pct_mor"],
    "alimento": ["caseta", "ex_inicial", "entrada", "consumo", "ex_final",
                 "tipo_alimento", "tinta", "es_silo"],
    "envases": ["envase", "ex_inicial", "recibido", "consumo", "ex_final"],
}

CONTEXTO = """Eres un capturista experto del formato «REPORTE DE PRODUCCIÓN DIARIA EN
GRANJAS» de Unión Agropecuaria ALZE. Transcribes lo que ves, sin interpretar ni corregir.

Reglas que no se rompen:
- Transcribe LITERAL. Si una celda dice «3+67», escribe «3+67», no lo conviertas.
- Si una celda está vacía o tachada, devuelve null: en este formato, vacío es cero.
- Si la celda SÍ tiene algo escrito pero NO lo alcanzas a leer con certeza, devuelve
  «?» (sólo el signo de interrogación). Nunca adivines: un «?» vale más que un
  número inventado. Y nunca pongas null donde hay tinta: eso sería decir «cero».
- El renglón de totales se transcribe con la etiqueta «TOTAL».
- Las casetas pueden traer decimal (1.1, 4.1). Consérvalo tal cual: son dos
  parvadas en la misma caseta física.
- Un renglón de alimento con balance propio y cero aves es un SILO, no una
  caseta: marca es_silo = «si». Suele venir escrito en tinta roja.
- La columna «BLANCO» significa huevo bueno, no huevo de color blanco.
- No sumes, no calcules, no completes. Solo lee.

Sobre la imagen: ya viene recortada y, salvo en la revisión inicial, enderezada.
**Léela directamente.** No tienes herramientas y no las necesitas. Si algo no se
alcanza a leer, esa celda va en «?» y se acabó — es una respuesta correcta, no
una falla."""

# Las pistas vienen de app.configuracion (lectura.pistas): lo que Control de Producción ve
# repetirse al carear las lecturas contra su Excel (13-nov-2026: 57 leído 52, restos en la
# columna de cajas). Se cargan al interpretar y viajan en las instrucciones del modelo.
PISTAS = ""


def sistema():
    """Las instrucciones del modelo: el CONTEXTO fijo más las pistas de Configuración."""
    if not PISTAS.strip():
        return CONTEXTO
    return (CONTEXTO + "\n\nPistas de Control de Producción (vienen de carear lecturas contra "
            "su Excel; obedécelas):\n" + PISTAS.strip())


# La revisión NO menciona los bloques por nombre en mayúsculas a propósito: los
# clientes de prueba reconocen el bloque pedido por esas palabras.
ESQUEMA_REVISION = {
    "type": "object", "additionalProperties": False,
    "properties": {
        "es_reporte": {"type": "boolean",
                       "description": "true sólo si la foto es el formato impreso de reporte "
                                      "diario de granja, lleno a mano"},
        "arriba": {"type": "string", "enum": ["arriba", "derecha", "abajo", "izquierda"],
                   "description": "Hacia qué lado de la foto queda el título impreso del formato"},
        "que_es": {"type": "string", "description": "En pocas palabras, qué se ve en la foto"},
    },
    "required": ["es_reporte", "arriba", "que_es"],
}

INSTRUCCION_REVISION = (
    "Revisa la foto antes de leerla. Di si es el formato impreso «Reporte de producción "
    "diaria en granjas» de Unión Agropecuaria ALZE, lleno a mano. Una foto de otra cosa "
    "—una jerga, una caja, una pantalla, otro papel, una persona— NO lo es, aunque venga "
    "del mismo grupo. Di también hacia qué lado de la foto queda el título impreso «UNION "
    "AGROPECUARIA ALZE»: arriba si se lee derecho, derecha o izquierda si la hoja está de "
    "lado, abajo si está de cabeza. No transcribas nada más.")

INSTRUCCION = {
    "produccion": "Transcribe el bloque de PRODUCCIÓN: un renglón por caseta, con cajas y "
                  "restos de cada tipo de huevo. Incluye el renglón TOTAL. En el lado derecho "
                  "(YEMA, B1, EXTRA, TOTAL y %) los números suelen quedar un poco más arriba o "
                  "más abajo que la raya de su renglón: alinéalos por orden, la "
                  "primera línea escrita de ese lado es la de la primera caseta escrita a la "
                  "izquierda, la segunda la de la segunda, y así. Sólo si de plano no puedes "
                  "decidir a qué renglón va un número, pon «?» en esa celda.",
    "existencia": "Transcribe el bloque de EXISTENCIA DE AVES. La edad viene como semana.día "
                  "(por ejemplo 76.6 = semana 76, día 6): transcríbela tal cual.",
    "alimento": "Transcribe el bloque de ALIMENTO. Marca es_silo = «si» en los renglones que "
                "tienen balance de alimento y cero aves. En tinta escribe «roja» o «negra»; si el "
                "renglón está en otro color (azul, por ejemplo), deja tinta en null.",
    "envases": "Transcribe el bloque de ENVASE: cajas, separadores, conos, cintas y tarimas. "
               "Se registran en fracciones (2 1/4): transcríbelas literales.",
}


def _hay_suscripcion():
    """Las dos formas de tener sesión de suscripción, sin preferir ninguna."""
    base = os.environ.get("ANTHROPIC_CONFIG_DIR") or os.path.expanduser("~/.config/anthropic")
    try:
        perfiles = sorted(f[:-5] for f in os.listdir(os.path.join(base, "credentials"))
                          if f.endswith(".json"))
    except OSError:
        perfiles = []
    if perfiles:
        return True, f"perfil en disco ({', '.join(perfiles)})"
    if sesion_del_cliente():
        return True, "sesión del cliente de la máquina"
    return False, None


def credenciales(cfg=None):
    """
    ¿Con qué se va a hablar con el modelo? Devuelve (hay, fuente, nota).

    Primero se averigua qué hay; después se decide. El orden importa: con el
    candado de costo puesto, la suscripción gana SIEMPRE, aunque haya llave.
    """
    candado = solo_suscripcion()
    llave = (cfg or {}).get("api_key") if cfg else None
    del_ambiente = os.environ.get("ANTHROPIC_API_KEY")
    hay_llave = bool(llave or del_ambiente)
    hay_sus, como = _hay_suscripcion()

    if candado:
        if hay_sus:
            aviso = (" Hay una llave de API configurada, pero el candado de costo la está "
                     "ignorando." if hay_llave else "")
            return True, "suscripcion", (
                f"Corriendo sobre la suscripción ({como}): consume el límite del plan, "
                f"sin factura nueva.{aviso}")
        if hay_llave:
            return False, None, (
                "Hay una llave de API configurada, pero el candado de costo la ignora y "
                "todavía no hay sesión de la suscripción. Inicia sesión en el servidor, o "
                "quita el candado en Configuración si de verdad quieres facturar por uso.")
        return False, None, (
            "No hay ninguna credencial. Inicia sesión en el servidor para usar la "
            "suscripción, que no genera factura nueva.")

    # Sin candado se respeta el orden del SDK: la llave gana sobre el perfil.
    if llave:
        return True, "llave", ("Llave de API configurada en el sistema: "
                               "el consumo se factura por uso.")
    if del_ambiente:
        return True, "llave_ambiente", ("Llave de API tomada del ambiente del servicio: "
                                        "el consumo se factura por uso.")
    if hay_sus:
        return True, "suscripcion", (f"Corriendo sobre la suscripción ({como}): "
                                     "consume el límite del plan, sin factura nueva.")
    return False, None, ("No hay ninguna credencial. Se puede iniciar sesión en el servidor "
                         "para usar la suscripción, o configurar una llave de API.")


def sesion_del_cliente():
    """
    ¿Alguien inició sesión en el cliente de la máquina? Se busca el archivo de
    credenciales que deja al entrar. Sin él, el cliente no puede leer nada.
    """
    if not os.path.isfile(BIN_CLAUDE):
        return False
    for nombre in (".claude/.credentials.json", ".claude/credentials.json"):
        if os.path.isfile(os.path.join(HOME_CLIENTE, nombre)):
            return True
    return False


# ============================================================ cliente modelo
def _esquema_api(e):
    """
    La API de mensajes rechaza un esquema con más de unos 20 campos de tipo unión
    («string|null»): «Schemas contains too many parameters with union types». El bloque de
    producción trae 22. Las celdas se piden como string y la vacía viaja como «», que
    `_sin_vacios` vuelve null: el resto del flujo ve exactamente lo mismo que con el cliente
    de la máquina. Medido el 25-nov-2026: con el esquema original la API contestaba 400 en
    todas las hojas, así que el modo facturado nunca había leído una.
    """
    if isinstance(e, dict):
        if e.get("type") == ["string", "null"]:
            e = {**e, "type": "string"}
        return {k: _esquema_api(v) for k, v in e.items()}
    if isinstance(e, list):
        return [_esquema_api(x) for x in e]
    return e


def _sin_vacios(d):
    """«» → null en cada celda de cada renglón (y en el encabezado, que es un solo objeto)."""
    if isinstance(d, dict):
        return {k: (None if v == "" else _sin_vacios(v)) for k, v in d.items()}
    if isinstance(d, list):
        return [_sin_vacios(x) for x in d]
    return d


class ClienteAnthropic:
    """Envoltura mínima sobre el SDK. Se puede sustituir en las pruebas."""

    fuente = "llave"

    def __init__(self, api_key=None, modelo="claude-opus-5", esfuerzo="high",
                 max_tokens=32000, precios=(4.0, 20.0), cache=False, precios_cache=None):
        # Segunda barrera, a proposito. La primera es que `interpretar` no lo
        # elige; esta impide construirlo aunque alguien lo llame directo.
        if solo_suscripcion():
            raise RuntimeError(
                "El candado de costo está puesto: este cliente factura por uso y no se "
                "puede usar. Se quita en Configuración → Interpretación "
                "(modelo.solo_suscripcion).")
        import anthropic
        self.cliente = anthropic.Anthropic(api_key=api_key) if api_key else anthropic.Anthropic()
        self.modelo = modelo
        self.esfuerzo = esfuerzo
        self.max_tokens = int(max_tokens or 32000)
        # (entrada, salida) en USD por millón de fichas: vienen de Configuración, no del código.
        self.precios = tuple(float(x) for x in precios)
        # Caché de prompt (F30, 30-dic-2026): de las 11 llamadas de una hoja, 10 mandan la MISMA foto con las mismas
        # instrucciones de sistema; sin caché cada una la pagaba completa. Con la caché la primera la escribe y las
        # demás la leen a una fracción del precio. No cambia lo que lee el modelo: reutiliza el cálculo de un prefijo
        # idéntico, y cada respuesta se sigue generando por separado, así que las dos lecturas siguen siendo
        # independientes para el careo. (escritura, lectura) en USD por millón vienen de Configuración; si faltan, se
        # supone lo más caro de la tabla de la API (1.25 y 0.1 veces la entrada) para no contar de menos.
        self.cache = bool(cache)
        if precios_cache and all(x not in (None, "") for x in precios_cache):
            self.precios_cache = tuple(float(x) for x in precios_cache)
        else:
            self.precios_cache = (self.precios[0] * 1.25, self.precios[0] * 0.1)

    def leer(self, imagen: bytes, instruccion: str, esquema: dict) -> tuple[dict, dict]:
        # En flujo (stream) a propósito: con un tope de 32 000 fichas el SDK se niega a mandar
        # la petición sin flujo («Streaming is required for operations that may take longer
        # than 10 minutes»; la foto 4299 lo demostró el 26-nov-2026). La respuesta completa se
        # arma igual al final.
        foto = {"type": "image", "source": {"type": "base64", "media_type": tipo_imagen(imagen),
                                            "data": base64.b64encode(imagen).decode()}}
        if self.cache:
            # La marca va en la foto: el prefijo que se repite es sistema + foto; la instrucción de cada bloque va
            # después y no entra.
            foto["cache_control"] = {"type": "ephemeral"}
        with self.cliente.messages.stream(
            model=self.modelo,
            max_tokens=self.max_tokens,
            thinking={"type": "adaptive"},
            output_config={"effort": self.esfuerzo,
                           "format": {"type": "json_schema", "schema": _esquema_api(esquema)}},
            system=sistema(),
            messages=[{"role": "user", "content": [foto, {"type": "text", "text": instruccion}]}]) as flujo:
            r = flujo.get_final_message()
        # `input_tokens` es sólo lo que NO salió de la caché; lo escrito y lo leído vienen aparte y se cobran a otro
        # precio (_cerrar). Se agregan sólo si hubo, para que una lectura sin caché se vea igual que antes.
        uso = {"entrada": r.usage.input_tokens, "salida": r.usage.output_tokens}
        for campo, llave in (("cache_creation_input_tokens", "cache_escritura"),
                             ("cache_read_input_tokens", "cache_lectura")):
            n = getattr(r.usage, campo, 0) or 0
            if n:
                uso[llave] = n
        # Con el pensamiento adaptativo las fichas de pensar cuentan dentro del tope: una hoja
        # difícil se cortaba a media respuesta y llegaba como JSON roto. Mejor un error con nombre.
        if r.stop_reason == "max_tokens":
            raise RuntimeError(f"La respuesta se cortó por el tope de fichas ({self.max_tokens}); "
                               "súbelo en Configuración → Interpretación (modelo.max_tokens).")
        if r.stop_reason == "refusal":
            raise RuntimeError("El modelo se negó a leer la foto (refusal).")
        # claude-opus-5-6 (lector desde el 30-dic-2026) puede terminar sin ajustar la respuesta al esquema. Esa
        # respuesta se descarta y se vuelve a pedir: _con_reintento lo trata como temporal. En la medición de ese
        # día (cuatro corridas de 107 hojas con ese modelo) no pasó ni una vez; lo dice la documentación del modelo.
        if r.stop_reason == "schema_enforcement_failed":
            raise RuntimeError("schema_enforcement_failed: la respuesta no se ajustó al esquema; se vuelve a pedir")
        texto = next((b.text for b in r.content if b.type == "text"), "{}")
        return _sin_vacios(json.loads(texto)), uso


class ClienteDemostracion:
    """
    Devuelve una lectura inventada, con la forma exacta que devolvería el
    modelo. Sirve para recorrer el flujo completo sin llave y sin gastar.

    Se marca como simulado y `guardar` lo rechaza: meter datos inventados en
    la base sería peor que no poder probar.
    """

    simulado = True

    def leer(self, imagen, instruccion, esquema):
        uso = {"entrada": 0, "salida": 0}
        if instruccion == INSTRUCCION_REVISION:
            return {"es_reporte": True, "arriba": "arriba",
                    "que_es": "lectura simulada"}, uso
        if "encabezado" in instruccion:
            return {"seccion": "S03", "fecha": "2026-08-05",
                    "encargado": "(demostración)", "supervisor": "(demostración)",
                    "chofer": "(demostración)", "observaciones": "lectura simulada",
                    "legible": True, "confianza": 0.5}, uso
        bloque = next(b for b, marca in (
            ("produccion", "PRODUCCIÓN"), ("existencia", "EXISTENCIA"),
            ("alimento", "ALIMENTO"), ("envases", "ENVASE")) if marca in instruccion)
        campos = CAMPOS[bloque]
        fila = {c: None for c in campos}
        fila[campos[0]] = "1"
        if bloque == "produccion":
            fila.update({"blanco_cajas": "17", "blanco_restos": "9",
                         "total_cajas": "18", "total_restos": "3+67"})
        elif bloque == "existencia":
            fila.update({"edad": "76.6", "ex_inicial": "7500", "mortalidad": "4",
                         "ex_final": "7496"})
        elif bloque == "alimento":
            fila.update({"ex_inicial": "1200", "consumo": "820", "ex_final": "380",
                         "es_silo": "no"})
        else:
            fila.update({"envase": "CAJA", "ex_inicial": "40", "consumo": "18",
                         "ex_final": "22"})
        return {"filas": [fila]}, uso


class ClienteClaudeCode:
    """
    Habla con el modelo a través del cliente de Claude Code instalado en la
    máquina, usando la sesión de la suscripción.

    Es el camino que se acordó desde la propuesta: **no usa llave de API y por
    tanto no genera factura nueva**; consume el límite del plan. A cambio, si
    ese límite se agota la lectura se detiene hasta que la ventana reinicie —
    y eso el sistema lo reporta, no lo esconde.

    La imagen va DENTRO del mensaje y el cliente corre SIN NINGUNA herramienta.
    Antes se le dejaba la foto en disco y se le permitía leerla: el cliente
    cargaba la definición de todas sus herramientas y daba una vuelta extra
    sólo para abrir el archivo. Medido el 30-oct-2026 con la misma hoja y el
    mismo encabezado: 39 mil tokens y 3 turnos así, contra 2.9 mil y 2 turnos
    con la foto en el mensaje. Y un modelo que transcribe hojas de granja no
    tiene por qué poder tocar la base ni el disco: ahora ni siquiera lo ve.
    """

    simulado = False
    fuente = "suscripcion"

    def __init__(self, binario=None, node_bin=None, home=None, modelo=None,
                 timeout=420, carpeta=None):
        self.binario = binario or BIN_CLAUDE
        self.node_bin = node_bin or NODE_BIN
        self.home = home or HOME_CLIENTE
        self.modelo = modelo
        self.timeout = timeout
        self.carpeta = carpeta or CARPETA_TRABAJO

    def _entorno(self):
        entorno = dict(os.environ)
        entorno["HOME"] = self.home
        entorno["PATH"] = f"{os.path.dirname(self.node_bin)}:{entorno.get('PATH', '')}"
        # Si hubiera una llave suelta en el ambiente, el cliente la usaria y
        # empezaria a facturar sin avisar. Aqui se quiere la suscripcion.
        entorno.pop("ANTHROPIC_API_KEY", None)
        entorno.pop("ANTHROPIC_AUTH_TOKEN", None)
        return entorno

    def leer(self, imagen: bytes, instruccion: str, esquema: dict) -> tuple[dict, dict]:
        import subprocess

        # La carpeta de trabajo sólo es el directorio donde corre: ya no se
        # escribe ahí ninguna foto.
        os.makedirs(self.carpeta, exist_ok=True)
        mensaje = {"type": "user", "message": {"role": "user", "content": [
            {"type": "image", "source": {"type": "base64", "media_type": tipo_imagen(imagen),
                                         "data": base64.b64encode(imagen).decode()}},
            {"type": "text", "text": instruccion},
        ]}}
        cmd = [
            self.binario, "-p",
            "--input-format", "stream-json",
            "--output-format", "stream-json", "--verbose",
            "--json-schema", json.dumps(esquema),
            "--system-prompt", sistema(),
            "--tools", "",
            "--setting-sources", "",
            "--disable-slash-commands",
        ]
        if self.modelo:
            cmd += ["--model", self.modelo]
        r = subprocess.run(cmd, input=json.dumps(mensaje) + "\n", capture_output=True,
                           text=True, timeout=self.timeout, env=self._entorno(),
                           cwd=self.carpeta)
        if r.returncode != 0:
            # El motivo útil —«usage limit reached», «not logged in»— viene dentro
            # del evento «result»; la cola cruda de la salida lo dejaba cortado.
            try:
                self._interpretar_sobre(r.stdout)
                salida = (r.stderr or r.stdout or "")[-400:]
            except RuntimeError as exc:
                salida = str(exc)[:400]
            raise RuntimeError(f"El cliente devolvió código {r.returncode}: {salida}")
        return self._interpretar_sobre(r.stdout)

    @staticmethod
    def _interpretar_sobre(salida: str) -> tuple[dict, dict]:
        """
        El cliente devuelve un sobre JSON con el resultado adentro. La forma
        exacta puede variar entre versiones, así que se busca el contenido en
        varios lugares en vez de dar por hecha una estructura.

        Con la entrada por mensaje la salida es un renglón JSON por evento; el
        sobre es el último de tipo «result».
        """
        try:
            sobre = json.loads(salida)
        except json.JSONDecodeError:
            sobre = None
            for renglon in reversed(salida.splitlines()):
                try:
                    evento = json.loads(renglon)
                except json.JSONDecodeError:
                    continue
                if isinstance(evento, dict) and evento.get("type") == "result":
                    sobre = evento
                    break
            if sobre is None:
                raise RuntimeError(f"El cliente no devolvió JSON: {salida[:300]}")

        if isinstance(sobre, dict) and sobre.get("is_error"):
            raise RuntimeError("El cliente reportó un error: "
                               f"{sobre.get('result') or str(sobre)[:300]}")

        contenido = None
        if isinstance(sobre, dict):
            for llave in ("structured_output", "structuredOutput", "result", "content"):
                v = sobre.get(llave)
                if isinstance(v, dict):
                    contenido = v
                    break
                if isinstance(v, str) and v.strip().startswith("{"):
                    try:
                        contenido = json.loads(v)
                        break
                    except json.JSONDecodeError:
                        continue
        if contenido is None and isinstance(sobre, dict) and "filas" in sobre:
            contenido = sobre        # el sobre ya ES el resultado
        if contenido is None:
            raise RuntimeError(f"No se encontró el resultado en la respuesta: {salida[:300]}")

        # El consumo se reporta si viene; si no, se dice que no se sabe en vez
        # de poner ceros, que se leerian como "no consumio nada".
        uso = {"entrada": 0, "salida": 0, "medido": False}
        bruto = sobre.get("usage") if isinstance(sobre, dict) else None
        if isinstance(bruto, dict):
            entrada = (bruto.get("input_tokens") or 0) + \
                      (bruto.get("cache_read_input_tokens") or 0) + \
                      (bruto.get("cache_creation_input_tokens") or 0)
            uso = {"entrada": entrada, "salida": bruto.get("output_tokens") or 0,
                   "medido": True}
        return contenido, uso


# =================================================================== lectura
def _con_reintento(fn, intentos=REINTENTOS, espera=2.0):
    """Un fallo temporal no debe perder el trabajo del lote entero."""
    ultimo = None
    for i in range(intentos):
        try:
            return fn(), None
        except Exception as exc:
            ultimo = exc
            temporal = any(p in str(exc).lower() for p in
                           ("overloaded", "rate", "timeout", "connection", "529", "500", "503",
                            "schema_enforcement_failed"))
            if not temporal or i == intentos - 1:
                break
            time.sleep(espera * (2 ** i))
    return None, str(ultimo)[:250]


def es_limite_de_uso(texto) -> bool:
    """
    ¿El plan se quedó sin cupo? Entonces no tiene caso seguir con el lote: cada
    foto que siga va a fallar igual. Se para, y las fotos se quedan en espera
    hasta que la ventana del plan reinicie — ninguna se pierde.
    """
    t = str(texto or "").lower()
    return any(p in t for p in ("usage limit", "hit your limit", "limit reached",
                                "límite de uso", "limite de uso"))


def _sin_acentos(texto):
    return unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()


def _llave_renglon(valor, llave):
    """
    El nombre con el que se emparejan los renglones de las dos lecturas.

    En la hoja del 18-oct-2026 una lectura nombró los renglones «1..6» y la
    otra «CASETA 1..6»: ningún renglón empató y la producción entera se fue
    a null por «no coincidir». Las dos decían lo mismo. Sólo se quita la
    palabra CASETA o CAS. antes de un número: «C1», «2R» o «4.1» son
    etiquetas reales del censo.
    """
    if valor is None:
        return None
    t = _sin_acentos(re.sub(r"\s+", " ", str(valor)).strip().upper())
    if llave == "caseta":
        from normalizador import etiqueta_caseta   # una sola regla para leer y para normalizar
        t = etiqueta_caseta(t)
    return t or None


# Sin «=» a propósito: aquí se comparan TODOS los campos, también el tipo de alimento, donde «=»
# quiere decir «igual que arriba». En las casillas de número, «=» vale «nada» al normalizar
# (normalizador.RAYAS, parámetro lectura.marcas_nada).
_VACIOS = {"", "-", "--", "—", "–", "_"}

# Lo que se guarda en una celda que SÍ tiene tinta pero no se pudo leer. Una celda
# vacía (null) es cero en este formato; antes las dos cosas eran null y Control de
# Producción veía en rojo cada FRÁGIL o YEMA que simplemente no hubo (11-nov-2026).
ILEGIBLE = "?"

# Campos donde «no dijo nada» y el valor por omisión son lo mismo: una lectura escribe
# «no» en es_silo y la otra lo deja vacío; una «negra» en tinta y la otra nada. Decían
# lo mismo y levantaban 900 dudas R5 (medido en alze.interpretacion el 11-nov-2026).
EQUIVALENTES = {
    "es_silo": {None: "NO", "FALSE": "NO", "0": "NO", "SI": "SI", "SÍ": "SI",
                "TRUE": "SI", "YES": "SI", "1": "SI"},
    "tinta": {None: "NEGRA", "NEGRO": "NEGRA", "ROJO": "ROJA"},
}


def _valor_para_comparar(v, campo=None):
    """«3+67» y «3 + 67» son lo mismo; una raya y una celda vacía, también."""
    t = None
    if v is not None:
        t = re.sub(r"\s+", "", str(v)).upper()
        t = None if t in _VACIOS else t
    if campo in EQUIVALENTES:
        return EQUIVALENTES[campo].get(t, t)
    return t


def _con_llave(filas, llave):
    """
    Renglones con su llave normalizada. Una llave repetida se numera, no se
    pisa. Los renglones en blanco se quitan ANTES de comparar: si una lectura
    devolvía las casetas 3..6 vacías y la otra no, cada una salía como
    «renglón completo» en duda.
    """
    salida, vistas = [], {}
    for f in filas or []:
        if not isinstance(f, dict) or _renglon_vacio(f, llave):
            continue
        k = _llave_renglon(f.get(llave), llave)
        vistas[k] = vistas.get(k, 0) + 1
        if vistas[k] > 1:
            k = f"{k}#{vistas[k]}"
        salida.append((k, {**f, llave: _llave_renglon(f.get(llave), llave)}))
    return salida


# Lo que no es dato: la etiqueta, y las marcas que el modelo pone aunque el
# renglón esté en blanco («no» es silo, tinta negra).
NO_SON_DATO = {"es_silo", "tinta"}


def _renglon_vacio(fila, llave):
    """
    El formato trae seis casetas impresas y la sección 9, por ejemplo, usa dos.
    Los renglones en blanco salían como «caseta 3..6» y cada uno levantaba un
    error falso de «no hay parvada con esa etiqueta» en la validación.
    """
    return all(_valor_para_comparar(v) is None for k, v in (fila or {}).items()
               if k != llave and k not in NO_SON_DATO)


def _comparar(a, b, llave):
    """
    Dos lecturas independientes. Donde coinciden, el valor entra con confianza
    alta; donde difieren, la celda queda ILEGIBLE («?») y se marca: al menos una
    lectura vio tinta ahí, así que no puede quedar en null (null es cero). Nunca
    se escoge "la más probable". En los campos que no son dato (es_silo, tinta)
    se conserva la primera lectura, porque un «?» ahí no significa nada.

    Coincidir es decir lo mismo, no escribirlo igual: se comparan la etiqueta y
    el valor normalizados, y se guarda lo que escribió la primera lectura.
    """
    filas_a, filas_b = _con_llave(a, llave), _con_llave(b, llave)
    dict_b = dict(filas_b)
    orden = [k for k, _ in filas_a] + [k for k, _ in filas_b if k not in dict(filas_a)]
    dict_a = dict(filas_a)
    salida, discrepancias = [], []
    for etiqueta in orden:
        fa, fb = dict_a.get(etiqueta), dict_b.get(etiqueta)
        if not fa or not fb:
            discrepancias.append({"fila": etiqueta, "campo": "(renglón completo)",
                                  "a": bool(fa), "b": bool(fb)})
            salida.append(fa or fb)
            continue
        fila = {}
        for campo in fa:
            va, vb = fa.get(campo), fb.get(campo)
            if _valor_para_comparar(va, campo) == _valor_para_comparar(vb, campo):
                fila[campo] = va if va is not None else vb
            else:
                fila[campo] = va if campo in NO_SON_DATO else ILEGIBLE
                discrepancias.append({"fila": etiqueta, "campo": campo, "a": va, "b": vb})
        salida.append(fila)
    return salida, discrepancias


def _normalizar_seccion(valor):
    """«9», «S9» y «S09» son la misma sección; el catálogo la llama S09."""
    if valor is None:
        return None
    t = re.sub(r"\s+", "", str(valor)).upper()
    m = re.fullmatch(r"S?0*(\d{1,2})", t)
    return f"S{int(m.group(1)):02d}" if m else t or None


CAMPOS_FIRMA = ("encargado", "supervisor", "chofer", "observaciones")


def _comparar_encabezado(a, b):
    """
    Sección y fecha son la llave del reporte: si las dos lecturas no dicen lo
    mismo, no hay reporte que crear. Los nombres que no coinciden se dejan en
    null, como cualquier otra celda.
    """
    salida = {"seccion": a.get("seccion"), "fecha": a.get("fecha"),
              "legible": bool(a.get("legible")) and bool(b.get("legible")),
              "confianza": min(a.get("confianza") or 0, b.get("confianza") or 0)}
    for campo in CAMPOS_FIRMA:
        va, vb = a.get(campo), b.get(campo)
        salida[campo] = va if _valor_para_comparar(va) == _valor_para_comparar(vb) else None
    dudas = [c for c in ("seccion", "fecha") if a.get(c) != b.get(c)]
    return salida, dudas


def fecha_de_llegada(img, zona="America/Mexico_City"):
    """
    El día en que la foto se tomó o llegó. Si el nombre trae la fecha —como los
    nombra WhatsApp (IMG-20261019-WA0012) o el rescate del grupo
    (20261019-084146_…)—, ésa manda: una foto cargada a mano semanas después
    llegó hoy, pero se tomó entonces. Si no, el momento en que entró al sistema.
    """
    # Las del webhook se nombran con el id del mensaje, que es hexadecimal y
    # puede traer por casualidad algo con forma de fecha: ésas usan la llegada.
    m = None if img.get("origen") == "webhook" else re.search(
        r"(?<![0-9A-Fa-f])(20\d{2})(\d{2})(\d{2})(?!\d)", img.get("nombre_origen") or "")
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3))), "nombre del archivo"
        except ValueError:
            pass
    llegada = img.get("recibida_en")
    if isinstance(llegada, datetime):
        try:
            from zoneinfo import ZoneInfo
            return llegada.astimezone(ZoneInfo(zona)).date(), "llegada al sistema"
        except Exception:
            return llegada.date(), "llegada al sistema"
    return None, None


def revisar_fecha(fecha_txt, llegada, dias_max):
    """
    Devuelve None si la fecha cuadra, o el motivo si no. Una hoja no puede ser
    de después de que llegó su foto (se da un día de holgura por la zona
    horaria), ni de más de `dias_max` días antes.
    """
    try:
        fecha = date.fromisoformat(str(fecha_txt))
    except ValueError:
        return f"la fecha leída «{fecha_txt}» no es una fecha"
    if llegada is None:
        return None
    if fecha > llegada + timedelta(days=1):
        return f"la hoja diría {fecha:%d-%m-%Y}, después de que llegó la foto ({llegada:%d-%m-%Y})"
    if (llegada - fecha).days > dias_max:
        return (f"la hoja diría {fecha:%d-%m-%Y}, {(llegada - fecha).days} días antes de que "
                f"llegara la foto ({llegada:%d-%m-%Y}); el máximo es {dias_max}")
    return None


# La sección 1 se escribe como un solo trazo —una raya vertical con una rayita
# abajo— y el modelo no la tomaba por número: cinco hojas de S01 se apartaron
# como ilegibles la primera noche (1425, 1432, 1438, 1439, 1441). Si se lee mal,
# la revisión contra el censo de casetas sigue apartando la hoja.
INSTRUCCION_ENCABEZADO = (
    "Lee el encabezado: sección, fecha y firmas. La sección es el número escrito a mano "
    "encima de la palabra impresa SECCIÓN, arriba a la derecha (por ejemplo 9 → S09). A "
    "veces es un solo trazo: una raya vertical, con o sin una rayita abajo, es un 1 (S01); "
    "cuenta los trazos, porque dos rayas juntas son 11 (S11). "
    "Puede venir medio cortado por la orilla de la foto. La fecha se escribe a mano como "
    "día, mes y año (18-oct-26, 18/10/26): devuélvela como AAAA-MM-DD.")


def interpretar(imagen_id: int, cliente=None, doble=None, bloques=None):
    """
    Interpreta una imagen ya guardada. Devuelve un diccionario con el
    encabezado, los cuatro bloques, el costo y las discrepancias.

    Se detiene antes de leer los bloques —que es lo caro— cuando la foto no es
    una hoja de reporte (`no_es_reporte`), cuando sección o fecha no se pueden
    establecer (`requiere_captura`) o cuando el plan se quedó sin cupo (`limite`).
    """
    inicio = time.time()
    with _cx() as cx:
        img = cx.execute("SELECT * FROM alze.imagen WHERE imagen_id=%s", (imagen_id,)).fetchone()
        if not img:
            return {"ok": False, "motivo": "Esa imagen no existe."}
        if not os.path.isfile(img["ruta"]):
            return {"ok": False, "motivo": "El archivo de la imagen ya no está en disco."}
        modelo = config(cx, "modelo.nombre", "claude-opus-5")
        esfuerzo = config(cx, "modelo.esfuerzo", "high")
        api_key = config(cx, "modelo.api_key")
        max_tokens = config(cx, "modelo.max_tokens", "32000")
        precios = (config(cx, "modelo.precio_entrada_usd_m", "4"),
                   config(cx, "modelo.precio_salida_usd_m", "20"))
        cache, precios_cache = opciones_de_cache(cx)
        try:
            desvio_aves = int(config(cx, "captura.aves_desvio_pct", "25"))
        except ValueError:
            desvio_aves = 25
        if doble is None:
            doble = config(cx, "captura.doble_lectura", "true") == "true"
        revisar = config(cx, "captura.revision_previa", "true") == "true"
        try:
            dias_max = int(config(cx, "captura.dias_atraso_max", "15"))
        except ValueError:
            dias_max = 15
        try:
            minimo_censo = int(config(cx, "captura.casetas_en_censo_pct", "50"))
        except ValueError:
            minimo_censo = 50
        try:
            holgura_capacidad = int(config(cx, "captura.capacidad_holgura_pct", "10"))
        except ValueError:
            holgura_capacidad = 10
        recortar = config(cx, "captura.recortar_hoja", "false") == "true"
        global PISTAS
        PISTAS = config(cx, "lectura.pistas", "") or ""
        zona = config(cx, "sistema.zona_horaria", "America/Mexico_City")

    if cliente is None:
        hay, fuente, nota = credenciales({"api_key": api_key})
        if not hay:
            return {"ok": False, "sin_llave": True, "motivo": nota}
        try:
            # Con llave se usa el SDK; sin llave, el cliente de la maquina, que
            # corre sobre la suscripcion y no genera factura.
            if fuente in ("llave", "llave_ambiente"):
                cliente = ClienteAnthropic(api_key, modelo, esfuerzo, max_tokens, precios,
                                           cache=cache, precios_cache=precios_cache)
            else:
                cliente = ClienteClaudeCode(modelo=modelo)
        except ImportError:
            return {"ok": False, "motivo": "Falta instalar el SDK del modelo en el servidor."}
        resultado_fuente = fuente

    datos, notas = preparar_imagen(img["ruta"], recortar=recortar)
    # `bloques` permite pedir uno solo. Sirve para probar sin pagar los cinco.
    pedidos = [b for b in CAMPOS if not bloques or b in bloques]
    simulado = getattr(cliente, "simulado", False)
    resultado = {"ok": True, "imagen_id": imagen_id, "preparacion": notas,
                 "bloques": {}, "discrepancias": [], "errores": [],
                 "parcial": bool(bloques) and set(pedidos) != set(CAMPOS),
                 "simulado": simulado,
                 "fuente": locals().get("resultado_fuente"),
                 "uso": {"entrada": 0, "salida": 0, "cache_escritura": 0, "cache_lectura": 0},
                 "lecturas": 2 if doble else 1}

    def acumular(uso):
        _acumular(resultado["uso"], uso)

    def detener(motivo, **marcas):
        # «detenida» manda sobre «hay bloques»: la sección dudosa se detecta con
        # los bloques ya leídos, y quien guardaba miraba sólo si había bloques.
        resultado.update({"ok": False, "detenida": True, "motivo": motivo, **marcas})
        return _cerrar(resultado, cliente, inicio)

    def fallo(bloque, error):
        resultado["errores"].append({"bloque": bloque, "error": error})
        if es_limite_de_uso(error):
            return detener("El plan se quedó sin cupo: la foto queda en espera y se lee "
                           "cuando la ventana reinicie. No se perdió nada.", limite=True)
        return None

    # ---- revisión: ¿es la hoja? ¿hacia dónde está? ----
    if revisar:
        import preparacion
        chica = preparacion.reducir(datos, LADO_REVISION)
        rev, error = _con_reintento(lambda: cliente.leer(
            chica, INSTRUCCION_REVISION, ESQUEMA_REVISION))
        if error:
            return fallo("revisión", error) or detener(f"No se pudo revisar la foto: {error}")
        vista, uso = rev
        acumular(uso)
        resultado["revision"] = vista
        if vista.get("es_reporte") is False:
            return detener(f"No es una hoja de reporte: {vista.get('que_es') or 'otra cosa'}.",
                           no_es_reporte=True)
        datos, nota = preparacion.girar(datos, vista.get("arriba"))
        if nota:
            notas.setdefault("pasos", []).append(f"revisión: {nota}")

    # ---- encabezado ----
    def leer_encabezado():
        enc, error = _con_reintento(lambda: cliente.leer(
            datos, INSTRUCCION_ENCABEZADO, ESQUEMA_ENCABEZADO))
        if error:
            return None, (fallo("encabezado", error)
                          or detener(f"No se pudo leer el encabezado: {error}"))
        cabeza, uso = enc
        acumular(uso)
        return {**cabeza, "seccion": _normalizar_seccion(cabeza.get("seccion"))}, None

    lecturas_enc = []
    for _ in range(2 if doble else 1):
        cabeza, parar = leer_encabezado()
        if parar:
            return parar
        lecturas_enc.append(cabeza)
    llegada, de_donde = fecha_de_llegada(img, zona) if not simulado else (None, None)
    if len(lecturas_enc) == 2:
        # Una fecha imposible para el día de la foto tampoco es una lectura: en
        # 1463 y 1464 una lectura dio 2026-10-15 y la otra 2025-10-15. Se trata
        # como si no hubiera leído, y entra a la repetición de abajo.
        for l in lecturas_enc:
            if l.get("fecha") and revisar_fecha(l["fecha"], llegada, dias_max):
                l["fecha_descartada"], l["fecha"] = l["fecha"], None
        # Una lectura que NO alcanzó a leer la sección o la fecha (null) no
        # contradice a la otra: no leyó. Se repite esa sola, una vez, y se vuelve
        # a exigir que dos lecturas independientes digan lo mismo. La hoja 1408
        # (S06 del 8-oct, fecha chica en la esquina) se apartaba por un «None».
        sin_leer = [i for i, l in enumerate(lecturas_enc)
                    if any(l.get(c) is None and lecturas_enc[1 - i].get(c) is not None
                           for c in ("seccion", "fecha"))]
        if len(sin_leer) == 1:
            otra, parar = leer_encabezado()
            if parar:
                return parar
            lecturas_enc[sin_leer[0]] = otra
            resultado["encabezado_repetido"] = True
        cabeza, dudas = _comparar_encabezado(*lecturas_enc)
        if dudas:
            resultado["encabezado"] = cabeza
            detalle = "; ".join(f"{c}: «{lecturas_enc[0].get(c)}» contra «{lecturas_enc[1].get(c)}»"
                                for c in dudas)
            return detener(f"Las dos lecturas del encabezado no coinciden ({detalle}). Se aparta "
                           "para captura a mano.", requiere_captura=True)
    else:
        cabeza = lecturas_enc[0]
    resultado["encabezado"] = cabeza
    if not cabeza.get("seccion") or not cabeza.get("fecha"):
        falta = [c for c in ("seccion", "fecha") if not cabeza.get(c)]
        descartadas = [l["fecha_descartada"] for l in lecturas_enc if l.get("fecha_descartada")]
        extra = (f" (se leyó {', '.join(descartadas)}, que no cuadra con el día de la foto)"
                 if descartadas and "fecha" in falta else "")
        return detener(f"No se pudo leer {' ni '.join(falta)} del encabezado{extra}. Se aparta "
                       "para captura a mano.", requiere_captura=True)
    if not simulado:
        problema = revisar_fecha(cabeza["fecha"], llegada, dias_max)
        if problema:
            return detener(f"Fecha dudosa: {problema} (fecha de la foto tomada del {de_donde}). "
                           "Se aparta para captura a mano.", requiere_captura=True,
                           fecha_dudosa=True)

    # ---- los cuatro bloques ----
    for bloque in pedidos:
        campos = CAMPOS[bloque]
        llave = campos[0]
        esquema = {"type": "object", "additionalProperties": False,
                   "properties": {"filas": _celdas(campos)}, "required": ["filas"]}
        lectura1, error = _con_reintento(
            lambda: cliente.leer(datos, INSTRUCCION[bloque], esquema))
        if error:
            parar = fallo(bloque, error)
            if parar:
                return parar
            resultado["ok"] = False
            continue
        d1, uso1 = lectura1
        acumular(uso1)
        filas = [f for _, f in _con_llave(d1.get("filas", []), llave)]
        if doble:
            lectura2, error2 = _con_reintento(
                lambda: cliente.leer(datos, INSTRUCCION[bloque], esquema))
            if error2:
                parar = fallo(bloque, error2)
                if parar:
                    return parar
            else:
                d2, uso2 = lectura2
                acumular(uso2)
                filas, discrepancias = _comparar(filas, d2.get("filas", []), llave)
                for x in discrepancias:
                    x["bloque"] = bloque
                resultado["discrepancias"].extend(discrepancias)
        resultado["bloques"][bloque] = [f for f in filas if f and not _renglon_vacio(f, llave)]

    if not simulado and not resultado["parcial"]:
        problema = revisar_casetas(cabeza["seccion"], resultado["bloques"], minimo_censo,
                                   holgura_capacidad, fecha=cabeza.get("fecha"),
                                   desvio_pct=desvio_aves)
        if problema:
            return detener(f"Sección dudosa: {problema}. Se aparta para captura a mano.",
                           requiere_captura=True, seccion_dudosa=True)

    return _cerrar(resultado, cliente, inicio)


def revisar_casetas(seccion, bloques, minimo_pct, holgura_pct=10, fecha=None, desvio_pct=25):
    """
    ¿Las casetas de la hoja son de la sección que se leyó? Devuelve None, o el
    motivo si no.

    Y la tercera barrera (25-nov-2026): la hoja 26-11-21-S01 era de S04 —la «4» del
    encabezado leída «1»— y pasó el censo y la capacidad porque S04 cabe dentro de S01.
    Lo que no cuadraba eran las aves: cada caseta traía la mitad de la última existencia
    conocida de la parvada de S01. Si la mayoría de las casetas se aleja más de
    `desvio_pct` de esa existencia, la hoja no es de ahí y se aparta. `desvio_pct` = 0 apaga
    la revisión; sin existencia previa (parvada nueva) no hay contra qué carear.

    La hoja 1410 es de la sección 4 —casetas 1, 3, 4, 5 y 6, la 2 vacía, igual
    que su censo— y las dos lecturas tomaron por «9» el 4 medio cortado de la
    esquina: se guardó como S09, que sólo tiene casetas 1 y 2. La doble lectura
    no lo atrapa porque las dos se equivocan igual; el censo sí.

    No adivina la sección buena: sólo aparta la hoja. El censo tampoco está
    completo (S06 trae 9 casetas en el papel y 6 en el censo), por eso basta
    con que cuadre `minimo_pct` por ciento de las casetas.

    Las etiquetas no bastan cuando una sección tiene las casetas de otra: la
    1439 es de S11 (una caseta, 107,296 aves) y se leyó «1»; S01 también tiene
    caseta 1, pero en ella caben 30,000. Por eso también se carean las aves de
    cada caseta contra su capacidad en el catálogo, con `holgura_pct` de margen.
    """
    from normalizador import etiqueta_caseta
    hoja = {f.get("caseta") for b in ("produccion", "existencia") for f in bloques.get(b, [])
            if f.get("caseta") and f.get("caseta") != "TOTAL"}
    if not hoja:
        return None
    with _cx() as cx:
        filas = cx.execute(
            """SELECT p.etiqueta_reporte, c.capacidad_aves FROM alze.parvada p
               JOIN alze.dim_caseta c ON c.caseta_id = p.caseta_id
               WHERE c.unidad_id = %s""", (seccion,)).fetchall()
    capacidad = {etiqueta_caseta(r["etiqueta_reporte"]): r["capacidad_aves"] for r in filas}
    censo = set(capacidad)
    if not censo:
        return None          # sección sin censo: no hay contra qué carear
    dentro = hoja & censo
    if len(dentro) * 100 < minimo_pct * len(hoja):
        return (f"la hoja trae las casetas {', '.join(sorted(hoja))} y el censo de {seccion} "
                f"sólo tiene {', '.join(sorted(censo))}")
    from normalizador import a_entero
    for f in bloques.get("existencia", []):
        tope = capacidad.get(f.get("caseta"))
        aves = a_entero(f.get("ex_final")) or a_entero(f.get("ex_inicial"))
        if tope and aves and aves * 100 > tope * (100 + holgura_pct):
            return (f"la caseta {f['caseta']} trae {aves:,} aves y en {seccion} caben "
                    f"{tope:,}")
    if not desvio_pct or not fecha:
        return None
    try:
        dia = date.fromisoformat(str(fecha)[:10])
    except ValueError:
        return None          # la fecha ya se revisó antes; si no es fecha, no hay contra qué carear
    with _cx() as cx:
        ultimas = cx.execute(
            """SELECT DISTINCT ON (p.parvada_id) p.etiqueta_reporte, fe.ex_final, fe.fecha
                 FROM alze.fact_existencia fe
                 JOIN alze.parvada p USING (parvada_id)
                 JOIN alze.dim_caseta c ON c.caseta_id = p.caseta_id
                WHERE c.unidad_id = %s AND fe.vigente AND fe.fecha < %s AND fe.ex_final > 0
                ORDER BY p.parvada_id, fe.fecha DESC""", (seccion, dia)).fetchall()
    conocida = {etiqueta_caseta(r["etiqueta_reporte"]): r["ex_final"] for r in ultimas}
    lejos, careadas = [], 0
    for f in bloques.get("existencia", []):
        aves = a_entero(f.get("ex_inicial")) or a_entero(f.get("ex_final"))
        ref = conocida.get(f.get("caseta"))
        if not (aves and ref):
            continue
        careadas += 1
        if abs(aves - ref) * 100 > ref * desvio_pct:
            lejos.append(f"{f['caseta']}: {aves:,} contra {ref:,}")
    if careadas and len(lejos) * 2 > careadas:
        return (f"las aves no son las de {seccion}: {len(lejos)} de {careadas} casetas se alejan más "
                f"de {desvio_pct}% de la última existencia conocida ({'; '.join(lejos)})")
    return None


CONSUMO = ("entrada", "salida", "cache_escritura", "cache_lectura")


def _acumular(total, uso):
    """Suma el consumo de una llamada al de la hoja, incluido lo que se escribió y se leyó de la caché."""
    for llave in CONSUMO:
        total[llave] = total.get(llave, 0) + (uso.get(llave, 0) or 0)


def fichas_de_entrada(uso):
    """
    Todas las fichas que el modelo recibió, hayan salido de la caché o no. Es lo que se guarda en
    alze.interpretacion.tokens_entrada, para que la cifra siga significando lo mismo que antes de la caché (F30); el
    desglose va en `detalle.uso`.
    """
    return sum(uso.get(llave, 0) or 0 for llave in ("entrada", "cache_escritura", "cache_lectura"))


def _cerrar(resultado, cliente, inicio):
    """Tiempo y consumo, también cuando la lectura se detuvo antes de terminar."""
    resultado["segundos"] = round(time.time() - inicio, 2)
    # Sobre la suscripcion NO hay costo en dolares: lo que se consume es el
    # limite del plan. Poner un importe ahi seria inventar una factura que no
    # existe, asi que se reportan los tokens y el costo queda en null.
    if resultado.get("fuente") == "suscripcion" or getattr(cliente, "fuente", None) == "suscripcion":
        resultado["costo_usd"] = None
        resultado["consumo"] = "plan"
    else:
        pe, ps = getattr(cliente, "precios", (4.0, 20.0))
        pce, pcl = getattr(cliente, "precios_cache", (pe * 1.25, pe * 0.1))
        uso = resultado["uso"]
        resultado["costo_usd"] = round(
            uso.get("entrada", 0) / 1e6 * pe + uso.get("salida", 0) / 1e6 * ps
            + uso.get("cache_escritura", 0) / 1e6 * pce + uso.get("cache_lectura", 0) / 1e6 * pcl, 4)
        resultado["consumo"] = "facturado"
    return resultado


# ================================================================== guardado
# Lo único que acepta la base en `tinta` (raw_alimento_tinta_check). El color
# sirve para reconocer un silo (en rojo); cualquier otro se guarda vacío.
TINTAS = {"roja": "roja", "rojo": "roja", "negra": "negra", "negro": "negra"}

MAPA_BLOQUE = {
    "produccion": ("alze.raw_produccion", "etiqueta_caseta", "caseta"),
    "existencia": ("alze.raw_existencia", "etiqueta_caseta", "caseta"),
    "alimento": ("alze.raw_alimento", "etiqueta_caseta", "caseta"),
    "envases": ("alze.raw_envases", "etiqueta_envase", "envase"),
}


def reemplazar_dudas(cx, reporte_id, discrepancias):
    """
    Deja como dudas abiertas (R5) de la hoja exactamente las de ESTA lectura: una por celda en la que las dos lecturas no
    coincidieron. Las abiertas de una lectura anterior se borran; las que una persona ya resolvió se quedan, porque son
    su decisión y su historia.

    F31 (30-dic-2026): antes sólo se insertaban. validar() conserva las R5 a propósito (no son suyas: las escribe la
    lectura), así que al releer una hoja se juntaban las de la lectura vieja con las nuevas. La relectura de diciembre
    dejó 963 R5 de más en 94 hojas (1,815 abiertas contra 852 dudas reales): el cotejo habría señalado celdas de una
    lectura que ya no existe.
    """
    cx.execute("DELETE FROM alze.validacion WHERE reporte_id=%s AND regla='R5' AND NOT resuelta", (reporte_id,))
    for d in discrepancias:
        cx.execute("""INSERT INTO alze.validacion
            (reporte_id,regla,nivel,entidad,mensaje,valor_esperado,valor_hallado,
             bloque,fila_etiqueta,campo)
            VALUES (%s,'R5','warn',%s,%s,%s,%s,%s,%s,%s)""",
            (reporte_id, f"{d.get('bloque')} · renglón {d.get('fila')}",
             f"Las dos lecturas no coincidieron en «{d.get('campo')}»: "
             + ("se conservó la primera" if d.get("campo") in NO_SON_DATO
                else "se marcó ilegible («?»)"),
             str(d.get("a"))[:80], str(d.get("b"))[:80],
             # F17: la duda apunta a su celda; «(renglón completo)» es el renglón
             d.get("bloque"), None if d.get("fila") is None else str(d.get("fila")),
             None if d.get("campo") == "(renglón completo)" else d.get("campo")))


def guardar(resultado: dict, procesado_por="interprete"):
    """Escribe la lectura como un reporte nuevo en la capa cruda."""
    if not resultado.get("ok") and not resultado.get("bloques"):
        return {"ok": False, "motivo": resultado.get("motivo", "La lectura falló.")}
    if resultado.get("simulado"):
        return {"ok": False, "motivo": "Esa lectura vino del cliente de demostración: son datos "
                                       "inventados y no se guardan. Configura la llave de API "
                                       "para leer de verdad."}
    if resultado.get("parcial"):
        return {"ok": False, "motivo": "Esa lectura fue parcial: se pidieron solo algunos bloques. "
                                       "Para guardar hay que leer la hoja completa."}
    cabeza = resultado.get("encabezado") or {}
    seccion, fecha = cabeza.get("seccion"), cabeza.get("fecha")
    if not seccion or not fecha:
        return {"ok": False, "motivo": "No se pudo leer la sección o la fecha del encabezado.",
                "requiere_captura": True}

    # Todo o nada: una conexión con transacción, no la de autocommit. El 31-oct
    # una tinta «azul» tronó al insertar alimento y dejó 26-10-11-S05 con
    # producción y existencia, sin alimento ni envases, y sin ligar a su foto.
    with psycopg.connect(DSN, row_factory=dict_row) as cx:
        if not cx.execute("SELECT 1 FROM alze.dim_unidad WHERE unidad_id=%s", (seccion,)).fetchone():
            return {"ok": False, "motivo": f"La sección «{seccion}» no está en el catálogo."}
        try:
            aa = fecha[2:4]
            reporte_id = f"{aa}-{fecha[5:7]}-{fecha[8:10]}-{seccion}"
        except Exception:
            return {"ok": False, "motivo": f"La fecha «{fecha}» no tiene formato AAAA-MM-DD."}

        img = cx.execute("SELECT * FROM alze.imagen WHERE imagen_id=%s",
                         (resultado["imagen_id"],)).fetchone()
        previo = cx.execute("SELECT * FROM alze.reporte WHERE reporte_id=%s",
                            (reporte_id,)).fetchone()
        if previo and previo["estado"] == "validado":
            return {"ok": False, "motivo": f"El reporte {reporte_id} ya está validado: "
                                           "no se sobrescribe."}
        # Lo corregido a mano no se pisa (plan de alertas, fase 3): volver a leer la foto reescribe la hoja entera y
        # dejaba las correcciones sólo en alze.correccion, con la hoja de vuelta en lo que leyó la máquina.
        if previo:
            hechas = cx.execute("SELECT count(*) n FROM alze.correccion WHERE llave LIKE %s",
                                (f"{reporte_id}|%",)).fetchone()["n"]
            if hechas:
                return {"ok": False, "motivo": f"El reporte {reporte_id} tiene {hechas} casilla(s) corregidas a "
                                               "mano: volver a leer la foto las borraría. No se sobrescribe; lo "
                                               "que falte se corrige en el cotejo."}
        # Otra foto ya es ese reporte: o es la misma hoja reenviada, o a una de
        # las dos se le leyó mal la sección o la fecha. Se aparta en vez de
        # pisar: el 31-oct la 1439 (S11 leída S01) pisó a la 1438 (S01 del 13-oct).
        otra = cx.execute("""SELECT imagen_id FROM alze.imagen
                             WHERE reporte_id=%s AND imagen_id<>%s LIMIT 1""",
                          (reporte_id, resultado["imagen_id"])).fetchone()
        if otra:
            return {"ok": False, "requiere_captura": True,
                    "motivo": f"Ya hay un reporte {reporte_id} con la foto {otra['imagen_id']}: "
                              "o es la misma hoja reenviada, o a una se le leyó mal la "
                              "sección o la fecha. Se aparta para revisión a mano."}

        # Nombre canónico AA-MM-DD-SECCION. Se COPIA, no se mueve: el original
        # es el respaldo de cualquier cifra que después aparezca en un reporte,
        # y nombrarlo por su contenido es justo lo que no se podía hacer antes
        # de tener quién leyera la foto.
        ext = os.path.splitext(img["ruta"])[1] or ".jpg"
        canonico = f"{reporte_id}{ext}"
        try:
            os.makedirs(DIR_CANONICAS, exist_ok=True)
            destino = os.path.join(DIR_CANONICAS, canonico)
            if os.path.exists(destino):
                os.chmod(destino, 0o600)
                os.remove(destino)
            with open(img["ruta"], "rb") as origen, open(destino, "wb") as copia:
                copia.write(origen.read())
            os.chmod(destino, 0o440)
        except OSError as exc:
            resultado.setdefault("errores", []).append(
                {"bloque": "copia canónica", "error": str(exc)[:200]})
        cx.execute("""
            INSERT INTO alze.reporte (reporte_id,unidad_id,fecha,archivo_origen,archivo_canonico,
                                      encargado,supervisor,chofer,observaciones,n_casetas_leidas,
                                      estado,procesado_por)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'transcrito',%s)
            ON CONFLICT (reporte_id) DO UPDATE SET
              archivo_origen=EXCLUDED.archivo_origen, archivo_canonico=EXCLUDED.archivo_canonico,
              encargado=EXCLUDED.encargado,
              supervisor=EXCLUDED.supervisor, chofer=EXCLUDED.chofer,
              observaciones=EXCLUDED.observaciones, n_casetas_leidas=EXCLUDED.n_casetas_leidas,
              estado='transcrito', procesado_en=now()
        """, (reporte_id, seccion, fecha, img["nombre_origen"], canonico,
              cabeza.get("encargado"), cabeza.get("supervisor"), cabeza.get("chofer"),
              cabeza.get("observaciones"),
              len([f for f in resultado["bloques"].get("produccion", [])
                   if str(f.get("caseta", "")).upper() != "TOTAL"]),
              procesado_por))

        descartadas, ajustes = set(), []
        for bloque, filas in resultado["bloques"].items():
            tabla, col_etiqueta, campo_etiqueta = MAPA_BLOQUE[bloque]
            esquema_tabla, nombre_tabla = tabla.split(".")
            # Solo se escriben las columnas que la tabla tiene de verdad. Si el
            # modelo devuelve un campo de mas, se descarta y se anota: no se
            # pierde el renglon entero por una columna inventada.
            reales = {r["column_name"] for r in cx.execute(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_schema=%s AND table_name=%s",
                (esquema_tabla, nombre_tabla)).fetchall()}
            cx.execute(f"DELETE FROM {tabla} WHERE reporte_id=%s", (reporte_id,))
            for i, f in enumerate(filas, start=1):
                if not f:
                    continue
                datos = {k: v for k, v in f.items()
                         if k != campo_etiqueta and k in reales}
                if "tinta" in datos:
                    tinta = TINTAS.get(str(datos["tinta"] or "").strip().lower())
                    if datos["tinta"] not in (None, ILEGIBLE) and tinta is None:
                        ajustes.append(f"{bloque} · renglón {f.get(campo_etiqueta)}: tinta "
                                       f"«{datos['tinta']}» no es roja ni negra; se dejó vacía")
                    datos["tinta"] = tinta
                descartadas |= {f"{bloque}.{k}" for k in f
                                if k != campo_etiqueta and k not in reales}
                columnas = ["reporte_id", "fila", col_etiqueta] + list(datos)
                valores = [reporte_id, i, f.get(campo_etiqueta)] + list(datos.values())
                cx.execute(f"INSERT INTO {tabla} ({','.join(columnas)}) "
                           f"VALUES ({','.join(['%s'] * len(columnas))})", valores)

        # La nota de un intento anterior («se aparta…») ya no es verdad: se borra.
        cx.execute("""UPDATE alze.imagen SET estado='procesada', unidad_id=%s,
                      fecha_detectada=%s, reporte_id=%s, confianza=%s, nota=NULL
                      WHERE imagen_id=%s""",
                   (seccion, fecha, reporte_id, cabeza.get("confianza"),
                    resultado["imagen_id"]))

        cx.execute("""INSERT INTO alze.interpretacion
            (imagen_id,reporte_id,modelo,lecturas,tokens_entrada,tokens_salida,
             costo_usd,segundos,discrepancias,detalle)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
            (resultado["imagen_id"], reporte_id, config(cx, "modelo.nombre", "claude-opus-5"),
             resultado.get("lecturas", 1), fichas_de_entrada(resultado["uso"]),
             resultado["uso"]["salida"], resultado.get("costo_usd"),
             resultado.get("segundos"), len(resultado.get("discrepancias", [])),
             json.dumps({"discrepancias": resultado.get("discrepancias", [])[:200],
                         "errores": resultado.get("errores", []),
                         "columnas_descartadas": sorted(descartadas),
                         "ajustes": ajustes,
                         "uso": resultado.get("uso", {}),
                         "preparacion": resultado.get("preparacion", {})})))

        reemplazar_dudas(cx, reporte_id, resultado.get("discrepancias", []))

    return {"ok": True, "reporte_id": reporte_id,
            "discrepancias": len(resultado.get("discrepancias", []))}


def reprocesar(reporte_id):
    """
    Normaliza y valida un reporte. Devuelve None, o el error si algo falló.

    Sin este paso la lectura se quedaba en la capa cruda: las tablas por semana
    y por unidad salen de lo normalizado, y las reglas de validación no corrían
    hasta que alguien corrigiera una celda a mano.
    """
    try:
        from normalizador import normalizar
        from validador import validar
        normalizar([reporte_id])
        validar([reporte_id])
        return None
    except Exception as exc:
        return str(exc)[:200]


def apartar(imagen_id, resultado):
    """
    Lo que se hace con una foto cuya lectura se detuvo. Devuelve el estado.

    · no es la hoja de reporte → «descartada», con lo que se vio en la nota
    · sección o fecha sin certeza → «ilegible»: la máquina no la pudo leer y
      le toca a una persona; sale en la lista de fotos sin leer del día
    · el plan sin cupo, o cualquier otra falla → se queda «recibida» para
      la siguiente corrida
    """
    estado = ("descartada" if resultado.get("no_es_reporte") else
              "ilegible" if resultado.get("requiere_captura") else None)
    with _cx() as cx:
        if estado:
            cx.execute("UPDATE alze.imagen SET estado=%s, nota=%s WHERE imagen_id=%s",
                       (estado, (resultado.get("motivo") or "")[:300], imagen_id))
        else:
            cx.execute("UPDATE alze.imagen SET nota=%s WHERE imagen_id=%s",
                       ((resultado.get("motivo") or "")[:300], imagen_id))
    return estado or "recibida"


def procesar_pendientes(limite=20, cliente=None):
    """
    Interpreta las imágenes que el receptor dejó en estado 'recibida'. Si el
    plan se queda sin cupo, el lote se detiene ahí: las demás esperan.
    """
    with _cx() as cx:
        ids = [r["imagen_id"] for r in cx.execute(
            "SELECT imagen_id FROM alze.imagen WHERE estado='recibida' "
            "ORDER BY recibida_en LIMIT %s", (limite,)).fetchall()]
    salida = []
    for iid in ids:
        try:
            hecho, _ = procesar_una(iid, cliente=cliente)
        except Exception as exc:
            # Una hoja que truena no se lleva la corrida: el 31-oct una sola hoja
            # tumbó tres corridas seguidas porque seguía «recibida» y se releía.
            motivo = f"Falló al procesar: {str(exc).splitlines()[0][:200] if str(exc) else type(exc).__name__}"
            with _cx() as cx:
                cx.execute("UPDATE alze.imagen SET estado='error', nota=%s WHERE imagen_id=%s",
                           (motivo, iid))
            hecho = {"ok": False, "imagen_id": iid, "motivo": motivo, "estado": "error"}
        salida.append(hecho)
        if hecho.get("limite"):
            break
    return salida


def procesar_una(imagen_id, cliente=None, procesado_por="interprete"):
    """
    Leer una foto y, según salga, guardarla o apartarla. Devuelve (resumen, lectura).

    Una sola versión para la tarea y para el botón «Interpretar»: el 31-oct la
    hoja 1410 se detuvo por sección dudosa y aun así se guardó, porque quien
    decidía guardar miraba «hay bloques», no «se detuvo».
    """
    r = interpretar(imagen_id, cliente=cliente)
    if not r.get("detenida") and (r.get("ok") or r.get("bloques")):
        try:
            g = guardar(r, procesado_por=procesado_por)
        except Exception as exc:
            # Sin esto, la foto seguía «recibida», la siguiente corrida la volvía
            # a leer primero y volvía a tronar: tres corridas en la misma hoja.
            motivo = f"No se pudo guardar la lectura: {str(exc).splitlines()[0][:200]}"
            with _cx() as cx:
                cx.execute("UPDATE alze.imagen SET estado='error', nota=%s WHERE imagen_id=%s",
                           (motivo, imagen_id))
            return {"ok": False, "imagen_id": imagen_id, "motivo": motivo, "estado": "error",
                    "segundos": r.get("segundos"), "limite": False}, r
        if g.get("ok"):
            error = reprocesar(g["reporte_id"])
            if error:
                g["aviso"] = f"Guardado, pero no se pudo normalizar: {error}"
            return {**g, "imagen_id": imagen_id, "costo_usd": r.get("costo_usd"),
                    "segundos": r.get("segundos")}, r
        # No se guardó (reporte firmado, ya tomado por otra foto, sección fuera
        # del catálogo): si se quedara «recibida» se releería en cada corrida.
        estado = apartar(imagen_id, {**g, "requiere_captura": True})
        return {**g, "imagen_id": imagen_id, "estado": estado, "costo_usd": r.get("costo_usd"),
                "segundos": r.get("segundos"), "limite": False}, r
    estado = apartar(imagen_id, r)
    # El costo viaja también cuando la foto se descarta o se aparta: la revisión y el
    # encabezado ya se pagaron, y el gasto del día se cuenta completo (Z13, 26-nov-2026).
    return {"ok": False, "imagen_id": imagen_id, "motivo": r.get("motivo"), "estado": estado,
            "costo_usd": r.get("costo_usd"),
            "segundos": r.get("segundos"), "limite": bool(r.get("limite"))}, r


if __name__ == "__main__":
    for r in procesar_pendientes():
        print(r)
