"""
F30 — lo que siembra sql_f30 en la base, leído con el código de F30. Corre SÓLO en la copia desechable del ensayo
(dbavicola_ensayo): la suite corre contra la base de producción y estas pruebas no deben tocarla.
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


def _cx():
    return psycopg.connect(DSN, row_factory=dict_row, autocommit=True)


def test_sql_f30_siembra_los_tres_parametros_editables():
    with _cx() as cx:
        filas = {r["clave"]: r for r in cx.execute(
            """SELECT clave, coalesce(valor, valor_default) v, tipo, grupo, nivel_edicion FROM app.configuracion
               WHERE clave IN ('modelo.cache_prompt','modelo.precio_cache_escritura_usd_m',
                               'modelo.precio_cache_lectura_usd_m')""")}
    assert set(filas) == {"modelo.cache_prompt", "modelo.precio_cache_escritura_usd_m",
                          "modelo.precio_cache_lectura_usd_m"}, "falta un parámetro de sql_f30"
    assert filas["modelo.cache_prompt"]["v"] == "true" and filas["modelo.cache_prompt"]["tipo"] == "booleano"
    assert filas["modelo.precio_cache_escritura_usd_m"]["v"] == "5"
    assert filas["modelo.precio_cache_lectura_usd_m"]["v"] == "0.2"
    assert {r["grupo"] for r in filas.values()} == {"Interpretación"}


def test_con_la_base_del_ensayo_el_lector_usa_la_cache_con_sus_precios():
    with _cx() as cx:
        cache, precios = interprete.opciones_de_cache(cx)
    assert cache is True, "con sql_f30 aplicado, modelo.cache_prompt tiene que encender la caché"
    assert tuple(float(x) for x in precios) == (5.0, 0.2)
