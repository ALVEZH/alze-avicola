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


# ------------------------------------------------- reglas con la información
# (27/28-nov-2026) Las de arriba vigilan; éstas cuentan. Cada una devuelve,
# además del mensaje que trae de fábrica, un diccionario «datos» con el que
# la plantilla editable de la alerta puede redactar el mensaje a su gusto.
def _tz(cx):
    return ZoneInfo(config(cx, "sistema.zona_horaria", "America/Mexico_City"))


def _ahora(cx):
    return datetime.now(timezone.utc).astimezone(_tz(cx))


def _secciones(cx):
    return cx.execute("""SELECT unidad_id, nombre FROM alze.dim_unidad
                         WHERE activa AND tipo = 'produccion'
                         ORDER BY length(unidad_id), unidad_id""").fetchall()


def _n(v):
    return f"{int(v):,}" if v is not None else "—"


def _resumen_diario(cx, alerta, hoy):
    """Por sección, el día anterior: piezas, % de postura, mortalidad; y quién no mandó hoja."""
    dia = hoy - timedelta(days=1)
    # El % de postura sólo con las casetas que traen piezas Y aves (como el
    # Reporte): sumar piezas de todas y aves de algunas da más de 100 %.
    filas = cx.execute("""
        SELECT unidad_id, unidad, sum(piezas_total) piezas, sum(mortalidad) muertas,
               sum(piezas_total) FILTER (WHERE ex_final > 0 AND piezas_total IS NOT NULL) piezas_con_aves,
               sum(ex_final) FILTER (WHERE ex_final > 0 AND piezas_total IS NOT NULL) aves
        FROM alze.v_universo WHERE fecha = %s GROUP BY unidad_id, unidad
        ORDER BY length(unidad_id), unidad_id""", (dia,)).fetchall()
    secciones = _secciones(cx)
    con = {f["unidad_id"] for f in filas}
    sin = [s["unidad_id"] for s in secciones if s["unidad_id"] not in con]
    if not filas and not secciones:
        return []
    lineas, tot_p, tot_pa, tot_a, tot_m = [], 0, 0, 0, 0
    for f in filas:
        pct = (round(float(f["piezas_con_aves"]) / float(f["aves"]) * 100, 1)
               if f["piezas_con_aves"] is not None and f["aves"] else None)
        lineas.append(f"· *{f['unidad_id']}* {f['unidad'] or ''}: {_n(f['piezas'])} piezas"
                      f"{f' · {pct}%' if pct is not None else ''} · {_n(f['muertas'])} muertas")
        tot_p += f["piezas"] or 0
        tot_pa += f["piezas_con_aves"] or 0
        tot_a += f["aves"] or 0
        tot_m += f["muertas"] or 0
    detalle = "\n".join(lineas) if lineas else "Ninguna sección mandó hoja."
    if lineas:
        pct_t = round(float(tot_pa) / float(tot_a) * 100, 1) if tot_a else None
        detalle += (f"\n\n*Total:* {_n(tot_p)} piezas{f' · {pct_t}%' if pct_t is not None else ''}"
                    f" · {_n(tot_m)} muertas")
    sin_hoja = (f"Sin hoja: *{', '.join(sin)}* ({len(sin)} de {len(secciones)})." if sin
                else "Todas las secciones mandaron hoja.")
    datos = {"fecha": f"{dia:%d/%m/%Y}", "detalle": detalle, "sin_hoja": sin_hoja,
             "piezas": _n(tot_p), "muertas": _n(tot_m), "secciones_con_hoja": len(con),
             "secciones": len(secciones)}
    return [{"huella": f"resumen|{dia}", "datos": datos,
             "mensaje": f"📋 *Producción del {datos['fecha']}*\n\n{detalle}\n\n{sin_hoja}"}]


def _seccion_sin_hoja(cx, alerta, hoy):
    """Como unidad_sin_reportar, pero sólo secciones de producción y con la hora de la alerta."""
    hora = (alerta.get("hora") or "").strip() or _ahora(cx).strftime("%H:%M")
    secciones = _secciones(cx)
    con = {r["unidad_id"] for r in cx.execute(
        "SELECT DISTINCT unidad_id FROM alze.reporte WHERE fecha = %s AND estado <> 'rechazado'",
        (hoy,)).fetchall()}
    faltan = [s["unidad_id"] for s in secciones if s["unidad_id"] not in con]
    if not faltan:
        return []
    datos = {"fecha": f"{hoy:%d/%m}", "hora": hora, "secciones": ", ".join(faltan),
             "n": len(faltan), "total": len(secciones)}
    return [{"huella": f"sin_hoja|{hoy}|{','.join(faltan)}", "datos": datos,
             "mensaje": (f"⚠️ *Sin hoja del {datos['fecha']}*\n\nA las {hora} todavía no llega la hoja de: "
                         f"*{datos['secciones']}*.\nSon {len(faltan)} de {len(secciones)} secciones de producción.")}]


def _postura_baja(cx, alerta, hoy):
    """Sección cuya postura del día anterior cae más de N puntos contra sus 7 días previos."""
    puntos = float(alerta.get("umbral") or 5)
    dia = hoy - timedelta(days=1)
    filas = cx.execute("""
        WITH d AS (SELECT unidad_id, sum(piezas_total) p, sum(ex_final) a FROM alze.v_universo
                   WHERE fecha = %s AND piezas_total IS NOT NULL AND ex_final > 0 GROUP BY 1),
             h AS (SELECT unidad_id, sum(piezas_total) p, sum(ex_final) a FROM alze.v_universo
                   WHERE fecha BETWEEN %s - 7 AND %s - 1 AND piezas_total IS NOT NULL AND ex_final > 0
                   GROUP BY 1)
        SELECT d.unidad_id, round(d.p * 100.0 / d.a, 1) hoy, round(h.p * 100.0 / h.a, 1) antes
        FROM d JOIN h USING (unidad_id)
        WHERE d.a > 0 AND h.a > 0 AND (h.p * 100.0 / h.a - d.p * 100.0 / d.a) > %s
        ORDER BY (h.p * 100.0 / h.a - d.p * 100.0 / d.a) DESC""", (dia, dia, dia, puntos)).fetchall()
    if not filas:
        return []
    detalle = "\n".join(f"· *{f['unidad_id']}*: {f['hoy']}% de postura (venía en {f['antes']}%)"
                        for f in filas)
    datos = {"fecha": f"{dia:%d/%m/%Y}", "detalle": detalle, "puntos": puntos, "n": len(filas)}
    return [{"huella": "postura|" + "|".join(f"{f['unidad_id']}-{dia}" for f in filas), "datos": datos,
             "mensaje": f"🟠 *Postura baja el {datos['fecha']}* (más de {puntos:g} puntos abajo de sus 7 días)\n\n{detalle}"}]


def _caida_produccion(cx, alerta, hoy):
    """Piezas del día anterior contra el mismo día de la semana pasada."""
    pct = float(alerta.get("umbral") or 15)
    dia = hoy - timedelta(days=1)
    filas = cx.execute("""
        WITH d AS (SELECT unidad_id, sum(piezas_total) p FROM alze.v_universo
                   WHERE fecha = %s AND piezas_total IS NOT NULL GROUP BY 1),
             s AS (SELECT unidad_id, sum(piezas_total) p FROM alze.v_universo
                   WHERE fecha = %s - 7 AND piezas_total IS NOT NULL GROUP BY 1)
        SELECT d.unidad_id, d.p hoy, s.p antes, round((s.p - d.p) * 100.0 / s.p, 1) caida
        FROM d JOIN s USING (unidad_id)
        WHERE s.p > 0 AND (s.p - d.p) * 100.0 / s.p > %s
        ORDER BY 4 DESC""", (dia, dia, pct)).fetchall()
    if not filas:
        return []
    detalle = "\n".join(f"· *{f['unidad_id']}*: {_n(f['hoy'])} piezas, {f['caida']}% menos que el "
                        f"{(dia - timedelta(days=7)):%d/%m} ({_n(f['antes'])})" for f in filas)
    datos = {"fecha": f"{dia:%d/%m/%Y}", "detalle": detalle, "pct": pct, "n": len(filas)}
    return [{"huella": "caida|" + "|".join(f"{f['unidad_id']}-{dia}" for f in filas), "datos": datos,
             "mensaje": f"🔻 *Caída de producción el {datos['fecha']}* (más de {pct:g}% contra la semana pasada)\n\n{detalle}"}]


def _gasto_lectura(cx, alerta, hoy):
    """Lo gastado en la API por las hojas de hoy, contra el tope."""
    tope = float(alerta.get("umbral") or _num(cx, "captura.costo_aviso_usd", 5))
    zona = config(cx, "sistema.zona_horaria", "America/Mexico_City")
    r = cx.execute("""SELECT coalesce(sum(costo_usd), 0) usd, count(*) n FROM alze.interpretacion
                      WHERE (corrida_en AT TIME ZONE %s)::date = %s AND costo_usd > 0""",
                   (zona, hoy)).fetchone()
    usd = float(r["usd"] or 0)
    if usd <= tope:
        return []
    datos = {"fecha": f"{hoy:%d/%m/%Y}", "usd": f"{usd:.2f}", "hojas": r["n"], "tope": f"{tope:g}"}
    return [{"huella": f"gasto|{hoy}", "datos": datos,
             "mensaje": (f"💲 *Gasto de lectura del {datos['fecha']}: {datos['usd']} USD*\n\n"
                         f"{r['n']} hoja(s) leídas por la API; el tope es {datos['tope']} USD.")}]


def _hojas_sin_cotejar(cx, alerta, hoy):
    """Hojas leídas hace más de N días que nadie ha cotejado."""
    dias = int(float(alerta.get("umbral") or 3))
    filas = cx.execute("""SELECT reporte_id, unidad_id, fecha FROM alze.reporte
                          WHERE cotejado_en IS NULL AND estado NOT IN ('validado', 'rechazado')
                            AND fecha < %s - %s
                          ORDER BY fecha, unidad_id""", (hoy, dias)).fetchall()
    if not filas:
        return []
    por_dia = {}
    for f in filas:
        por_dia.setdefault(f["fecha"], []).append(f["unidad_id"])
    detalle = "\n".join(f"· {d:%d/%m}: {', '.join(u)}" for d, u in sorted(por_dia.items())[:14])
    if len(por_dia) > 14:
        detalle += f"\n· … y {len(por_dia) - 14} día(s) más"
    datos = {"fecha": f"{hoy:%d/%m/%Y}", "n": len(filas), "dias": dias, "detalle": detalle}
    return [{"huella": f"cotejar|{hoy}", "datos": datos,
             "mensaje": (f"📝 *{len(filas)} hoja(s) llevan más de {dias} días sin cotejar*\n\n{detalle}"
                         "\n\nSe cotejan en Dudas.")}]


REGLAS = {
    "unidad_sin_reportar": _unidad_sin_reportar,
    "mortalidad_alta": _mortalidad_alta,
    "consumo_fuera_de_rango": _consumo_fuera_de_rango,
    "receptor_mudo": _receptor_mudo,
    "resumen_diario": _resumen_diario,
    "seccion_sin_hoja": _seccion_sin_hoja,
    "postura_baja": _postura_baja,
    "caida_produccion": _caida_produccion,
    "gasto_lectura": _gasto_lectura,
    "hojas_sin_cotejar": _hojas_sin_cotejar,
}

LETRAS_DIA = "LMXJVSD"


def toca(alerta, ahora):
    """¿Se evalúa ahora? Según sus días (L,M,X,J,V,S,D) y su hora («a partir de»)."""
    dias = [d for d in (alerta.get("dias") or "L,M,X,J,V,S,D").replace(" ", "").upper().split(",") if d]
    if dias and LETRAS_DIA[ahora.weekday()] not in dias:
        return False
    hora = (alerta.get("hora") or "").strip()
    if not hora:
        return True
    try:
        h, m = (int(x) for x in hora.split(":"))
    except ValueError:
        return True
    return (ahora.hour, ahora.minute) >= (h, m)


class _Datos(dict):
    """Un marcador que la regla no trae se queda escrito, no truena el mensaje."""
    def __missing__(self, k):
        return "{" + k + "}"


def redactar(alerta, caso, pie=""):
    """El mensaje: la plantilla editable de la alerta con sus marcadores, o el texto de la regla."""
    plantilla = (alerta.get("plantilla") or "").strip()
    datos = caso.get("datos") or {}
    texto = caso["mensaje"]
    if plantilla and datos:
        try:
            texto = plantilla.format_map(_Datos(datos))
        except (ValueError, IndexError):
            texto = caso["mensaje"]
    return texto + (f"\n\n{pie.strip()}" if (pie or "").strip() else "")


def destinos_de(alerta, general):
    """Los destinatarios: los propios de la alerta (uno o varios, con coma), o el general."""
    txt = (alerta.get("destinos") or alerta.get("destino") or general or "")
    return [d.strip() for d in txt.split(",") if d.strip()]


def vista_previa(alerta_id, hoy=None):
    """Redacta lo que mandaría la alerta para ese día, sin guardar ni mandar nada."""
    with _cx() as cx:
        alerta = cx.execute("SELECT * FROM app.alerta WHERE alerta_id=%s", (alerta_id,)).fetchone()
        regla = REGLAS.get(alerta_id)
        if not alerta or not regla:
            return None
        hoy = hoy or _ahora(cx).date()
        pie = config(cx, "alertas.pie", "") or ""
        casos = regla(cx, alerta, hoy)
        return {"alerta": alerta, "hoy": hoy, "destinos": destinos_de(alerta, config(cx, "alertas.destino")),
                "mensajes": [redactar(alerta, c, pie) for c in casos]}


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
    resultado = {"evaluadas": 0, "disparadas": 0, "enviadas": 0, "simuladas": 0,
                 "repetidas": 0, "fuera_de_horario": 0, "detalle": []}
    with _cx() as cx:
        ahora = _ahora(cx)
        hoy = hoy or ahora.date()
        solo_simular = (config(cx, "alertas.solo_simular", "true") == "true") and not forzar_envio
        destino_gral = config(cx, "alertas.destino")
        pie = config(cx, "alertas.pie", "") or ""
        silencio = en_silencio(cx)

        for alerta in cx.execute("SELECT * FROM app.alerta WHERE activa ORDER BY orden"):
            regla = REGLAS.get(alerta["alerta_id"])
            if not regla:
                continue
            if not toca(alerta, ahora):
                resultado["fuera_de_horario"] += 1
                continue
            resultado["evaluadas"] += 1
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

                mensaje = redactar(alerta, caso, pie)
                destinos = destinos_de(alerta, destino_gral)
                if solo_simular or silencio or not destinos:
                    motivo = ("modo simulación" if solo_simular else
                              "horario de silencio" if silencio else "sin destinatario")
                    cx.execute("""INSERT INTO app.alerta_enviada
                        (alerta_id,huella,destino,mensaje,simulada,entregada,respuesta)
                        VALUES (%s,%s,%s,%s,TRUE,FALSE,%s)""",
                        (alerta["alerta_id"], caso["huella"], ", ".join(destinos) or None, mensaje,
                         f"No se mandó: {motivo}"))
                    resultado["simuladas"] += 1
                    resultado["detalle"].append({"alerta": alerta["alerta_id"],
                                                 "simulada": motivo})
                    continue

                for destino in destinos:
                    entregada, respuesta = mandar(cx, destino, mensaje)
                    cx.execute("""INSERT INTO app.alerta_enviada
                        (alerta_id,huella,destino,mensaje,simulada,entregada,respuesta)
                        VALUES (%s,%s,%s,%s,FALSE,%s,%s)""",
                        (alerta["alerta_id"], caso["huella"], destino, mensaje,
                         entregada, respuesta))
                    resultado["enviadas"] += 1 if entregada else 0
                    resultado["detalle"].append({"alerta": alerta["alerta_id"], "destino": destino,
                                                 "entregada": entregada, "respuesta": respuesta})
    return resultado
