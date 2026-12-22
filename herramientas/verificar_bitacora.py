"""
Verifica que la bitácora (app.auditoria) no se haya alterado. El cálculo vive en app/bitacora.py (una sola fuente de
verdad para este guion, la tarea nocturna y el resumen para Dirección); aquí sólo está la consola.

    AVICOLA_DB_DSN=... python verificar_bitacora.py            # la base del DSN
    python verificar_bitacora.py --dsn-de /opt/avicola/.env    # lee AVICOLA_DB_DSN de ese archivo

Sale con 0 y «cadena íntegra» si todo cuadra; con 1 y el primer renglón roto si no. Sólo lee.

Plan de alertas, fase 3 (W47), 21-dic-2026; el cálculo pasó a app/bitacora.py en la fase 5, 22-dic-2026.
"""
import os
import sys

import psycopg

_APP = os.environ.get("AVICOLA_APP") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app")
sys.path.insert(0, _APP)
from bitacora import CONSULTA, NULO, SEP, huella, verificar  # noqa: E402,F401  (CONSULTA y huella: las pruebas)


def dsn():
    if "--dsn-de" in sys.argv:
        ruta = sys.argv[sys.argv.index("--dsn-de") + 1]
        for linea in open(ruta, encoding="utf-8"):
            if linea.startswith("AVICOLA_DB_DSN="):
                return linea.split("=", 1)[1].strip()
        sys.exit(f"{ruta} no trae AVICOLA_DB_DSN")
    return os.environ["AVICOLA_DB_DSN"]


def main():
    with psycopg.connect(dsn()) as cx:
        r = verificar(cx)
    print(r["mensaje"])
    return 0 if r["integra"] else 1


if __name__ == "__main__":
    sys.exit(main())
