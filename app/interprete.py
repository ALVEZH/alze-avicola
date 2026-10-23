"""
ALZE — interpretación de las fotos de reporte.

Lee una imagen guardada por el receptor (B4) y la convierte en capa cruda.
No inventa nada: lo que no se lee con certeza se queda en null y se marca.

Diseño:
  * La foto se prepara antes de mandarla (rotación EXIF, recorte del papel,
    contraste y escala). Sube el acierto y baja el costo: una foto recortada
    pesa menos que la original con mesa y piso incluidos.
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
import time
from datetime import datetime, timezone

import psycopg
from psycopg.rows import dict_row

DSN = os.environ.get("AVICOLA_DB_DSN") or next(
    l.split("=", 1)[1].strip() for l in open("/opt/avicola/.env", encoding="utf-8")
    if l.startswith("AVICOLA_DB_DSN="))

LADO_MAX = 2576          # el máximo que aprovecha la visión de alta resolución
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
def preparar_imagen(ruta: str, lado_max: int = LADO_MAX) -> tuple[bytes, dict]:
    """
    Endereza, recorta y ajusta la foto antes de mandarla a leer.

    La lógica vive en `preparacion.py` porque no toca la base ni la
    configuración: así se puede probar contra fotos reales sin levantar nada
    y sin gastar plan, que es como se encontró que el giro iba al revés.
    """
    try:
        import preparacion
        return preparacion.preparar(ruta, lado_max=lado_max)
    except ImportError:
        return open(ruta, "rb").read(), {"preparada": False,
                                         "motivo": "falta el módulo de preparación"}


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
- Si una celda está vacía, devuelve null. Si está tachada, devuelve null.
- Si NO puedes leer un valor con certeza, devuelve null. Nunca adivines: un null
  explícito vale más que un número inventado.
- El renglón de totales se transcribe con la etiqueta «TOTAL».
- Las casetas pueden traer decimal (1.1, 4.1). Consérvalo tal cual: son dos
  parvadas en la misma caseta física.
- Un renglón de alimento con balance propio y cero aves es un SILO, no una
  caseta: marca es_silo = «si». Suele venir escrito en tinta roja.
- La columna «BLANCO» significa huevo bueno, no huevo de color blanco.
- No sumes, no calcules, no completes. Solo lee.

Sobre la imagen: ya viene enderezada y recortada. **Léela directamente.** No
intentes recortarla, ampliarla ni convertirla con herramientas del sistema:
no están disponibles y cada intento gasta tiempo sin acercarte al dato. Si algo
no se alcanza a leer, esa celda va en null y se acabó — es una respuesta
correcta, no una falla."""

INSTRUCCION = {
    "produccion": "Transcribe el bloque de PRODUCCIÓN: un renglón por caseta, con cajas y "
                  "restos de cada tipo de huevo. Incluye el renglón TOTAL. El bloque derecho "
                  "(YEMA, B1, EXTRA) suele venir corrido o ilegible: si no lo puedes alinear "
                  "con certeza, devuelve null en esas columnas.",
    "existencia": "Transcribe el bloque de EXISTENCIA DE AVES. La edad viene como semana.día "
                  "(por ejemplo 76.6 = semana 76, día 6): transcríbela tal cual.",
    "alimento": "Transcribe el bloque de ALIMENTO. Marca es_silo = «si» en los renglones que "
                "tienen balance de alimento y cero aves, y anota si la tinta es roja o negra.",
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
class ClienteAnthropic:
    """Envoltura mínima sobre el SDK. Se puede sustituir en las pruebas."""

    def __init__(self, api_key=None, modelo="claude-opus-5", esfuerzo="high"):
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

    def leer(self, imagen: bytes, instruccion: str, esquema: dict) -> tuple[dict, dict]:
        r = self.cliente.messages.create(
            model=self.modelo,
            max_tokens=16000,
            thinking={"type": "adaptive"},
            output_config={"effort": self.esfuerzo,
                           "format": {"type": "json_schema", "schema": esquema}},
            system=CONTEXTO,
            messages=[{"role": "user", "content": [
                {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                             "data": base64.b64encode(imagen).decode()}},
                {"type": "text", "text": instruccion},
            ]}])
        texto = next((b.text for b in r.content if b.type == "text"), "{}")
        uso = {"entrada": r.usage.input_tokens, "salida": r.usage.output_tokens}
        return json.loads(texto), uso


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

    Se le pasa la imagen como archivo y se le abre acceso SOLO a esa carpeta y
    SOLO a la herramienta de lectura. Un modelo que está transcribiendo hojas
    de granja no tiene por qué poder tocar la base ni el resto del disco.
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
        import tempfile
        import uuid

        os.makedirs(self.carpeta, exist_ok=True)
        nombre = os.path.join(self.carpeta, f"hoja-{uuid.uuid4().hex}.jpg")
        with open(nombre, "wb") as fh:
            fh.write(imagen)
        try:
            prompt = (f"Lee la imagen del archivo {nombre} y responde el bloque pedido.\n\n"
                      f"{instruccion}")
            cmd = [
                self.binario, "-p", prompt,
                "--output-format", "json",
                "--json-schema", json.dumps(esquema),
                "--system-prompt", CONTEXTO,
                "--add-dir", self.carpeta,
                "--allowedTools", "Read",
                "--setting-sources", "",
                "--disable-slash-commands",
            ]
            if self.modelo:
                cmd += ["--model", self.modelo]
            r = subprocess.run(cmd, capture_output=True, text=True,
                               timeout=self.timeout, env=self._entorno(),
                               cwd=self.carpeta)
            if r.returncode != 0:
                salida = (r.stderr or r.stdout or "")[-400:]
                raise RuntimeError(f"El cliente devolvió código {r.returncode}: {salida}")
            return self._interpretar_sobre(r.stdout)
        finally:
            try:
                os.remove(nombre)
            except OSError:
                pass

    @staticmethod
    def _interpretar_sobre(salida: str) -> tuple[dict, dict]:
        """
        El cliente devuelve un sobre JSON con el resultado adentro. La forma
        exacta puede variar entre versiones, así que se busca el contenido en
        varios lugares en vez de dar por hecha una estructura.
        """
        try:
            sobre = json.loads(salida)
        except json.JSONDecodeError:
            raise RuntimeError(f"El cliente no devolvió JSON: {salida[:300]}")

        if isinstance(sobre, dict) and sobre.get("is_error"):
            raise RuntimeError(f"El cliente reportó un error: {str(sobre)[:300]}")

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
                           ("overloaded", "rate", "timeout", "connection", "529", "500", "503"))
            if not temporal or i == intentos - 1:
                break
            time.sleep(espera * (2 ** i))
    return None, str(ultimo)[:250]


def _comparar(a, b, llave):
    """
    Dos lecturas independientes. Donde coinciden, el valor entra con confianza
    alta; donde difieren, se deja null y se marca la celda. Nunca se escoge
    "la más probable".
    """
    filas_a = {str(f.get(llave)): f for f in (a or [])}
    filas_b = {str(f.get(llave)): f for f in (b or [])}
    salida, discrepancias = [], []
    for etiqueta in sorted(set(filas_a) | set(filas_b), key=lambda x: (x is None, x)):
        fa, fb = filas_a.get(etiqueta), filas_b.get(etiqueta)
        if not fa or not fb:
            discrepancias.append({"fila": etiqueta, "campo": "(renglón completo)",
                                  "a": bool(fa), "b": bool(fb)})
            salida.append(fa or fb)
            continue
        fila = {}
        for campo in fa:
            va, vb = fa.get(campo), fb.get(campo)
            if va == vb:
                fila[campo] = va
            else:
                fila[campo] = None
                discrepancias.append({"fila": etiqueta, "campo": campo, "a": va, "b": vb})
        salida.append(fila)
    return salida, discrepancias


def interpretar(imagen_id: int, cliente=None, doble=None, bloques=None):
    """
    Interpreta una imagen ya guardada. Devuelve un diccionario con el
    encabezado, los cuatro bloques, el costo y las discrepancias.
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
        if doble is None:
            doble = config(cx, "captura.doble_lectura", "true") == "true"

    if cliente is None:
        hay, fuente, nota = credenciales({"api_key": api_key})
        if not hay:
            return {"ok": False, "sin_llave": True, "motivo": nota}
        try:
            # Con llave se usa el SDK; sin llave, el cliente de la maquina, que
            # corre sobre la suscripcion y no genera factura.
            if fuente in ("llave", "llave_ambiente"):
                cliente = ClienteAnthropic(api_key, modelo, esfuerzo)
            else:
                cliente = ClienteClaudeCode(modelo=modelo)
        except ImportError:
            return {"ok": False, "motivo": "Falta instalar el SDK del modelo en el servidor."}
        resultado_fuente = fuente

    datos, notas = preparar_imagen(img["ruta"])
    # `bloques` permite pedir uno solo. Sirve para probar sin pagar los cinco.
    pedidos = [b for b in CAMPOS if not bloques or b in bloques]
    resultado = {"ok": True, "imagen_id": imagen_id, "preparacion": notas,
                 "bloques": {}, "discrepancias": [], "errores": [],
                 "parcial": bool(bloques) and set(pedidos) != set(CAMPOS),
                 "simulado": getattr(cliente, "simulado", False),
                 "fuente": locals().get("resultado_fuente"),
                 "uso": {"entrada": 0, "salida": 0}, "lecturas": 2 if doble else 1}

    def acumular(uso):
        resultado["uso"]["entrada"] += uso.get("entrada", 0)
        resultado["uso"]["salida"] += uso.get("salida", 0)

    # ---- encabezado ----
    enc, error = _con_reintento(lambda: cliente.leer(
        datos, "Lee el encabezado: sección, fecha y firmas.", ESQUEMA_ENCABEZADO))
    if error:
        resultado["errores"].append({"bloque": "encabezado", "error": error})
        resultado["ok"] = False
    else:
        cabeza, uso = enc
        acumular(uso)
        resultado["encabezado"] = cabeza

    # ---- los cuatro bloques ----
    for bloque in pedidos:
        campos = CAMPOS[bloque]
        esquema = {"type": "object", "additionalProperties": False,
                   "properties": {"filas": _celdas(campos)}, "required": ["filas"]}
        lectura1, error = _con_reintento(
            lambda: cliente.leer(datos, INSTRUCCION[bloque], esquema))
        if error:
            resultado["errores"].append({"bloque": bloque, "error": error})
            resultado["ok"] = False
            continue
        d1, uso1 = lectura1
        acumular(uso1)
        filas = d1.get("filas", [])
        if doble:
            lectura2, error2 = _con_reintento(
                lambda: cliente.leer(datos, INSTRUCCION[bloque], esquema))
            if error2:
                resultado["errores"].append({"bloque": bloque, "error": error2})
            else:
                d2, uso2 = lectura2
                acumular(uso2)
                llave = campos[0]
                filas, discrepancias = _comparar(filas, d2.get("filas", []), llave)
                for x in discrepancias:
                    x["bloque"] = bloque
                resultado["discrepancias"].extend(discrepancias)
        resultado["bloques"][bloque] = filas

    resultado["segundos"] = round(time.time() - inicio, 2)
    # Sobre la suscripcion NO hay costo en dolares: lo que se consume es el
    # limite del plan. Poner un importe ahi seria inventar una factura que no
    # existe, asi que se reportan los tokens y el costo queda en null.
    if resultado.get("fuente") == "suscripcion" or getattr(cliente, "fuente", None) == "suscripcion":
        resultado["costo_usd"] = None
        resultado["consumo"] = "plan"
    else:
        resultado["costo_usd"] = round(
            resultado["uso"]["entrada"] / 1e6 * 5 + resultado["uso"]["salida"] / 1e6 * 25, 4)
        resultado["consumo"] = "facturado"
    return resultado


# ================================================================== guardado
MAPA_BLOQUE = {
    "produccion": ("alze.raw_produccion", "etiqueta_caseta", "caseta"),
    "existencia": ("alze.raw_existencia", "etiqueta_caseta", "caseta"),
    "alimento": ("alze.raw_alimento", "etiqueta_caseta", "caseta"),
    "envases": ("alze.raw_envases", "etiqueta_envase", "envase"),
}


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

    with _cx() as cx:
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

        descartadas = set()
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
                descartadas |= {f"{bloque}.{k}" for k in f
                                if k != campo_etiqueta and k not in reales}
                columnas = ["reporte_id", "fila", col_etiqueta] + list(datos)
                valores = [reporte_id, i, f.get(campo_etiqueta)] + list(datos.values())
                cx.execute(f"INSERT INTO {tabla} ({','.join(columnas)}) "
                           f"VALUES ({','.join(['%s'] * len(columnas))})", valores)

        cx.execute("""UPDATE alze.imagen SET estado='procesada', unidad_id=%s,
                      fecha_detectada=%s, reporte_id=%s, confianza=%s
                      WHERE imagen_id=%s""",
                   (seccion, fecha, reporte_id, cabeza.get("confianza"),
                    resultado["imagen_id"]))

        cx.execute("""INSERT INTO alze.interpretacion
            (imagen_id,reporte_id,modelo,lecturas,tokens_entrada,tokens_salida,
             costo_usd,segundos,discrepancias,detalle)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
            (resultado["imagen_id"], reporte_id, config(cx, "modelo.nombre", "claude-opus-5"),
             resultado.get("lecturas", 1), resultado["uso"]["entrada"],
             resultado["uso"]["salida"], resultado.get("costo_usd"),
             resultado.get("segundos"), len(resultado.get("discrepancias", [])),
             json.dumps({"discrepancias": resultado.get("discrepancias", [])[:200],
                         "errores": resultado.get("errores", []),
                         "columnas_descartadas": sorted(descartadas),
                         "preparacion": resultado.get("preparacion", {})})))

        for d in resultado.get("discrepancias", []):
            cx.execute("""INSERT INTO alze.validacion
                (reporte_id,regla,nivel,entidad,mensaje,valor_esperado,valor_hallado)
                VALUES (%s,'R5','warn',%s,%s,%s,%s)""",
                (reporte_id, f"{d.get('bloque')} · renglón {d.get('fila')}",
                 f"Las dos lecturas no coincidieron en «{d.get('campo')}»: se dejó en null",
                 str(d.get("a"))[:80], str(d.get("b"))[:80]))

    return {"ok": True, "reporte_id": reporte_id,
            "discrepancias": len(resultado.get("discrepancias", []))}


def procesar_pendientes(limite=20, cliente=None):
    """Interpreta las imágenes que el receptor dejó en estado 'recibida'."""
    with _cx() as cx:
        ids = [r["imagen_id"] for r in cx.execute(
            "SELECT imagen_id FROM alze.imagen WHERE estado='recibida' "
            "ORDER BY recibida_en LIMIT %s", (limite,)).fetchall()]
    salida = []
    for iid in ids:
        r = interpretar(iid, cliente=cliente)
        if r.get("ok") or r.get("bloques"):
            salida.append({**guardar(r), "imagen_id": iid,
                           "costo_usd": r.get("costo_usd"), "segundos": r.get("segundos")})
        else:
            salida.append({"ok": False, "imagen_id": iid, "motivo": r.get("motivo")})
            with _cx() as cx:
                cx.execute("UPDATE alze.imagen SET nota=%s WHERE imagen_id=%s",
                           ((r.get("motivo") or "")[:300], iid))
    return salida


if __name__ == "__main__":
    for r in procesar_pendientes():
        print(r)
