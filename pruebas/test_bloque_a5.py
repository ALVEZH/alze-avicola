"""
Pruebas del A5 — editor de catalogos.
Verifica que los pendientes historicos del proyecto (P-01b, P-03, P-22)
efectivamente se pueden cerrar capturando en pantalla.
"""
from urllib.parse import unquote

import httpx
import psycopg
import pytest

from test_bloque_a import BASE, CLAVE_BUENA, db, entrar, usuarios_de_prueba  # noqa: F401


CATALOGOS = ["unidades", "casetas", "razas", "alimentos", "envases",
             "silos", "parvadas", "estandares"]


# ------------------------------------------------------------------ lectura
@pytest.mark.parametrize("clave", CATALOGOS)
def test_cada_catalogo_abre(clave):
    c, _ = entrar("pr_oper")
    r = c.get(f"/catalogos/{clave}", follow_redirects=False)
    assert r.status_code == 200


def test_catalogo_inexistente_da_404():
    c, _ = entrar("pr_oper")
    assert c.get("/catalogos/no_existe", follow_redirects=False).status_code == 404


def test_lista_muestra_los_ocho():
    c, _ = entrar("pr_oper")
    html = c.get("/catalogos").text
    for clave in CATALOGOS:
        assert f"/catalogos/{clave}" in html


# -------------------------------------------------------------- permisos
def test_consulta_ve_pero_no_escribe():
    c, _ = entrar("pr_cons")
    assert c.get("/catalogos/razas", follow_redirects=False).status_code == 200
    r = c.post("/catalogos/razas", data={"accion": "editar", "pk_raza": "hyline_w80",
                                         "campo_nombre": "PIRATEADO"}, follow_redirects=False)
    assert r.status_code == 403
    with db() as cx:
        n = cx.execute("SELECT nombre FROM alze.dim_raza WHERE raza='hyline_w80'").fetchone()[0]
    assert n != "PIRATEADO"


def test_consulta_no_edita_parvadas():
    c, _ = entrar("pr_cons")
    r = c.post("/catalogos/parvadas", data={"accion": "editar", "pk_parvada_id": "x"},
               follow_redirects=False)
    assert r.status_code == 403


# ------------------------------------------ P-22: capacidades de caseta
def test_p22_capacidad_de_caseta_es_editable():
    """El censo dice que S06 tiene mas casetas de las que el catalogo contempla."""
    c, _ = entrar("pr_oper")
    with db() as cx:
        antes = cx.execute("SELECT capacidad_aves FROM alze.dim_caseta "
                           "WHERE caseta_id='S06-C1'").fetchone()[0]
    nuevo = antes + 1000
    r = c.post("/catalogos/casetas",
               data={"accion": "editar", "pk_caseta_id": "S06-C1",
                     "campo_capacidad_aves": str(nuevo)}, follow_redirects=False)
    assert r.status_code == 303
    with db() as cx:
        despues = cx.execute("SELECT capacidad_aves FROM alze.dim_caseta "
                             "WHERE caseta_id='S06-C1'").fetchone()[0]
        cx.execute("UPDATE alze.dim_caseta SET capacidad_aves=%s WHERE caseta_id='S06-C1'", (antes,))
    assert despues == nuevo


def test_p22_se_puede_dar_de_alta_la_caseta_faltante():
    """
    Una caseta que el papel trae y el catálogo no se da de alta desde la pantalla.

    Antes usaba S06-C6, que entonces no existía; desde sql_f13 (13-nov-2026) S06-C6 está en el
    catálogo con su parvada, y borrarla rompía la llave foránea. Se usa una caseta que no existe.
    """
    c, _ = entrar("pr_oper")
    with db() as cx:
        cx.execute("DELETE FROM alze.dim_caseta WHERE caseta_id='S06-C99'")
    r = c.post("/catalogos/casetas",
               data={"accion": "crear", "campo_caseta_id": "S06-C99", "campo_unidad_id": "S06",
                     "campo_caseta": "99", "campo_capacidad_aves": "18000"},
               follow_redirects=False)
    assert r.status_code == 303
    with db() as cx:
        fila = cx.execute("SELECT capacidad_aves FROM alze.dim_caseta "
                          "WHERE caseta_id='S06-C99'").fetchone()
        cx.execute("DELETE FROM alze.dim_caseta WHERE caseta_id='S06-C99'")
    assert fila and fila[0] == 18000


# --------------------------------------------- P-01b: censo de parvadas
def test_p01b_fecha_de_ingreso_y_aves_se_capturan():
    c, _ = entrar("pr_oper")
    with db() as cx:
        pid = cx.execute("SELECT parvada_id FROM alze.parvada "
                         "WHERE fecha_ingreso IS NULL ORDER BY parvada_id LIMIT 1").fetchone()[0]
    r = c.post("/catalogos/parvadas",
               data={"accion": "editar", "pk_parvada_id": pid,
                     "campo_fecha_ingreso": "2025-06-19", "campo_aves_alojadas": "30000",
                     "campo_origen": "confirmado"}, follow_redirects=False)
    assert r.status_code == 303
    with db() as cx:
        f = cx.execute("SELECT fecha_ingreso, aves_alojadas, origen FROM alze.parvada "
                       "WHERE parvada_id=%s", (pid,)).fetchone()
        cx.execute("UPDATE alze.parvada SET fecha_ingreso=NULL, aves_alojadas=NULL, "
                   "origen='deducido' WHERE parvada_id=%s", (pid,))
    assert str(f[0]) == "2025-06-19" and f[1] == 30000 and f[2] == "confirmado"


def test_p01b_aves_negativas_se_rechazan_sin_romper():
    """La restriccion CHECK debe traducirse en mensaje, no en error 500."""
    c, _ = entrar("pr_oper")
    with db() as cx:
        pid = cx.execute("SELECT parvada_id FROM alze.parvada LIMIT 1").fetchone()[0]
    r = c.post("/catalogos/parvadas",
               data={"accion": "editar", "pk_parvada_id": pid, "campo_aves_alojadas": "-5"},
               follow_redirects=False)
    assert r.status_code == 303
    assert "msg=" in unquote(r.headers["location"])


# ------------------------------------------------ P-03: curva de estandar
def test_p03_se_puede_capturar_la_curva():
    """
    Llave compuesta (raza, semana): el editor debe manejarla.

    Desde el 30-nov-2026 la semana 99 de Hy-Line existe de verdad (F17, DEC-019): la prueba la borraba
    antes y después, y en producción se llevó la fila real el 1-dic. Ahora guarda lo que había y lo
    devuelve, pase lo que pase.
    """
    c, _ = entrar("pr_oper")
    with db() as cx:
        cur = cx.execute("SELECT * FROM alze.estandar WHERE raza='hyline_w80' AND semana=99")
        columnas = [d.name for d in cur.description]
        respaldo = cur.fetchone()
        cx.execute("DELETE FROM alze.estandar WHERE raza='hyline_w80' AND semana=99")
    try:
        r = c.post("/catalogos/estandares",
                   data={"accion": "crear", "campo_raza": "hyline_w80", "campo_semana": "99",
                         "campo_pct_postura": "62.5", "campo_consumo_g_ave_dia": "106.4",
                         "campo_fuente": "prueba automatizada"}, follow_redirects=False)
        assert r.status_code == 303
        with db() as cx:
            f = cx.execute("SELECT pct_postura, consumo_g_ave_dia FROM alze.estandar "
                           "WHERE raza='hyline_w80' AND semana=99").fetchone()
        assert f and float(f[0]) == 62.5 and float(f[1]) == 106.4
    finally:
        with db() as cx:
            cx.execute("DELETE FROM alze.estandar WHERE raza='hyline_w80' AND semana=99")
            if respaldo:
                cx.execute(f"INSERT INTO alze.estandar ({','.join(columnas)}) "
                           f"VALUES ({','.join(['%s'] * len(columnas))})", respaldo)


def test_p03_semana_fuera_de_rango_se_rechaza():
    c, _ = entrar("pr_oper")
    r = c.post("/catalogos/estandares",
               data={"accion": "crear", "campo_raza": "hyline_w80", "campo_semana": "500",
                     "campo_pct_postura": "50"}, follow_redirects=False)
    assert r.status_code == 303
    with db() as cx:
        n = cx.execute("SELECT count(*) FROM alze.estandar WHERE semana=500").fetchone()[0]
    assert n == 0


# ------------------------------------------------------- integridad general
def test_llave_repetida_da_mensaje_no_error():
    c, _ = entrar("pr_oper")
    r = c.post("/catalogos/razas",
               data={"accion": "crear", "campo_raza": "hyline_w80", "campo_nombre": "Duplicada",
                     "campo_color_huevo": "blanco"}, follow_redirects=False)
    assert r.status_code == 303
    assert "Ya existe" in unquote(r.headers["location"])


def test_referencia_inexistente_da_mensaje_no_error():
    c, _ = entrar("pr_oper")
    r = c.post("/catalogos/casetas",
               data={"accion": "crear", "campo_caseta_id": "ZZ-C1", "campo_unidad_id": "NO_EXISTE",
                     "campo_caseta": "1", "campo_capacidad_aves": "100"}, follow_redirects=False)
    assert r.status_code == 303
    with db() as cx:
        n = cx.execute("SELECT count(*) FROM alze.dim_caseta WHERE caseta_id='ZZ-C1'").fetchone()[0]
    assert n == 0


def test_vacio_se_guarda_como_null_no_como_cero():
    """Regla del proyecto: un null explicito vale mas que un cero inventado."""
    c, _ = entrar("pr_oper")
    with db() as cx:
        pid = cx.execute("SELECT parvada_id FROM alze.parvada "
                         "WHERE aves_alojadas IS NULL LIMIT 1").fetchone()[0]
    c.post("/catalogos/parvadas", data={"accion": "editar", "pk_parvada_id": pid,
                                        "campo_aves_alojadas": ""}, follow_redirects=False)
    with db() as cx:
        v = cx.execute("SELECT aves_alojadas FROM alze.parvada WHERE parvada_id=%s", (pid,)).fetchone()[0]
    assert v is None


def test_la_edicion_queda_auditada():
    c, _ = entrar("pr_oper")
    with db() as cx:
        antes = cx.execute("SELECT count(*) FROM app.auditoria "
                           "WHERE accion='catalogo_editar'").fetchone()[0]
        n0 = cx.execute("SELECT notas FROM alze.dim_envase WHERE tipo_envase='tarima'").fetchone()[0]
    c.post("/catalogos/envases", data={"accion": "editar", "pk_tipo_envase": "tarima",
                                       "campo_notas": "Nota de prueba"}, follow_redirects=False)
    with db() as cx:
        despues = cx.execute("SELECT count(*) FROM app.auditoria "
                             "WHERE accion='catalogo_editar'").fetchone()[0]
        cx.execute("UPDATE alze.dim_envase SET notas=%s WHERE tipo_envase='tarima'", (n0,))
    assert despues > antes


def test_columnas_no_editables_no_se_tocan():
    """caseta_id es la llave: aunque se mande, no debe cambiar."""
    c, _ = entrar("pr_oper")
    c.post("/catalogos/casetas", data={"accion": "editar", "pk_caseta_id": "S01-C1",
                                       "campo_caseta_id": "HACKEADO"}, follow_redirects=False)
    with db() as cx:
        n = cx.execute("SELECT count(*) FROM alze.dim_caseta WHERE caseta_id='HACKEADO'").fetchone()[0]
        v = cx.execute("SELECT count(*) FROM alze.dim_caseta WHERE caseta_id='S01-C1'").fetchone()[0]
    assert n == 0 and v == 1
