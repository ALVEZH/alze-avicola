"""
Pruebas de B1 — capa limpia raw -> fact.
La prueba que manda: los tres reportes de S03 deben reproducir el TOTAL del
papel al dígito. 79,267 piezas el 05-ago.
"""
import sys

import pytest

sys.path.insert(0, "/opt/avicola/app")
from normalizador import (a_decimal, a_entero, a_piezas, normalizar,  # noqa: E402
                          partir_edad, resolver_parvada)

from test_bloque_a import db  # noqa: E402,F401


CAJA, EXTRA = 360, 240


# ============================================================ conversiones
@pytest.mark.parametrize("cajas,restos,factor,esperado", [
    ("17", "9", CAJA, 17 * 360 + 9),          # caso normal
    ("1", None, CAJA, 360),                   # solo cajas
    (None, "330", CAJA, 330),                 # solo restos
    ("", "", CAJA, 0),                        # vacío es cero (F11, 11-nov-2026)
    (None, None, CAJA, 0),
    ("?", None, CAJA, None),                  # ilegible es «no se sabe»
    ("2", "?", CAJA, None),
    ("217", "3+67", CAJA, 217 * 360 + 3 * 360 + 67),   # notacion a+b
    (None, "2+240", CAJA, 2 * 360 + 240),
    ("5", "10", EXTRA, 5 * 240 + 10),         # la caja de EXTRA es de 240
    ("0", "0", CAJA, 0),                      # cero es cero, no null
])
def test_conversion_a_piezas(cajas, restos, factor, esperado):
    assert a_piezas(cajas, restos, factor) == esperado


def test_la_caja_de_extra_no_es_de_360():
    """Confirmado contra S04 y S11: con 360 los totales no cierran."""
    assert a_piezas("5", None, EXTRA) == 1200
    assert a_piezas("5", None, CAJA) == 1800
    assert a_piezas("5", None, EXTRA) != a_piezas("5", None, CAJA)


@pytest.mark.parametrize("texto,esperado", [
    ("76.6", (76, 6)),      # semana 76 dia 6
    ("111.5", (111, 5)),
    ("76", (76, 0)),        # sin decimal es dia 0
    ("76,5", (76, 5)),      # coma decimal
    ("76.7", (None, None)), # el dia 7 NO existe: va de 0 a 6
    ("999.1", (None, None)),
    ("", (None, None)),
    (None, (None, None)),
    ("basura", (None, None)),
])
def test_particion_de_edad(texto, esperado):
    assert partir_edad(texto) == esperado


def test_la_edad_no_es_un_decimal():
    """76.6 NO es 76.6 semanas. Guardarlo como float corrompe la comparacion."""
    sem, dia = partir_edad("76.6")
    assert (sem, dia) == (76, 6)
    assert sem * 7 + dia == 538          # dias totales


def test_enteros_y_decimales_toleran_basura():
    assert a_entero("16,322") == 16322
    assert a_entero("") is None
    assert a_entero("no soy numero") is None
    assert a_decimal("82.68") == 82.68
    assert a_decimal(None) is None


# ================================================ la cifra que valida todo
def test_s03_05ago_reproduce_79267_piezas():
    resultados = normalizar(["26-08-05-S03"])
    r = resultados[0]
    assert r["piezas_total"] == 79267, \
        f"Se esperaban 79,267 piezas y salieron {r['piezas_total']:,}"


def test_el_total_de_la_base_coincide_con_el_papel():
    normalizar(["26-08-05-S03"])
    with db() as cx:
        de_la_base = cx.execute("""
            SELECT sum(piezas_total) FROM alze.fact_produccion
            WHERE reporte_id='26-08-05-S03' AND vigente""").fetchone()[0]
        del_papel = cx.execute("""
            SELECT total_cajas, total_restos FROM alze.raw_produccion
            WHERE reporte_id='26-08-05-S03' AND etiqueta_caseta='TOTAL'""").fetchone()
    esperado = a_piezas(del_papel[0], del_papel[1], CAJA)
    assert de_la_base == esperado == 79267


def test_las_seis_casetas_se_escribieron():
    normalizar(["26-08-05-S03"])
    with db() as cx:
        n = cx.execute("""SELECT count(*) FROM alze.fact_produccion
                          WHERE reporte_id='26-08-05-S03' AND vigente""").fetchone()[0]
    assert n == 6


def test_el_renglon_TOTAL_no_se_guarda_como_caseta():
    """El TOTAL del papel es control, no un hecho. Guardarlo duplicaria todo."""
    normalizar(["26-08-05-S03"])
    with db() as cx:
        n = cx.execute("""SELECT count(*) FROM alze.fact_produccion f
                          JOIN alze.parvada p ON p.parvada_id=f.parvada_id
                          WHERE f.reporte_id='26-08-05-S03'
                            AND upper(p.etiqueta_reporte)='TOTAL'""").fetchone()[0]
    assert n == 0


# ============================================= el bloque derecho ilegible
def test_lo_que_no_se_pudo_leer_queda_cuantificado():
    """
    La diferencia entre el total declarado y la suma de componentes es
    exactamente el bloque YEMA/B1/EXTRA que la foto no dejo leer.
    """
    r = normalizar(["26-08-05-S03"])[0]
    assert r["piezas_sin_desglosar"] == 14843
    porcentaje = r["piezas_sin_desglosar"] / r["piezas_total"] * 100
    assert 18 < porcentaje < 19, "El bloque perdido deberia rondar el 18.7%"


def test_los_componentes_no_se_inventan():
    """
    Si la columna venía vacía es CERO (F11: en este formato vacío es que no hubo) y
    el faltante contra el TOTAL queda como «sin desglosar»: no se reparte a ojo.
    Sólo un «?» (ilegible) deja el campo en NULL.
    """
    normalizar(["26-08-05-S03"])
    with db() as cx:
        filas = cx.execute("""SELECT b1_piezas, extra_piezas, yema_piezas,
                                     piezas_total - (COALESCE(bueno_piezas,0)+COALESCE(roto1_piezas,0)
                                       +COALESCE(roto2_piezas,0)+COALESCE(manchado_piezas,0)
                                       +COALESCE(fragil1_piezas,0)+COALESCE(fragil2_piezas,0)
                                       +COALESCE(yema_piezas,0)+COALESCE(b1_piezas,0)
                                       +COALESCE(extra_piezas,0)) sin_desglosar
                              FROM alze.fact_produccion
                              WHERE reporte_id='26-08-05-S03' AND vigente""").fetchall()
    assert filas and all(f[0] == 0 and f[1] == 0 and f[2] == 0 for f in filas)
    assert any(f[3] > 0 for f in filas), "Lo que el TOTAL trae de más no se reparte: se cuenta aparte"


# ================================================================ existencia
def test_la_edad_se_guarda_partida_y_se_deriva_el_total():
    normalizar(["26-08-05-S03"])
    with db() as cx:
        f = cx.execute("""SELECT e.edad_semanas, e.edad_dia, e.edad_dias_total
                          FROM alze.fact_existencia e
                          JOIN alze.parvada p ON p.parvada_id=e.parvada_id
                          WHERE e.reporte_id='26-08-05-S03'
                            AND p.etiqueta_reporte='1'""").fetchone()
    assert f == (76, 6, 76 * 7 + 6)


def test_el_balance_de_aves_cuadra():
    normalizar(["26-08-05-S03"])
    with db() as cx:
        malas = cx.execute("""
            SELECT count(*) FROM alze.fact_existencia
            WHERE reporte_id='26-08-05-S03' AND vigente
              AND ex_inicial IS NOT NULL AND ex_final IS NOT NULL
              AND ex_inicial + entradas - COALESCE(mortalidad,0) - salidas <> ex_final
        """).fetchone()[0]
    assert malas == 0, "El balance de aves no cuadra en alguna caseta"


def test_pct_mortalidad_es_null_si_no_hay_aves():
    """Con ex_inicial = 0 el porcentaje es null, nunca cero."""
    with db() as cx:
        n = cx.execute("""SELECT count(*) FROM alze.fact_existencia
                          WHERE ex_inicial = 0 AND pct_mortalidad = 0""").fetchone()[0]
    assert n == 0


# ============================================================ estado del dato
def test_todo_nace_provisional():
    """Un reporte sin firma produce hechos provisionales, nunca validados."""
    with db() as cx:
        cx.execute("""UPDATE alze.reporte SET estado='transcrito'
                      WHERE reporte_id='26-08-05-S03'""")
        for tabla in ("fact_produccion", "fact_existencia", "fact_alimento_caseta",
                      "fact_alimento_silo", "fact_envases"):
            cx.execute(f"""UPDATE alze.{tabla} SET estado='provisional'
                           WHERE reporte_id='26-08-05-S03'""")
    normalizar(["26-08-05-S03"])
    with db() as cx:
        for tabla in ("fact_produccion", "fact_existencia", "fact_alimento_caseta",
                      "fact_alimento_silo", "fact_envases"):
            n = cx.execute(f"""SELECT count(*) FROM alze.{tabla}
                               WHERE reporte_id='26-08-05-S03'
                                 AND estado <> 'provisional'""").fetchone()[0]
            assert n == 0, f"{tabla} tiene hechos que no nacieron provisionales"


def test_renormalizar_no_degrada_un_reporte_ya_firmado():
    """
    Volver a correr el normalizador sobre un reporte validado NO puede
    devolverlo a provisional: eso borraria una firma sin que nadie lo pida.
    """
    with db() as cx:
        cx.execute("""UPDATE alze.fact_produccion SET estado='validado'
                      WHERE reporte_id='26-08-08-S03'""")
        antes = cx.execute("""SELECT count(*) FROM alze.fact_produccion
                              WHERE reporte_id='26-08-08-S03' AND estado='validado'""").fetchone()[0]
    normalizar(["26-08-08-S03"])
    with db() as cx:
        despues = cx.execute("""SELECT count(*) FROM alze.fact_produccion
                                WHERE reporte_id='26-08-08-S03' AND estado='validado'""").fetchone()[0]
        cx.execute("""UPDATE alze.fact_produccion SET estado='provisional'
                      WHERE reporte_id='26-08-08-S03'""")
    assert despues == antes > 0, "El normalizador degradó un reporte ya firmado"


# ================================================================ V12
def test_sin_parvada_no_se_escribe_el_hecho_y_se_levanta_v12():
    """Una etiqueta que no existe en el censo no puede producir un hecho."""
    with db() as cx:
        cx.execute("DELETE FROM alze.validacion WHERE reporte_id='pr_v12'")
        cx.execute("DELETE FROM alze.raw_produccion WHERE reporte_id='pr_v12'")
        cx.execute("DELETE FROM alze.raw_existencia WHERE reporte_id='pr_v12'")
        cx.execute("DELETE FROM alze.reporte WHERE reporte_id='pr_v12'")
        cx.execute("""INSERT INTO alze.reporte
            (reporte_id,unidad_id,fecha,archivo_origen,procesado_por,estado)
            VALUES ('pr_v12','S03','2026-08-20','prueba.jpg','pytest','transcrito')""")
        cx.execute("""INSERT INTO alze.raw_existencia
            (reporte_id,fila,etiqueta_caseta,edad,ex_inicial,mortalidad,ex_final)
            VALUES ('pr_v12',1,'99','10.0','100','0','100')""")
    try:
        r = normalizar(["pr_v12"])[0]
        assert r["existencia"] == 0
        assert r["sin_parvada"], "Deberia reportar la caseta sin parvada"
        with db() as cx:
            v = cx.execute("""SELECT count(*) FROM alze.validacion
                              WHERE reporte_id='pr_v12' AND regla='V12'
                                AND nivel='error'""").fetchone()[0]
        assert v >= 1, "No se levanto V12"
    finally:
        with db() as cx:
            cx.execute("DELETE FROM alze.validacion WHERE reporte_id='pr_v12'")
            cx.execute("DELETE FROM alze.raw_existencia WHERE reporte_id='pr_v12'")
            cx.execute("DELETE FROM alze.reporte WHERE reporte_id='pr_v12'")


# ================================================================ idempotencia
def test_correr_dos_veces_no_duplica():
    normalizar(["26-08-05-S03"])
    with db() as cx:
        antes = cx.execute("""SELECT count(*), sum(piezas_total) FROM alze.fact_produccion
                              WHERE reporte_id='26-08-05-S03'""").fetchone()
    normalizar(["26-08-05-S03"])
    with db() as cx:
        despues = cx.execute("""SELECT count(*), sum(piezas_total) FROM alze.fact_produccion
                                WHERE reporte_id='26-08-05-S03'""").fetchone()
    assert antes == despues


def test_una_sola_version_vigente_por_llave():
    normalizar()
    with db() as cx:
        n = cx.execute("""SELECT count(*) FROM (
                            SELECT fecha,parvada_id FROM alze.fact_produccion WHERE vigente
                            GROUP BY 1,2 HAVING count(*) > 1) t""").fetchone()[0]
    assert n == 0


# ================================================================ alimento
def test_el_silo_va_a_su_tabla_no_a_la_de_casetas():
    """Un renglon en rojo con balance propio y cero aves es un silo."""
    normalizar(["26-08-05-S03"])
    with db() as cx:
        silos = cx.execute("""SELECT count(*) FROM alze.fact_alimento_silo
                              WHERE reporte_id='26-08-05-S03'""").fetchone()[0]
        casetas = cx.execute("""SELECT count(*) FROM alze.fact_alimento_caseta
                                WHERE reporte_id='26-08-05-S03'""").fetchone()[0]
    # 6 renglones de caseta en el papel, pero 4 casetas FISICAS:
    # 1 y 1.1 son la misma, igual 2 y 2.1. El alimento se acumula.
    assert silos >= 1 and casetas == 4


def test_las_parvadas_con_decimal_suman_a_la_misma_caseta_fisica():
    """1 y 1.1 son la misma caseta: su alimento se acumula, no se duplica."""
    normalizar(["26-08-05-S03"])
    with db() as cx:
        n = cx.execute("""SELECT count(DISTINCT caseta_id) FROM alze.fact_alimento_caseta
                          WHERE reporte_id='26-08-05-S03'""").fetchone()[0]
    assert n == 4, f"S03 tiene 4 casetas fisicas, se escribieron {n}"


# ================================================================ envases
def test_los_envases_se_guardan_por_seccion():
    normalizar(["26-08-05-S03"])
    with db() as cx:
        n = cx.execute("""SELECT count(*) FROM alze.fact_envases
                          WHERE reporte_id='26-08-05-S03'""").fetchone()[0]
    assert n >= 8
