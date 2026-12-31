"""
F31 (30-dic-2026) — al releer una hoja, sus dudas abiertas (R5) son las de la lectura nueva, no la suma de las dos.

Corre SÓLO en la copia desechable del ensayo (dbavicola_ensayo): escribe marcas de prueba en una hoja real y las
borra al terminar. La suite corre contra la base de producción y estas pruebas no deben tocarla.
"""
import os
import sys

import pytest

sys.path.insert(0, os.environ.get("AVICOLA_APP", "/opt/avicola/app"))

import psycopg  # noqa: E402
from psycopg.rows import dict_row  # noqa: E402

import interprete  # noqa: E402

DSN = os.environ.get("AVICOLA_DB_DSN", "")
pytestmark = pytest.mark.skipif(not DSN.endswith("/dbavicola_ensayo"),
                                reason="sólo en la copia desechable del ensayo (dbavicola_ensayo)")
MARCA = "PRUEBA-F31"


@pytest.fixture
def hoja():
    """Una hoja sin firmar de la copia, con sus marcas reales apartadas y devueltas al terminar."""
    with psycopg.connect(DSN, row_factory=dict_row, autocommit=True) as cx:
        h = cx.execute("SELECT reporte_id FROM alze.reporte WHERE estado <> 'validado' ORDER BY reporte_id DESC "
                       "LIMIT 1").fetchone()["reporte_id"]
        cx.execute("CREATE TEMP TABLE IF NOT EXISTS _f31 AS SELECT * FROM alze.validacion WITH NO DATA")
        cx.execute("INSERT INTO _f31 SELECT * FROM alze.validacion WHERE reporte_id=%s", (h,))
        cx.execute("DELETE FROM alze.validacion WHERE reporte_id=%s", (h,))
        for regla, resuelta, n in (("R5", False, 3), ("R5", True, 1), ("V2", False, 1)):
            for i in range(n):
                cx.execute("""INSERT INTO alze.validacion (reporte_id, regla, nivel, entidad, mensaje, resuelta)
                              VALUES (%s, %s, 'warn', %s, %s, %s)""", (h, regla, MARCA, f"{MARCA} {i}", resuelta))
        yield cx, h
        cx.execute("DELETE FROM alze.validacion WHERE reporte_id=%s", (h,))
        cx.execute("INSERT INTO alze.validacion SELECT * FROM _f31")


def contar(cx, h):
    filas = cx.execute("""SELECT regla, resuelta, count(*) n FROM alze.validacion WHERE reporte_id=%s
                          GROUP BY 1, 2""", (h,)).fetchall()
    return {(f["regla"], f["resuelta"]): f["n"] for f in filas}


def test_releer_deja_abiertas_solo_las_dudas_de_la_lectura_nueva(hoja):
    cx, h = hoja
    dudas = [{"bloque": "produccion", "fila": "1", "campo": "blanco_cajas", "a": "67", "b": "61"},
             {"bloque": "existencia", "fila": "2", "campo": "aves", "a": "9800", "b": "9300"}]
    interprete.reemplazar_dudas(cx, h, dudas)
    n = contar(cx, h)
    assert n.get(("R5", False)) == 2, f"tenían que quedar abiertas sólo las 2 dudas nuevas, no {n.get(('R5', False))}"
    assert n.get(("R5", True)) == 1, "una R5 que ya resolvió una persona es su decisión: no se borra"
    assert n.get(("V2", False)) == 1, "reemplazar las dudas de la lectura no puede tocar las marcas de otras reglas"


def test_una_lectura_sin_dudas_deja_la_hoja_sin_r5_abiertas(hoja):
    cx, h = hoja
    interprete.reemplazar_dudas(cx, h, [])
    n = contar(cx, h)
    assert n.get(("R5", False), 0) == 0 and n.get(("R5", True)) == 1 and n.get(("V2", False)) == 1
