"""
F11 (11-nov-2026) — vacío es cero, «?» es ilegible.

Victor, validando las dudas: «muchos son nulos y los nulos van en 0: si FRÁGIL 1 no
hay cajas, pues es 0. El mayor porcentaje de errores que detectas es por eso. Y hay
datos que pones como nulo pero sí hay dato: sería poner ilegible, para hacer la
diferencia».

Se comprueba contra la base de la aplicación con la hoja de prueba 26-08-07-S03.
"""
import sys

import pytest

sys.path.insert(0, "/opt/avicola/app")
from test_bloque_a import db, entrar, usuarios_de_prueba  # noqa: E402,F401

import interprete  # noqa: E402
import normalizador  # noqa: E402
import validador  # noqa: E402
from normalizador import normalizar  # noqa: E402
from validador import validar  # noqa: E402

REP = "26-08-07-S03"


# ================================================================ lecturas
def test_donde_las_lecturas_difieren_la_celda_queda_ilegible_no_vacia():
    a = [{"caseta": "1", "blanco_cajas": "17", "fragil1_cajas": None}]
    b = [{"caseta": "1", "blanco_cajas": "11", "fragil1_cajas": None}]
    filas, dif = interprete._comparar(a, b, "caseta")
    assert filas[0]["blanco_cajas"] == "?", "Alguien vio tinta: no puede quedar en null (null es cero)"
    assert filas[0]["fragil1_cajas"] is None, "Las dos la vieron vacía: es cero, no una duda"
    assert len(dif) == 1 and dif[0]["campo"] == "blanco_cajas"


def test_una_lectura_vacia_y_otra_con_dato_es_ilegible():
    filas, dif = interprete._comparar([{"caseta": "1", "blanco_cajas": "10", "yema_restos": None}],
                                      [{"caseta": "1", "blanco_cajas": "10", "yema_restos": "5"}], "caseta")
    assert filas[0]["yema_restos"] == "?" and len(dif) == 1


def test_un_signo_de_interrogacion_del_modelo_pasa_tal_cual():
    filas, dif = interprete._comparar([{"caseta": "1", "b1_cajas": "?"}],
                                      [{"caseta": "1", "b1_cajas": "?"}], "caseta")
    assert filas[0]["b1_cajas"] == "?" and dif == []


def test_es_silo_y_tinta_vacios_equivalen_a_no_y_negra():
    """Eran 900 de las 2,557 dudas R5 abiertas el 11-nov: decían lo mismo."""
    a = [{"caseta": "1", "consumo": "300", "es_silo": "no", "tinta": "negra"},
         {"caseta": "2", "consumo": "280", "es_silo": None, "tinta": None}]
    b = [{"caseta": "1", "consumo": "300", "es_silo": None, "tinta": None},
         {"caseta": "2", "consumo": "280", "es_silo": "false", "tinta": "negra"}]
    filas, dif = interprete._comparar(a, b, "caseta")
    assert dif == [], f"Equivalentes marcados como distintos: {dif}"
    assert filas[0]["es_silo"] == "no" and filas[0]["tinta"] == "negra"


def test_en_es_silo_una_diferencia_real_conserva_la_primera_lectura():
    filas, dif = interprete._comparar([{"caseta": "1", "consumo": "1", "es_silo": "si"}],
                                      [{"caseta": "1", "consumo": "1", "es_silo": "no"}], "caseta")
    assert len(dif) == 1 and filas[0]["es_silo"] == "si", "Un «?» en ¿es silo? no significa nada"


# ================================================================ piezas
def test_vacio_es_cero_e_ilegible_es_no_se_sabe():
    assert normalizador.a_piezas(None, None, 360) == 0
    assert normalizador.a_piezas("", "", 360) == 0
    assert normalizador.a_piezas("2", None, 360) == 720
    assert normalizador.a_piezas(None, "15", 360) == 15
    assert normalizador.a_piezas("?", None, 360) is None
    assert normalizador.a_piezas("2", "?", 360) is None
    assert validador._pz(None, None, 360) == 0
    assert validador._pz("?", "3", 360) is None
    assert validador._pz("1", "3+67", 360) == 1507
    assert validador._declarado(None, "", 360) is None, "Un TOTAL sin escribir no es un TOTAL de cero"
    assert validador._declarado("2", None, 360) == 720


# ============================================================== en la base
def _celda(cx, col):
    return cx.execute(f"SELECT fila, {col} FROM alze.raw_produccion WHERE reporte_id=%s "
                      "AND upper(etiqueta_caseta) <> 'TOTAL' ORDER BY fila LIMIT 1", (REP,)).fetchone()


@pytest.fixture
def una_celda_ilegible():
    with db() as cx:
        antes = _celda(cx, "fragil1_cajas")
        cx.execute("UPDATE alze.raw_produccion SET fragil1_cajas='?' WHERE reporte_id=%s AND fila=%s",
                   (REP, antes[0]))
    normalizar([REP]); validar([REP])
    yield antes
    with db() as cx:
        cx.execute("UPDATE alze.raw_produccion SET fragil1_cajas=%s WHERE reporte_id=%s AND fila=%s",
                   (antes[1], REP, antes[0]))
    normalizar([REP]); validar([REP])


def test_una_celda_ilegible_hace_la_columna_no_comprobable_no_un_error(una_celda_ilegible):
    with db() as cx:
        v2 = cx.execute("""SELECT nivel, entidad, mensaje FROM alze.validacion
                           WHERE reporte_id=%s AND regla='V2' AND entidad='columna fragil1'
                             AND NOT resuelta""",
                        (REP,)).fetchall()
    assert v2, "V2 tiene que decir algo de la columna con la celda ilegible"
    assert all(n == "no_verificable" for n, _, _ in v2), v2
    assert any("ilegible" in m for _, _, m in v2)


def test_la_pantalla_dice_ilegible_y_los_vacios_salen_en_cero(una_celda_ilegible):
    c, _ = entrar("pr_oper")
    html = c.get(f"/validacion/{REP}").text
    assert 'placeholder="ilegible"' in html
    assert "nulo" not in html.replace("class=\"celda nulo\"", "")
    assert 'placeholder="0"' in html, "Una celda vacía de producción se ofrece como 0"
    html_consulta = entrar("pr_cons")[0].get(f"/validacion/{REP}").text
    assert ">ilegible<" in html_consulta and '<span class="eti gr">0</span>' in html_consulta


def test_sin_celdas_ilegibles_las_columnas_vacias_no_son_duda():
    """Con la hoja de prueba intacta ninguna columna de producción está «sin verificar» por nulos."""
    normalizar([REP]); validar([REP])
    with db() as cx:
        n = cx.execute("""SELECT count(*) FROM alze.validacion WHERE reporte_id=%s AND regla='V2'
                          AND nivel='no_verificable' AND mensaje LIKE '%%ilegible%%'""",
                       (REP,)).fetchone()[0]
        ilegibles = cx.execute("""SELECT count(*) FROM alze.raw_produccion r,
                                  LATERAL (SELECT 1 WHERE '?' IN (r.blanco_cajas, r.blanco_restos, r.fragil1_cajas,
                                  r.fragil1_restos, r.yema_cajas, r.yema_restos, r.b1_cajas, r.b1_restos,
                                  r.extra_cajas, r.extra_restos, r.total_cajas, r.total_restos)) x
                                  WHERE r.reporte_id=%s""", (REP,)).fetchone()[0]
    assert ilegibles == 0, "La hoja de prueba no debe tener celdas «?»"
    assert n == 0
