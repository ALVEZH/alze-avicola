"""
Verifica que la bitácora (app.auditoria) no se haya alterado: recorre los renglones en orden y, para cada uno,
recalcula su huella aquí —en Python, no con la función de la base— y comprueba que apunte a la del anterior.

    AVICOLA_DB_DSN=... python verificar_bitacora.py            # la base del DSN
    python verificar_bitacora.py --dsn-de /opt/avicola/.env    # lee AVICOLA_DB_DSN de ese archivo

Sale con 0 y «cadena íntegra» si todo cuadra; con 1 y el primer renglón roto si no. Sólo lee.

La cadena de cada renglón (la misma que arma app.auditoria_huella en esquema/sql_f23.sql; si se cambia allá, se
cambia aquí): huella_anterior, auditoria_id, momento en microsegundos desde 1970, usuario_txt, accion, entidad,
llave, antes, despues, ip y nota, separados por el carácter 31, NULL como \\N y los jsonb en su texto canónico de
PostgreSQL. usuario_id no entra: al borrar un usuario su llave se vuelve NULL y eso no es una alteración.

Plan de alertas, fase 3 (W47), 21-dic-2026.
"""
import hashlib
import os
import sys

import psycopg

SEP, NULO = "\x1f", "\\N"
CONSULTA = """
SELECT auditoria_id, ((extract(epoch FROM momento) * 1000000)::bigint)::text AS us, usuario_txt, accion, entidad,
       llave, antes::text AS antes, despues::text AS despues, ip, nota, huella_anterior, huella
FROM app.auditoria ORDER BY auditoria_id"""


def dsn():
    if "--dsn-de" in sys.argv:
        ruta = sys.argv[sys.argv.index("--dsn-de") + 1]
        for linea in open(ruta, encoding="utf-8"):
            if linea.startswith("AVICOLA_DB_DSN="):
                return linea.split("=", 1)[1].strip()
        sys.exit(f"{ruta} no trae AVICOLA_DB_DSN")
    return os.environ["AVICOLA_DB_DSN"]


def huella(anterior, r):
    campos = [anterior, str(r[0]), r[1], r[2], r[3], r[4], r[5], r[6], r[7], r[8], r[9]]
    cadena = SEP.join(NULO if c is None else c for c in campos)
    return hashlib.sha256(cadena.encode("utf-8")).hexdigest()


def main():
    n, previa, ultimo = 0, None, None
    with psycopg.connect(dsn()) as cx:
        with cx.cursor(name="bitacora") as cur:
            cur.itersize = 2000
            cur.execute(CONSULTA)
            for r in cur:
                n += 1
                aid, anterior, propia = r[0], r[10], r[11]
                esperada_anterior = "origen" if previa is None else previa
                if propia is None:
                    print(f"ROTA en el renglón #{aid}: no tiene huella (no está sellado)")
                    return 1
                if anterior != esperada_anterior:
                    print(f"ROTA en el renglón #{aid}: no apunta al renglón anterior (falta o se movió un renglón)")
                    return 1
                if huella(anterior, r) != propia:
                    print(f"ROTA en el renglón #{aid}: su contenido no corresponde a su huella (se cambió después)")
                    return 1
                previa, ultimo = propia, aid
    print(f"bitácora: {n} renglones, cadena íntegra hasta el #{ultimo}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
