"""
ALZE — alertas por WhatsApp.

Salen por la instancia de Evolution que ya está pagada: no cuestan un peso.

Dos reglas hacen que sirvan en vez de estorbar:

  * **No se repiten.** Cada alerta calcula una «huella» de la condición que la
    disparó. Mientras esa huella no cambie, no se vuelve a mandar. Una alerta
    repetida se ignora, y una alerta ignorada no sirve para nada.
  * **Se pueden simular.** En modo simulación se evalúan y se redactan, pero
    no se mandan. Así se ve qué saldría antes de interrumpirle el día a nadie.

Y nacen apagadas, porque encender una alerta es decidir a quién se le va a
interrumpir el día.
"""
import os
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import psycopg
from psycopg.rows import dict_row

DSN = os.environ.get("AVICOLA_DB_DSN") or next(
    l.split("=", 1)[1].strip() for l in open("/opt/avicola/.env", encoding="utf-8")
    if l.startswith("AVICOLA_DB_DSN="))


def _cx():
    return psycopg.connect(DSN, row_factory=dict_row, autocommit=True)


def config(cx, clave, defecto=None):
    r = cx.execute("SELECT COALESCE(valor,valor_default) v FROM app.configuracion "
                   "WHERE clave=%s", (clave,)).fetchone()
    return r["v"] if r and r["v"] is not None else defecto


def _num(cx, clave, defecto):
    try:
        return float(config(cx, clave, str(defecto)) or defecto)
    except ValueError:
        return float(defecto)


# =================================================================== reglas
def _unidad_sin_reportar(cx, alerta, hoy):
    """A cierta hora, ¿qué unidad activa todavía no manda su reporte?"""
    hora = (alerta["umbral"] or "11:00").strip()
    tz = ZoneInfo(config(cx, "sistema.zona_horaria", "America/Mexico_City"))
    ahora = datetime.now(timezone.utc).astimezone(tz)
    try:
        h, m = (int(x) for x in hora.split(":"))
    except ValueError:
        return []
    if (ahora.hour, ahora.minute) < (h, m):
        return []          # todavía no es la hora: nadie va tarde
    faltan = cx.execute("""
        SELECT d.unidad_id, d.nombre FROM alze.dim_unidad d
        WHERE d.activa AND NOT EXISTS (
          SELECT 1 FROM alze.reporte r WHERE r.unidad_id = d.unidad_id AND r.fecha = %s)
        ORDER BY d.unidad_id""", (hoy,)).fetchall()
    if not faltan:
        return []
    nombres = ", ".join(f["unidad_id"] for f in faltan)
    return [{
        "huella": f"sin_reportar|{hoy}|{nombres}",
        "mensaje": (f"⚠️ *Sin reporte del {hoy:%d/%m}*\n\n"
                    f"A las {hora} todavía no llega el reporte de: *{nombres}*.\n"
                    f"Son {len(faltan)} de "
                    f"{cx.execute('SELECT count(*) c FROM alze.dim_unidad WHERE activa').fetchone()['c']} "
                    "unidades activas."),
    }]


def _mortalidad_alta(cx, alerta, hoy):
    umbral = float(alerta["umbral"] or 0.15)
    filas = cx.execute("""
        SELECT unidad_id, parvada, mortalidad, pct_mortalidad, fecha
        FROM alze.v_universo
        WHERE fecha >= %s - 1 AND pct_mortalidad > %s
        ORDER BY pct_mortalidad DESC LIMIT 10""", (hoy, umbral)).fetchall()
    if not filas:
        return []
    detalle = "\n".join(
        f"· {f['unidad_id']} parvada {f['parvada']}: {f['mortalidad']} aves "
        f"({f['pct_mortalidad']}%) el {f['fecha']:%d/%m}" for f in filas)
    huella = "mortalidad|" + "|".join(
        f"{f['unidad_id']}-{f['parvada']}-{f['fecha']}" for f in filas)
    return [{
        "huella": huella,
        "mensaje": (f"🔴 *Mortalidad arriba de {umbral}%*\n\n{detalle}\n\n"
                    "_Dato provisional si el reporte todavía no está firmado._"),
    }]


def _consumo_fuera_de_rango(cx, alerta, hoy):
    """
    Se compara cada parvada contra SU PROPIO promedio, no contra un estándar:
    cada parvada come distinto según su edad y su raza, y no hay curva cargada.
    """
    tolerancia = float(alerta["umbral"] or 25)
    filas = cx.execute("""
        WITH reciente AS (
            SELECT unidad_id, parvada, fecha, alimento_kg, ex_final,
                   alimento_kg * 1000.0 / NULLIF(ex_final,0) g_ave
            FROM alze.v_universo
            WHERE fecha >= %s - 30 AND alimento_kg IS NOT NULL AND ex_final > 0
        ), prom AS (
            SELECT unidad_id, parvada, avg(g_ave) media, count(*) dias
            FROM reciente GROUP BY unidad_id, parvada HAVING count(*) >= 3
        )
        SELECT r.unidad_id, r.parvada, r.fecha, round(r.g_ave,1) g_ave,
               round(p.media,1) media,
               round((r.g_ave - p.media) / p.media * 100, 1) desvio
        FROM reciente r JOIN prom p
          ON p.unidad_id = r.unidad_id AND p.parvada = r.parvada
        WHERE r.fecha = %s AND abs((r.g_ave - p.media) / p.media * 100) > %s
        ORDER BY abs((r.g_ave - p.media) / p.media * 100) DESC LIMIT 10""",
        (hoy, hoy, tolerancia)).fetchall()
    if not filas:
        return []
    detalle = "\n".join(
        f"· {f['unidad_id']} parvada {f['parvada']}: {f['g_ave']} g/ave "
        f"(su promedio es {f['media']}, {f['desvio']:+}%)" for f in filas)
    return [{
        "huella": "consumo|" + "|".join(f"{f['unidad_id']}-{f['parvada']}-{f['fecha']}"
                                        for f in filas),
        "mensaje": (f"🟠 *Consumo fuera de rango* (más de {tolerancia}% contra su propio "
                    f"promedio)\n\n{detalle}"),
    }]


def _receptor_mudo(cx, alerta, hoy):
    horas = float(alerta["umbral"] or 24)
    ultimo = config(cx, "evolution.ultimo_contacto")
    if not ultimo:
        return [{"huella": "receptor|nunca",
                 "mensaje": ("⚠️ *El receptor nunca ha recibido nada*\n\n"
                             "Evolution no ha mandado un solo aviso. Falta apuntar el webhook "
                             "a http://10.0.0.9:8070/webhook/evolution con el evento "
                             "MESSAGES_UPSERT.")}]
    try:
        desde = datetime.fromisoformat(ultimo)
    except ValueError:
        return []
    pasadas = (datetime.now(timezone.utc) - desde).total_seconds() / 3600
    if pasadas < horas:
        return []
    return [{
        "huella": f"receptor|{desde:%Y-%m-%d %H}",
        "mensaje": (f"⚠️ *El receptor lleva {pasadas:.0f} horas sin recibir nada*\n\n"
                    f"El último aviso de Evolution fue el {desde:%d/%m a las %H:%M} UTC.\n"
                    "Si está caído, las fotos de esas horas se pierden: WhatsApp cifra los "
                    "medios y las ligas expiran."),
    }]


REGLAS = {
    "unidad_sin_reportar": _unidad_sin_reportar,
    "mortalidad_alta": _mortalidad_alta,
    "consumo_fuera_de_rango": _consumo_fuera_de_rango,
    "receptor_mudo": _receptor_mudo,
}


# ==================================================================== envío
def en_silencio(cx, ahora=None):
    """¿Estamos en la franja de no molestar?"""
    tz = ZoneInfo(config(cx, "sistema.zona_horaria", "America/Mexico_City"))
    ahora = (ahora or datetime.now(timezone.utc)).astimezone(tz)
    def hm(clave, defecto):
        try:
            h, m = (int(x) for x in (config(cx, clave, defecto) or defecto).split(":"))
            return h * 60 + m
        except ValueError:
            return None
    desde, hasta = hm("alertas.silencio_desde", "21:00"), hm("alertas.silencio_hasta", "06:00")
    if desde is None or hasta is None:
        return False
    minuto = ahora.hour * 60 + ahora.minute
    return minuto >= desde or minuto < hasta if desde > hasta else desde <= minuto < hasta


def mandar(cx, destino, mensaje):
    """Manda por Evolution. Devuelve (entregada, respuesta)."""
    import httpx
    url = config(cx, "evolution.url")
    instancia = config(cx, "evolution.instancia")
    llave = config(cx, "evolution.api_key")
    if not (url and instancia and llave):
        return False, "Falta configurar la URL, la instancia o la llave de Evolution."
    try:
        r = httpx.post(f"{url.rstrip('/')}/message/sendText/{instancia}",
                       headers={"apikey": llave, "Content-Type": "application/json"},
                       json={"number": destino, "text": mensaje}, timeout=30)
        return r.status_code < 400, f"{r.status_code}: {r.text[:200]}"
    except Exception as exc:
        return False, f"No se pudo contactar a Evolution: {str(exc)[:200]}"


def revisar(hoy=None, forzar_envio=False):
    """
    Evalúa las alertas encendidas y manda lo que corresponda.
    Devuelve un resumen para la bitácora de la tarea.
    """
    hoy = hoy or date.today()
    resultado = {"evaluadas": 0, "disparadas": 0, "enviadas": 0, "simuladas": 0,
                 "repetidas": 0, "detalle": []}
    with _cx() as cx:
        solo_simular = (config(cx, "alertas.solo_simular", "true") == "true") and not forzar_envio
        destino_gral = config(cx, "alertas.destino")
        silencio = en_silencio(cx)

        for alerta in cx.execute("SELECT * FROM app.alerta WHERE activa ORDER BY orden"):
            resultado["evaluadas"] += 1
            regla = REGLAS.get(alerta["alerta_id"])
            if not regla:
                continue
            try:
                casos = regla(cx, alerta, hoy)
            except Exception as exc:
                resultado["detalle"].append(
                    {"alerta": alerta["alerta_id"], "error": str(exc)[:200]})
                continue

            for caso in casos:
                resultado["disparadas"] += 1
                ya = cx.execute("""SELECT 1 FROM app.alerta_enviada
                                   WHERE alerta_id=%s AND huella=%s
                                     AND momento > now() - interval '7 days'
                                   LIMIT 1""",
                                (alerta["alerta_id"], caso["huella"])).fetchone()
                if ya:
                    resultado["repetidas"] += 1
                    continue

                destino = alerta["destino"] or destino_gral
                if solo_simular or silencio or not destino:
                    motivo = ("modo simulación" if solo_simular else
                              "horario de silencio" if silencio else "sin destinatario")
                    cx.execute("""INSERT INTO app.alerta_enviada
                        (alerta_id,huella,destino,mensaje,simulada,entregada,respuesta)
                        VALUES (%s,%s,%s,%s,TRUE,FALSE,%s)""",
                        (alerta["alerta_id"], caso["huella"], destino, caso["mensaje"],
                         f"No se mandó: {motivo}"))
                    resultado["simuladas"] += 1
                    resultado["detalle"].append({"alerta": alerta["alerta_id"],
                                                 "simulada": motivo})
                    continue

                entregada, respuesta = mandar(cx, destino, caso["mensaje"])
                cx.execute("""INSERT INTO app.alerta_enviada
                    (alerta_id,huella,destino,mensaje,simulada,entregada,respuesta)
                    VALUES (%s,%s,%s,%s,FALSE,%s,%s)""",
                    (alerta["alerta_id"], caso["huella"], destino, caso["mensaje"],
                     entregada, respuesta))
                resultado["enviadas"] += 1 if entregada else 0
                resultado["detalle"].append({"alerta": alerta["alerta_id"],
                                             "entregada": entregada, "respuesta": respuesta})
    return resultado
