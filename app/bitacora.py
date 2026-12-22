"""
La bitácora (app.auditoria) se verifica aquí: recorre los renglones en orden y, para cada uno, recalcula su huella en
Python —no con la función de la base— y comprueba que apunte a la del anterior.

Una sola fuente de verdad para tres usos (plan de alertas, fase 5, 22-dic-2026, TODO W51):
  * herramientas/verificar_bitacora.py, el guion de consola;
  * la tarea nocturna «verificar_bitacora» del planificador, que queda en error si la cadena no cuadra;
  * el resumen para Dirección, que lleva cada mañana la última huella fuera de la base. Es lo que permite notar que
    se borraron los últimos renglones: la cadena sola no lo ve, porque lo que queda sigue cuadrando.

La cadena de cada renglón (la misma que arma app.auditoria_huella en esquema/sql_f23.sql; si se cambia allá, se
cambia aquí): huella_anterior, auditoria_id, momento en microsegundos desde 1970, usuario_txt, accion, entidad,
llave, antes, despues, ip y nota, separados por el carácter 31, NULL como \\N y los jsonb en su texto canónico de
PostgreSQL. usuario_id no entra: al borrar un usuario su llave se vuelve NULL y eso no es una alteración.

Sólo lee.
"""
import hashlib

from psycopg.rows import tuple_row

SEP, NULO = "\x1f", "\\N"
CONSULTA = """
SELECT auditoria_id, ((extract(epoch FROM momento) * 1000000)::bigint)::text AS us, usuario_txt, accion, entidad,
       llave, antes::text AS antes, despues::text AS despues, ip, nota, huella_anterior, huella
FROM app.auditoria ORDER BY auditoria_id"""


def huella(anterior, r):
    campos = [anterior, str(r[0]), r[1], r[2], r[3], r[4], r[5], r[6], r[7], r[8], r[9]]
    cadena = SEP.join(NULO if c is None else c for c in campos)
    return hashlib.sha256(cadena.encode("utf-8")).hexdigest()


def verificar(cx):
    """
    Recorre la bitácora completa. Devuelve {"integra", "renglones", "ultimo", "huella", "mensaje"}; si se rompe,
    «ultimo» es el renglón donde se rompió y «huella» la del último renglón sano. Se lee en flujo (stream): no carga la
    bitácora entera en memoria y funciona con conexiones en autocommit.
    """
    n, previa, ultimo = 0, None, None
    with cx.cursor(row_factory=tuple_row) as cur:
        for r in cur.stream(CONSULTA):
            n += 1
            aid, anterior, propia = r[0], r[10], r[11]
            esperada_anterior = "origen" if previa is None else previa
            motivo = None
            if propia is None:
                motivo = "no tiene huella (no está sellado)"
            elif anterior != esperada_anterior:
                motivo = "no apunta al renglón anterior (falta o se movió un renglón)"
            elif huella(anterior, r) != propia:
                motivo = "su contenido no corresponde a su huella (se cambió después)"
            if motivo:
                return {"integra": False, "renglones": n, "ultimo": aid, "huella": previa,
                        "mensaje": f"ROTA en el renglón #{aid}: {motivo}"}
            previa, ultimo = propia, aid
    return {"integra": True, "renglones": n, "ultimo": ultimo, "huella": previa,
            "mensaje": f"bitácora: {n} renglones, cadena íntegra hasta el #{ultimo}"}
