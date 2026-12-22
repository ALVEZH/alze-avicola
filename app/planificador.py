"""
ALZE — planificador de tareas.

Corre como un servicio aparte del sitio web, con prioridad baja de CPU, para
que interpretar fotos nunca compita con Odoo ni deje lenta la pantalla de
captura. El horario NO vive aquí: vive en `app.tarea`, y se cambia desde la
aplicación. Este proceso solo despierta, pregunta qué toca y lo corre.

Tres cosas que no se rompen:
  * Una tarea nunca se encima consigo misma. El candado es un advisory lock
    de PostgreSQL, así que también funciona si alguien dispara a mano desde
    el sitio mientras el horario está corriendo.
  * Toda corrida deja renglón, incluidas las que se omitieron. Saber que algo
    NO corrió es tan importante como saber que corrió.
  * Si una tarea truena, el planificador sigue vivo. Un error de una corrida
    no puede dejar el sistema sin horario.
"""
import json
import os
import signal
import sys
import time
import traceback
import zlib
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import psycopg
from psycopg.rows import dict_row

DSN = os.environ.get("AVICOLA_DB_DSN") or next(
    l.split("=", 1)[1].strip() for l in open("/opt/avicola/.env", encoding="utf-8")
    if l.startswith("AVICOLA_DB_DSN="))

_seguir = True
# El código de las tareas se carga de la carpeta de este archivo, no de una ruta fija: así el ensayo corre su propia
# copia y no la de producción (antes decía /opt/avicola/app; visto el 22-dic-2026).
_AQUI = os.path.dirname(os.path.abspath(__file__))


def _cx():
    return psycopg.connect(DSN, row_factory=dict_row, autocommit=True)


def config(cx, clave, defecto=None):
    r = cx.execute("SELECT COALESCE(valor,valor_default) v FROM app.configuracion "
                   "WHERE clave=%s", (clave,)).fetchone()
    return r["v"] if r and r["v"] is not None else defecto


def zona(cx):
    try:
        return ZoneInfo(config(cx, "sistema.zona_horaria", "America/Mexico_City"))
    except Exception:
        # Una zona mal escrita no puede dejar el sistema sin horario.
        return ZoneInfo("America/Mexico_City")


# ================================================================== horario
def leer_horas(texto):
    """'07:00, 13:00' -> [(7,0),(13,0)]. Lo que no se entiende se ignora."""
    salida = []
    for parte in (texto or "").replace(";", ",").split(","):
        parte = parte.strip()
        if not parte:
            continue
        try:
            h, m = parte.split(":")
            h, m = int(h), int(m)
        except ValueError:
            continue
        if 0 <= h <= 23 and 0 <= m <= 59:
            salida.append((h, m))
    return sorted(set(salida))


def proxima(tarea, tz, desde=None):
    """Cuándo toca la próxima vez. Devuelve None si la tarea está apagada."""
    if not tarea["activa"]:
        return None
    ahora = (desde or datetime.now(timezone.utc)).astimezone(tz)
    if tarea["modo"] == "intervalo":
        minutos = tarea["intervalo_min"] or 60
        base = tarea["ultima_corrida"]
        if not base:
            return ahora.astimezone(timezone.utc)
        return (base + timedelta(minutes=minutos)).astimezone(timezone.utc)

    horas = leer_horas(tarea["horas"])
    if not horas:
        return None
    hoy = ahora.date()
    for h, m in horas:
        candidato = ahora.replace(hour=h, minute=m, second=0, microsecond=0)
        if candidato > ahora:
            return candidato.astimezone(timezone.utc)
    h, m = horas[0]
    manana = ahora.replace(hour=h, minute=m, second=0, microsecond=0) + timedelta(days=1)
    return manana.astimezone(timezone.utc)


def toca(tarea, tz, ahora=None):
    """
    ¿Le toca correr ahora? Se compara contra la hora programada anterior, no
    contra la siguiente: así una corrida que se perdió por un reinicio corto
    se recupera en el siguiente latido en vez de esperar al día siguiente.
    """
    if not tarea["activa"]:
        return False
    ahora = (ahora or datetime.now(timezone.utc)).astimezone(timezone.utc)
    ultima = tarea["ultima_corrida"]
    if tarea["modo"] == "intervalo":
        if not ultima:
            return True
        return ahora >= ultima + timedelta(minutes=tarea["intervalo_min"] or 60)

    horas = leer_horas(tarea["horas"])
    if not horas:
        return False
    local = ahora.astimezone(tz)
    programadas = [local.replace(hour=h, minute=m, second=0, microsecond=0) for h, m in horas]
    programadas += [p - timedelta(days=1) for p in programadas]
    pasadas = [p for p in programadas if p <= local]
    if not pasadas:
        return False
    ultima_programada = max(pasadas).astimezone(timezone.utc)
    # Una corrida atrasada mas de 12 horas ya no se recupera: se espera a la
    # siguiente. Repetir lecturas viejas consume el plan y no aporta nada.
    #
    # Se compara contra `ahora`, el momento que se recibio, NO contra el reloj
    # del sistema: mezclarlos hacia que la funcion diera respuestas distintas
    # segun el dia en que se preguntara, y eso la volvia imposible de probar.
    if ahora - ultima_programada > timedelta(hours=12):
        return False
    return ultima is None or ultima < ultima_programada


def refrescar_proxima(cx, tarea_id):
    t = cx.execute("SELECT * FROM app.tarea WHERE tarea_id=%s", (tarea_id,)).fetchone()
    if not t:
        return None
    p = proxima(t, zona(cx))
    cx.execute("UPDATE app.tarea SET proxima_corrida=%s WHERE tarea_id=%s", (p, tarea_id))
    return p


# =================================================================== tareas
def _tarea_interpretar(cx, corrida_id):
    """Manda al modelo las fotos que llegaron y todavía no se han leído."""
    sys.path.insert(0, _AQUI)
    import interprete
    limite = int(config(cx, "captura.lote_max", "20") or 20)
    hay, fuente, nota = interprete.credenciales({"api_key": config(cx, "modelo.api_key")})
    if not hay:
        return {"procesadas": 0, "fallidas": 0,
                "mensaje": f"{nota} No se leyó ninguna foto y ninguna se perdió.",
                "detalle": {"sin_llave": True}}
    resultados = interprete.procesar_pendientes(limite=limite)
    # Que quede en la bitacora con que credencial corrio: la suscripcion y la
    # llave de API se facturan distinto, y despues nadie se acuerda.
    ok = [r for r in resultados if r.get("ok")]
    mal = [r for r in resultados if not r.get("ok")]
    costo = sum(r.get("costo_usd") or 0 for r in resultados)
    for r in ok:
        cx.execute("UPDATE alze.interpretacion SET disparada_por=COALESCE(disparada_por,%s) "
                   "WHERE imagen_id=%s", (f"corrida {corrida_id}", r["imagen_id"]))
    return {"procesadas": len(ok), "fallidas": len(mal), "costo_usd": round(costo, 4),
            "mensaje": (f"{len(ok)} foto(s) transcritas, {len(mal)} sin poder leerse."
                        if resultados else "No había fotos pendientes."),
            "detalle": {"resultados": resultados[:50]}}


def _tarea_alertas(cx, corrida_id):
    """Evalúa las alertas encendidas. No cuesta: sale por Evolution."""
    sys.path.insert(0, _AQUI)
    import alertas
    r = alertas.revisar()
    partes = [f"{r['evaluadas']} evaluada(s)", f"{r['disparadas']} disparada(s)"]
    if r["enviadas"]:
        partes.append(f"{r['enviadas']} enviada(s)")
    if r.get("fallidas"):
        partes.append(f"{r['fallidas']} sin entregar")
    if r["simuladas"]:
        partes.append(f"{r['simuladas']} simulada(s)")
    if r.get("en_silencio"):
        partes.append(f"{r['en_silencio']} en espera por el horario de silencio")
    if r["repetidas"]:
        partes.append(f"{r['repetidas']} ya avisada(s), no se repiten")
    return {"procesadas": r["enviadas"] + r["simuladas"], "fallidas": r.get("fallidas", 0),
            "mensaje": " · ".join(partes), "detalle": r}


def _tarea_patrones(cx, corrida_id):
    """
    Mide los patrones cada noche (plan de alertas, fase 5, TODO W54): hasta ayer, con la ventana de
    patrones.ventana_dias. Sólo escribe en las tablas de patrones; lo que ven arriba es sólo lo de las secciones
    encendidas, así que medir no le prende un número a nadie que no lo haya pedido.
    """
    sys.path.insert(0, _AQUI)
    import patrones
    r = patrones.medir(cx, por="tarea nocturna")
    return {"procesadas": r["total"], "fallidas": 0,
            "mensaje": f"Medido del {r['desde']} al {r['hasta']}: {r['total']} patrón(es) en sombra.",
            "detalle": {k: r[k] for k in ("desde", "hasta", "total", "dias") if k in r}}


def _tarea_bitacora(cx, corrida_id):
    """
    Verifica la cadena de la bitácora cada noche (TODO W51). Si no cuadra, la corrida queda en ERROR con el renglón
    donde se rompió, a la vista en Tareas; y el resumen para Dirección lo dice al día siguiente.
    """
    sys.path.insert(0, _AQUI)
    import bitacora
    r = bitacora.verificar(cx)
    if not r["integra"]:
        raise RuntimeError(r["mensaje"])
    return {"procesadas": r["renglones"], "fallidas": 0, "mensaje": r["mensaje"],
            "detalle": {"ultimo": r["ultimo"], "huella": r["huella"]}}


TAREAS = {"interpretar_imagenes": _tarea_interpretar,
          "revisar_alertas": _tarea_alertas,
          "medir_patrones": _tarea_patrones,
          "verificar_bitacora": _tarea_bitacora}


# ================================================================ ejecución
def _llave(tarea_id):
    """Un entero estable por tarea, para el advisory lock."""
    return zlib.crc32(tarea_id.encode()) - 2 ** 31


def ejecutar_tarea(tarea_id, disparada_por="horario"):
    """
    Corre una tarea con candado. Si ya está corriendo, deja renglón de
    'omitida' y se retira: nunca se encima consigo misma.
    """
    with _cx() as cx:
        tarea = cx.execute("SELECT * FROM app.tarea WHERE tarea_id=%s", (tarea_id,)).fetchone()
        if not tarea:
            return {"ok": False, "motivo": f"La tarea «{tarea_id}» no existe."}
        if tarea_id not in TAREAS:
            return {"ok": False, "motivo": f"La tarea «{tarea_id}» no tiene código que la ejecute."}

    candado = _cx()          # conexión aparte: el lock vive mientras ella viva
    try:
        tomado = candado.execute("SELECT pg_try_advisory_lock(%s) t",
                                 (_llave(tarea_id),)).fetchone()["t"]
        if not tomado:
            with _cx() as cx:
                cx.execute("""INSERT INTO app.tarea_corrida
                    (tarea_id,fin,segundos,estado,disparada_por,mensaje)
                    VALUES (%s,now(),0,'omitida',%s,%s)""",
                    (tarea_id, disparada_por,
                     "Ya había una corrida en curso: esta se omitió para no encimarse."))
            return {"ok": False, "omitida": True,
                    "motivo": "Ya hay una corrida en curso de esta tarea."}

        with _cx() as cx:
            corrida_id = cx.execute("""INSERT INTO app.tarea_corrida
                (tarea_id,estado,disparada_por) VALUES (%s,'corriendo',%s)
                RETURNING corrida_id""", (tarea_id, disparada_por)).fetchone()["corrida_id"]

        inicio = time.time()
        try:
            with _cx() as cx:
                res = TAREAS[tarea_id](cx, corrida_id) or {}
            estado, mensaje = "ok", res.get("mensaje")
        except Exception:
            res, estado = {}, "error"
            mensaje = traceback.format_exc()[-900:]

        segundos = round(time.time() - inicio, 2)
        with _cx() as cx:
            cx.execute("""UPDATE app.tarea_corrida SET fin=now(), segundos=%s, estado=%s,
                          procesadas=%s, fallidas=%s, costo_usd=%s, mensaje=%s, detalle=%s
                          WHERE corrida_id=%s""",
                       (segundos, estado, res.get("procesadas", 0), res.get("fallidas", 0),
                        res.get("costo_usd"), (mensaje or "")[:2000],
                        json.dumps(res.get("detalle", {}), default=str), corrida_id))
            cx.execute("UPDATE app.tarea SET ultima_corrida=now(), ultimo_estado=%s "
                       "WHERE tarea_id=%s", (estado, tarea_id))
            refrescar_proxima(cx, tarea_id)
        return {"ok": estado == "ok", "corrida_id": corrida_id, "estado": estado,
                "procesadas": res.get("procesadas", 0), "fallidas": res.get("fallidas", 0),
                "segundos": segundos, "mensaje": mensaje}
    finally:
        try:
            candado.execute("SELECT pg_advisory_unlock(%s)", (_llave(tarea_id),))
        except Exception:
            pass
        candado.close()


# ==================================================================== ciclo
def _parar(*_):
    global _seguir
    _seguir = False


def ciclo(una_vuelta=False):
    signal.signal(signal.SIGTERM, _parar)
    signal.signal(signal.SIGINT, _parar)
    print("planificador: en marcha", flush=True)
    while _seguir:
        try:
            with _cx() as cx:
                tz = zona(cx)
                latido = int(config(cx, "tareas.latido_seg", "60") or 60)
                tareas = cx.execute("SELECT * FROM app.tarea ORDER BY orden").fetchall()
                pendientes = [t for t in tareas if toca(t, tz)]
                for t in tareas:
                    refrescar_proxima(cx, t["tarea_id"])
            for t in pendientes:
                print(f"planificador: corre {t['tarea_id']}", flush=True)
                r = ejecutar_tarea(t["tarea_id"], "horario")
                print(f"planificador: {t['tarea_id']} -> {r}", flush=True)
        except Exception:
            # Un error de una corrida no puede dejar el sistema sin horario.
            print("planificador: error en el ciclo\n" + traceback.format_exc(), flush=True)
            latido = 60
        if una_vuelta:
            return
        for _ in range(max(1, latido)):
            if not _seguir:
                break
            time.sleep(1)
    print("planificador: detenido", flush=True)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        print(ejecutar_tarea(sys.argv[1], "consola"))
    else:
        ciclo()
