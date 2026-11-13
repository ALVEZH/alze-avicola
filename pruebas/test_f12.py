"""
F12 (13-nov-2026) — lo que enseñó el Excel de Control de Producción.

V13 «cajas verosímiles» y las pistas al lector (lectura.pistas). Se comprueba contra la base
con la hoja de prueba 26-08-07-S03.
"""
import sys

import pytest

sys.path.insert(0, "/opt/avicola/app")
from test_bloque_a import db, entrar, usuarios_de_prueba  # noqa: E402,F401

import interprete  # noqa: E402
from normalizador import normalizar  # noqa: E402
from validador import validar  # noqa: E402

REP = "26-08-07-S03"


def _v13(cx):
    return cx.execute("SELECT nivel, entidad, mensaje FROM alze.validacion WHERE reporte_id=%s "
                      "AND regla='V13' AND NOT resuelta", (REP,)).fetchall()


def test_la_regla_v13_existe_y_tiene_tope_editable():
    with db() as cx:
        r = cx.execute("SELECT activa, nivel, parametros FROM app.regla_validacion WHERE codigo='V13'").fetchone()
    assert r and r[0] and r[1] == "error" and r[2].get("cajas_max_tipo") == 60 and r[2].get("holgura_aves_pct") == 10
    assert r[2].get("restos_max_cajas") == 3


def test_una_seccion_grande_no_es_falso_positivo():
    """S09 trae 220 cajas de bueno en una caseta de 107 mil aves: eso es legítimo."""
    with db() as cx:
        antes = cx.execute("SELECT fila, blanco_cajas FROM alze.raw_produccion "
                           "WHERE reporte_id=%s AND upper(etiqueta_caseta)<>'TOTAL' ORDER BY fila LIMIT 1",
                           (REP,)).fetchone()
        aves = cx.execute("SELECT ex_inicial FROM alze.raw_existencia WHERE reporte_id=%s "
                          "AND etiqueta_caseta=(SELECT etiqueta_caseta FROM alze.raw_produccion "
                          "WHERE reporte_id=%s AND fila=%s)", (REP, REP, antes[0])).fetchone()
        tope = int(float(aves[0]) * 1.1 / 360)
        cx.execute("UPDATE alze.raw_produccion SET blanco_cajas=%s WHERE reporte_id=%s AND fila=%s",
                   (str(tope), REP, antes[0]))
    try:
        normalizar([REP]); validar([REP])
        with db() as cx:
            v = _v13(cx)
        assert not any(n == "error" and "blanco_cajas" in e for n, e, _ in v), v
        with db() as cx:
            cx.execute("UPDATE alze.raw_produccion SET blanco_cajas=%s WHERE reporte_id=%s AND fila=%s",
                       (str(tope + 5), REP, antes[0]))
        normalizar([REP]); validar([REP])
        with db() as cx:
            v = _v13(cx)
        assert any(n == "error" and "blanco_cajas" in e for n, e, _ in v), "Más cajas que aves sí es error"
    finally:
        with db() as cx:
            cx.execute("UPDATE alze.raw_produccion SET blanco_cajas=%s WHERE reporte_id=%s AND fila=%s",
                       (antes[1], REP, antes[0]))
        normalizar([REP]); validar([REP])


def test_una_hoja_normal_pasa_v13():
    normalizar([REP]); validar([REP])
    with db() as cx:
        v = _v13(cx)
    assert v and all(n == "ok" for n, _, _ in v), v


@pytest.fixture
def restos_en_cajas():
    """Lo que pasó en 26-11-04-S01: 283 en la columna de CAJAS de ROTO 2."""
    with db() as cx:
        antes = cx.execute("SELECT fila, roto2_cajas, roto2_restos FROM alze.raw_produccion "
                           "WHERE reporte_id=%s AND upper(etiqueta_caseta)<>'TOTAL' ORDER BY fila LIMIT 1",
                           (REP,)).fetchone()
        cx.execute("UPDATE alze.raw_produccion SET roto2_cajas='283', roto2_restos='2' "
                   "WHERE reporte_id=%s AND fila=%s", (REP, antes[0]))
    normalizar([REP]); validar([REP])
    yield antes
    with db() as cx:
        cx.execute("UPDATE alze.raw_produccion SET roto2_cajas=%s, roto2_restos=%s WHERE reporte_id=%s AND fila=%s",
                   (antes[1], antes[2], REP, antes[0]))
    normalizar([REP]); validar([REP])


def test_restos_metidos_en_cajas_es_error_y_senala_la_celda(restos_en_cajas):
    with db() as cx:
        v = _v13(cx)
    errores = [x for x in v if x[0] == "error"]
    assert errores, v
    assert any("roto2" in e[1] and "283" in e[2] for e in errores), errores


def test_restos_de_mas_de_una_caja_tambien_es_error():
    with db() as cx:
        antes = cx.execute("SELECT fila, blanco_restos FROM alze.raw_produccion "
                           "WHERE reporte_id=%s AND upper(etiqueta_caseta)<>'TOTAL' ORDER BY fila LIMIT 1",
                           (REP,)).fetchone()
        cx.execute("UPDATE alze.raw_produccion SET blanco_restos='1255' WHERE reporte_id=%s AND fila=%s",  # > 3 cajas
                   (REP, antes[0]))
    try:
        normalizar([REP]); validar([REP])
        with db() as cx:
            v = _v13(cx)
        assert any(n == "error" and "blanco" in e for n, e, _ in v), v
        # «3+67» sí es válido: cajas más piezas
        with db() as cx:
            cx.execute("UPDATE alze.raw_produccion SET blanco_restos='3+67' WHERE reporte_id=%s AND fila=%s",
                       (REP, antes[0]))
        normalizar([REP]); validar([REP])
        with db() as cx:
            v = _v13(cx)
        assert all(n == "ok" for n, _, _ in v), v
    finally:
        with db() as cx:
            cx.execute("UPDATE alze.raw_produccion SET blanco_restos=%s WHERE reporte_id=%s AND fila=%s",
                       (antes[1], REP, antes[0]))
        normalizar([REP]); validar([REP])


# ================================================================ pistas
def test_las_pistas_de_configuracion_viajan_al_modelo():
    with db() as cx:
        pistas = cx.execute("SELECT coalesce(valor, valor_default) FROM app.configuracion "
                            "WHERE clave='lectura.pistas'").fetchone()[0]
    assert pistas and "TOTAL" in pistas
    interprete.PISTAS = pistas
    try:
        s = interprete.sistema()
        assert s.startswith(interprete.CONTEXTO) and "Pistas de Control de Producción" in s and "57 se ha leído 52" in s
    finally:
        interprete.PISTAS = ""
    assert interprete.sistema() == interprete.CONTEXTO, "Sin pistas, las instrucciones son las de siempre"


def test_la_pantalla_de_configuracion_ofrece_las_pistas():
    c, _ = entrar("pr_oper")
    html = c.get("/configuracion").text
    assert "Pistas para el lector" in html
