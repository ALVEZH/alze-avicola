"""
F29 (30-dic-2026) en la copia desechable de producción: «a+b» con la a grande en una hoja real.

SÓLO CONTRA EL ENSAYO (normaliza una hoja de dbavicola_ensayo). Si el DSN no es una base «_ensayo», se salta.

    set -a; . $D/ensayo.env; set +a; export AVICOLA_APP=/opt/avicola-ensayo/app
    /opt/avicola/venv/bin/python -m pytest -q -p no:cacheprovider pruebas/test_lectura_f29_ensayo.py

Contra qué: lo que la granja escribió y la máquina leyó (raw_produccion de hojas reales, sin tocar).
"""
import os
import sys

import pytest

DSN = os.environ.get("AVICOLA_DB_DSN", "")
if "_ensayo" not in DSN.rsplit("/", 1)[-1]:
    pytest.skip("test_lectura_f29_ensayo sólo corre contra la base de ensayo", allow_module_level=True)

sys.path.insert(0, os.environ.get("AVICOLA_APP", "/opt/avicola-ensayo/app"))

import psycopg  # noqa: E402
from psycopg.rows import dict_row  # noqa: E402

import normalizador  # noqa: E402

MAPA = {"blanco": "bueno_piezas", "roto1": "roto1_piezas", "roto2": "roto2_piezas", "manchado": "manchado_piezas",
        "fragil1": "fragil1_piezas", "fragil2": "fragil2_piezas", "yema": "yema_piezas", "b1": "b1_piezas",
        "extra": "extra_piezas"}


def db():
    return psycopg.connect(DSN, autocommit=True, row_factory=dict_row)


def test_quedaron_sembrados_el_umbral_la_lista_la_regla_y_v14():
    with db() as cx:
        u = cx.execute("SELECT valor FROM app.configuracion WHERE clave='lectura.mas_a_es_cajas_si_menor_que'").fetchone()
        r = cx.execute("SELECT valor FROM app.configuracion WHERE clave='normalizacion.piezas_si_no_cuadra'").fetchone()
        v = cx.execute("SELECT activa FROM app.regla_validacion WHERE codigo='V14'").fetchone()
        lista = cx.execute("SELECT valor FROM app.configuracion WHERE clave='normalizacion.suma_solo_con_lector'").fetchone()
    assert lista and lista["valor"] == "claude-opus-5-6", lista
    assert u and u["valor"] == "10", u
    assert r and r["valor"] == "suma_de_tipos", r
    assert v and v["activa"], v


def test_en_una_hoja_real_310_mas_108_son_418_piezas_no_310_cajas():
    with db() as cx:
        fila = cx.execute(r"""
            SELECT r.reporte_id, r.etiqueta_caseta, t.tipo, t.v
            FROM alze.raw_produccion r JOIN alze.reporte rep ON rep.reporte_id = r.reporte_id
            CROSS JOIN LATERAL (VALUES ('blanco', r.blanco_cajas, r.blanco_restos), ('roto1', r.roto1_cajas, r.roto1_restos),
                                       ('roto2', r.roto2_cajas, r.roto2_restos), ('manchado', r.manchado_cajas, r.manchado_restos))
                 t(tipo, c, v)
            WHERE rep.estado <> 'validado' AND upper(coalesce(r.etiqueta_caseta,'')) NOT IN ('', 'TOTAL')
              AND coalesce(trim(t.c), '') = '' AND t.v ~ '^\s*\d+\s*\+\s*\d+\s*$' AND split_part(t.v, '+', 1)::int >= 10
              AND EXISTS (SELECT 1 FROM alze.fact_produccion fp WHERE fp.reporte_id = r.reporte_id AND fp.vigente)
            ORDER BY rep.fecha DESC LIMIT 1""").fetchone()
    if not fila:
        pytest.skip("No hay en la copia una casilla «a+b» con la a de 10 o más")
    a, b = (int(x) for x in fila["v"].split("+"))
    rep = fila["reporte_id"]
    r = normalizador.normalizar([rep])[0]
    assert not r.get("error"), r
    with db() as cx:
        etiqueta = normalizador.etiqueta_caseta(fila["etiqueta_caseta"])
        hecho = cx.execute(f"""SELECT fp.{MAPA[fila['tipo']]} AS piezas FROM alze.fact_produccion fp
                               JOIN alze.parvada p ON p.parvada_id = fp.parvada_id
                               WHERE fp.reporte_id = %s AND fp.vigente AND p.etiqueta_reporte = %s""",
                           (rep, etiqueta)).fetchone()
    if hecho is None:
        pytest.skip(f"La caseta {etiqueta} de {rep} no tiene parvada en el censo")
    assert hecho["piezas"] == a + b, (f"{rep} caseta {etiqueta} «{fila['tipo']}»: «{fila['v']}» debía dar {a + b} piezas;"
                                      f" dio {hecho['piezas']}")
