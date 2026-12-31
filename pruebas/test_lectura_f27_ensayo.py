"""
F27 (30-dic-2026) en la copia desechable de producción: la regla de piezas y V14 sobre hojas reales.

SÓLO CONTRA EL ENSAYO: normaliza y valida hojas de la copia (dbavicola_ensayo) y cambia ahí el parámetro; lo deja como
estaba al terminar. Si el DSN no es una base «_ensayo», se salta entero.

    set -a; . $D/ensayo.env; set +a
    export AVICOLA_APP=/opt/avicola-ensayo/app
    /opt/avicola/venv/bin/python -m pytest -q -p no:cacheprovider pruebas/test_lectura_f27_ensayo.py

Contra qué se desmiente, anterior y ajeno a este cambio: lo que la granja escribió y la máquina leyó (raw_produccion de
hojas reales, sin tocar), y las casillas de TOTAL que una persona corrigió (alze.correccion, 13 y 28-nov-2026).
"""
import os
import sys

import pytest

DSN = os.environ.get("AVICOLA_DB_DSN", "")
if "_ensayo" not in DSN.rsplit("/", 1)[-1]:
    pytest.skip("test_lectura_f27_ensayo sólo corre contra la base de ensayo", allow_module_level=True)

sys.path.insert(0, os.environ.get("AVICOLA_APP", "/opt/avicola-ensayo/app"))

import psycopg  # noqa: E402
from psycopg.rows import dict_row  # noqa: E402

import normalizador  # noqa: E402
import validador  # noqa: E402

PARAM = "normalizacion.piezas_si_no_cuadra"


def db():
    return psycopg.connect(DSN, autocommit=True, row_factory=dict_row)


def candidata(con_total_corregido):
    """Una caseta real de una hoja sin firmar: todo leído, la suma de tipos no da el TOTAL, y con o sin TOTAL corregido."""
    with db() as cx:
        validador.cargar_marcas_nada(cx)
        por_caja = int(normalizador.config(cx, "huevo.piezas_por_caja", "360"))
        por_extra = int(normalizador.config(cx, "huevo.piezas_por_caja_extra", "240"))
        hojas = cx.execute("SELECT reporte_id, unidad_id, fecha FROM alze.reporte WHERE estado <> 'validado' "
                           "ORDER BY fecha DESC").fetchall()
        for h in hojas:
            rep = h["reporte_id"]
            corregidos = normalizador.totales_corregidos(cx, rep)
            if con_total_corregido and not corregidos:
                continue
            for f in cx.execute("SELECT * FROM alze.raw_produccion WHERE reporte_id=%s ORDER BY fila",
                                (rep,)).fetchall():
                if (f["etiqueta_caseta"] or "").strip().upper() in ("", "TOTAL"):
                    continue
                if (f["fila"] in corregidos) != con_total_corregido:
                    continue
                par = validador.tipos_contra_total(f, por_caja, por_extra)
                if not par or par[0] == par[1]:
                    continue
                pid, _ = normalizador.resolver_parvada(cx, h["unidad_id"],
                                                       normalizador.etiqueta_caseta(f["etiqueta_caseta"]), h["fecha"])
                if pid:      # sin parvada en el censo no se escribe el hecho y no habría qué comparar
                    return rep, f, par
    pytest.skip("No hay en la copia una caseta así para probar")


def piezas_y_marcas(rep, f):
    """Normaliza y valida la hoja con el código del ensayo; devuelve piezas_total de esa caseta y sus marcas V14."""
    r = normalizador.normalizar([rep])[0]
    assert not r.get("error"), r
    validador.validar([rep])
    with db() as cx:
        etiqueta = normalizador.etiqueta_caseta(f["etiqueta_caseta"])
        fila = cx.execute("""
            SELECT fp.piezas_total FROM alze.fact_produccion fp JOIN alze.parvada p ON p.parvada_id = fp.parvada_id
            WHERE fp.reporte_id = %s AND fp.vigente AND p.etiqueta_reporte = %s""", (rep, etiqueta)).fetchone()
        v14 = cx.execute("""SELECT nivel, valor_esperado, valor_hallado, mensaje FROM alze.validacion
                            WHERE reporte_id=%s AND regla='V14' AND fila_etiqueta=%s""",
                         (rep, str(f["etiqueta_caseta"]))).fetchall()
    if fila is None:
        pytest.skip(f"La caseta {etiqueta} de {rep} no tiene parvada en el censo: no se escribe su hecho")
    return fila["piezas_total"], v14


def poner(valor):
    with db() as cx:
        cx.execute("UPDATE app.configuracion SET valor=%s WHERE clave=%s", (valor, PARAM))


def test_el_parametro_y_la_regla_quedaron_sembrados():
    with db() as cx:
        p = cx.execute("SELECT valor, valor_default, opciones FROM app.configuracion WHERE clave=%s",
                       (PARAM,)).fetchone()
        m = cx.execute("SELECT valor FROM app.configuracion WHERE clave='modelo.nombre'").fetchone()
        r = cx.execute("SELECT activa, origen FROM app.regla_validacion WHERE codigo='V14'").fetchone()
    assert p and (p["valor"], p["valor_default"]) == ("suma_de_tipos", "total_escrito"), p
    assert m["valor"] == "claude-opus-5-6", m
    assert r and r["activa"] and r["origen"] == "papel", r


def test_en_una_hoja_real_cuenta_la_suma_y_la_caseta_queda_marcada():
    rep, f, (suma, total) = candidata(con_total_corregido=False)
    with db() as cx:
        antes = cx.execute("SELECT valor FROM app.configuracion WHERE clave=%s", (PARAM,)).fetchone()["valor"]
    try:
        poner("suma_de_tipos")
        piezas, v14 = piezas_y_marcas(rep, f)
        assert piezas == suma, f"{rep} caseta {f['etiqueta_caseta']}: debía contar la suma {suma:,}; contó {piezas:,}"
        assert v14 and v14[0]["nivel"] == "error", f"{rep} caseta {f['etiqueta_caseta']}: faltó la marca V14"
        assert (v14[0]["valor_esperado"], v14[0]["valor_hallado"]) == (str(suma), str(total))
        assert "cuenta la suma de los tipos" in v14[0]["mensaje"]
        # el mismo papel con el parámetro en «total_escrito»: vuelve el TOTAL, y la marca sigue
        poner("total_escrito")
        piezas, v14 = piezas_y_marcas(rep, f)
        assert piezas == total, f"Con «total_escrito» debía volver el TOTAL {total:,}; quedó {piezas:,}"
        assert v14 and "cuenta el TOTAL escrito" in v14[0]["mensaje"]
    finally:
        poner(antes)
        normalizador.normalizar([rep])
        validador.validar([rep])


def test_un_total_corregido_por_una_persona_no_lo_pisa_la_suma():
    rep, f, (suma, total) = candidata(con_total_corregido=True)
    with db() as cx:
        antes = cx.execute("SELECT valor FROM app.configuracion WHERE clave=%s", (PARAM,)).fetchone()["valor"]
    try:
        poner("suma_de_tipos")
        piezas, v14 = piezas_y_marcas(rep, f)
        assert piezas == total, (f"{rep} caseta {f['etiqueta_caseta']}: el TOTAL corregido {total:,} es el que cuenta;"
                                 f" quedó {piezas:,}")
        assert not v14, f"Un TOTAL que ya corrigió una persona no se vuelve a marcar: {v14}"
    finally:
        poner(antes)
        normalizador.normalizar([rep])
        validador.validar([rep])
