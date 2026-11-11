"""
Pruebas de B2 — motor de validaciones.
Lo que importa: que las reglas se lean de la base (no cableadas), que
apagarlas y ajustar sus tolerancias funcione, y que los hallazgos apunten
a la celda sospechosa.
"""
import sys

import pytest

sys.path.insert(0, "/opt/avicola/app")
from normalizador import normalizar  # noqa: E402
from validador import validar  # noqa: E402

from test_bloque_a import db  # noqa: E402,F401

REP = "26-08-05-S03"


@pytest.fixture(autouse=True)
def base_limpia():
    normalizar([REP, "26-08-07-S03", "26-08-08-S03"])
    yield


def hallazgos(reporte=REP, regla=None):
    with db() as cx:
        sql = ("SELECT regla,nivel,entidad,mensaje,valor_esperado,valor_hallado "
               "FROM alze.validacion WHERE reporte_id=%s")
        args = [reporte]
        if regla:
            sql += " AND regla=%s"; args.append(regla)
        return cx.execute(sql, args).fetchall()


# =================================================== las reglas vienen de la base
def test_las_reglas_no_estan_cableadas():
    with db() as cx:
        n = cx.execute("SELECT count(*) FROM app.regla_validacion WHERE activa").fetchone()[0]
    assert n >= 12


def test_apagar_una_regla_la_saca_del_motor():
    with db() as cx:
        cx.execute("UPDATE app.regla_validacion SET activa=FALSE WHERE codigo='V6'")
    try:
        validar([REP])
        assert not hallazgos(regla="V6"), "V6 corrió estando desactivada"
    finally:
        with db() as cx:
            cx.execute("UPDATE app.regla_validacion SET activa=TRUE WHERE codigo='V6'")
    validar([REP])
    assert hallazgos(regla="V6"), "V6 no volvió al reactivarla"


def test_la_tolerancia_de_v3_es_configurable():
    """Con tolerancia amplia, la diferencia de 0.12 puntos deja de ser aviso."""
    validar([REP])
    con_estricta = [h for h in hallazgos(regla="V3") if h[1] == "warn"]
    assert con_estricta, "V3 debería avisar con la tolerancia de 0.02"
    with db() as cx:
        cx.execute("""UPDATE app.regla_validacion
                      SET parametros='{"tolerancia_puntos": 5}'::jsonb WHERE codigo='V3'""")
    try:
        validar([REP])
        assert not [h for h in hallazgos(regla="V3") if h[1] == "warn"]
    finally:
        with db() as cx:
            cx.execute("""UPDATE app.regla_validacion
                          SET parametros='{"tolerancia_puntos": 0.02}'::jsonb
                          WHERE codigo='V3'""")


def test_el_nivel_de_la_regla_manda():
    with db() as cx:
        cx.execute("UPDATE app.regla_validacion SET nivel='warn' WHERE codigo='V1'")
        cx.execute("""INSERT INTO alze.fact_existencia
            (fecha,parvada_id,reporte_id,ex_inicial,entradas,mortalidad,salidas,ex_final)
            SELECT fecha, parvada_id, reporte_id, 1000, 0, 5, 0, 999
            FROM alze.fact_existencia WHERE reporte_id=%s LIMIT 1
            ON CONFLICT (fecha,parvada_id,version) DO UPDATE
              SET ex_inicial=1000, mortalidad=5, ex_final=999""", (REP,))
    try:
        validar([REP])
        malos = [h for h in hallazgos(regla="V1") if h[1] in ("warn", "error")]
        assert malos and malos[0][1] == "warn", "El nivel configurado no se respetó"
    finally:
        with db() as cx:
            cx.execute("UPDATE app.regla_validacion SET nivel='error' WHERE codigo='V1'")
        normalizar([REP])


# ============================================================ hallazgos reales
def test_v2_confirma_las_79267_piezas():
    validar([REP])
    ok = [h for h in hallazgos(regla="V2") if h[1] == "ok" and "TOTAL piezas" in (h[2] or "")]
    assert ok, "V2 no confirmó el total"
    assert ok[0][4] == ok[0][5] == "79267"


def test_v2_senala_la_columna_no_solo_la_regla():
    validar([REP])
    errores = [h for h in hallazgos(regla="V2") if h[1] == "error"]
    assert errores, "V2 debería marcar columnas que no cuadran"
    for h in errores:
        assert h[2].startswith("columna ") or "TOTAL" in h[2]
        assert h[4] is not None and h[5] is not None, "Falta esperado/hallado"


def test_v1_confirma_el_balance_de_aves():
    validar([REP])
    ok = [h for h in hallazgos(regla="V1") if h[1] == "ok"]
    assert ok and "6 casetas" in ok[0][3]


def test_r4_cuantifica_lo_que_no_se_leyo():
    validar([REP])
    r4 = hallazgos(regla="R4")
    assert r4 and r4[0][1] == "warn"
    assert r4[0][5] == "14843"
    assert "sin desglosar" in r4[0][3], "Debe cuantificar lo que el TOTAL trae de más"


def test_v7_sin_dia_previo_es_no_verificable():
    validar([REP])
    v7 = hallazgos(regla="V7")
    assert v7 and v7[0][1] == "no_verificable"


def test_v7_con_dia_previo_compara_el_arrastre():
    validar(["26-08-08-S03"])
    v7 = hallazgos("26-08-08-S03", "V7")
    assert v7, "V7 debería poder comparar 07 contra 08"
    assert v7[0][1] == "ok", f"El arrastre 07→08 debería cuadrar: {v7[0][3]}"


def test_v5_da_un_numero_creible():
    """Regresión: el consumo por caseta se inflaba en cada corrida."""
    normalizar([REP]); normalizar([REP]); normalizar([REP])
    with db() as cx:
        kg = cx.execute("""SELECT sum(consumo_kg) FROM alze.fact_alimento_caseta
                           WHERE reporte_id=%s""", (REP,)).fetchone()[0]
    assert kg is not None and 0 < float(kg) < 50000, \
        f"El consumo de la sección salió en {kg} kg, que no es creíble"


def test_v4_verifica_cada_silo_por_separado():
    validar([REP])
    v4 = hallazgos(regla="V4")
    assert v4, "V4 debería revisar el silo"
    assert all("silo" in (h[2] or "") for h in v4)


# ================================================================ idempotencia
def test_validar_dos_veces_no_duplica():
    validar([REP])
    n1 = len(hallazgos())
    validar([REP])
    n2 = len(hallazgos())
    assert n1 == n2


def test_un_hallazgo_resuelto_no_se_borra():
    """Si Control de Producción ya dictaminó algo, el motor no lo pisa."""
    validar([REP])
    with db() as cx:
        cx.execute("""UPDATE alze.validacion SET resuelta=TRUE, resuelta_por='prueba',
                      nota_resolucion='dictaminado' WHERE reporte_id=%s AND regla='V3'""", (REP,))
        antes = cx.execute("""SELECT count(*) FROM alze.validacion
                              WHERE reporte_id=%s AND resuelta""", (REP,)).fetchone()[0]
    validar([REP])
    with db() as cx:
        despues = cx.execute("""SELECT count(*) FROM alze.validacion
                                WHERE reporte_id=%s AND resuelta""", (REP,)).fetchone()[0]
        cx.execute("""UPDATE alze.validacion SET resuelta=FALSE, resuelta_por=NULL,
                      nota_resolucion=NULL WHERE reporte_id=%s""", (REP,))
    assert despues == antes and antes > 0


def test_cada_reporte_recibe_su_veredicto():
    res = validar(["26-08-05-S03", "26-08-07-S03", "26-08-08-S03"])
    assert len(res) == 3
    for r in res:
        assert r["total"] > 0
        assert r["ok"] + r["warn"] + r["error"] + r["no_verificable"] == r["total"]


def test_una_regla_que_truena_no_tumba_el_motor():
    """Si una regla falla, se registra y las demás siguen corriendo."""
    with db() as cx:
        cx.execute("""UPDATE app.regla_validacion
                      SET parametros='{"tolerancia_puntos": "no-soy-numero"}'::jsonb
                      WHERE codigo='V3'""")
    try:
        res = validar([REP])
        assert res[0]["total"] > 5, "El motor se detuvo por una regla mal configurada"
    finally:
        with db() as cx:
            cx.execute("""UPDATE app.regla_validacion
                          SET parametros='{"tolerancia_puntos": 0.02}'::jsonb
                          WHERE codigo='V3'""")
