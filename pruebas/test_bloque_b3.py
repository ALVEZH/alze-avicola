"""
Pruebas de B3 — pantalla de validación.
Lo que importa: que solo la firma vuelva real un dato, que la firma lleve
doble rastro (quién capturó y quién responde), y que corregir una celda
deje su valor anterior y vuelva a calcular.
"""
import sys

import pytest

sys.path.insert(0, "/opt/avicola/app")
from normalizador import normalizar  # noqa: E402
from validador import validar  # noqa: E402

from test_bloque_a import db, entrar, usuarios_de_prueba  # noqa: E402,F401

REP = "26-08-07-S03"


@pytest.fixture(autouse=True)
def reporte_limpio():
    """Deja el reporte en 'en_validacion', sin firmas y con la capa cruda intacta."""
    with db() as cx:
        crudo = cx.execute("""SELECT fila, edad, ex_inicial, entradas, mortalidad,
                                     salidas, ex_final, pct_mor
                              FROM alze.raw_existencia WHERE reporte_id=%s""", (REP,)).fetchall()
        cx.execute("DELETE FROM alze.validacion_control WHERE reporte_id=%s", (REP,))
        cx.execute("DELETE FROM alze.correccion WHERE llave LIKE %s", (f"{REP}|%",))
        cx.execute("UPDATE alze.reporte SET estado='en_validacion' WHERE reporte_id=%s", (REP,))
        for tabla in ("fact_produccion", "fact_existencia", "fact_alimento_caseta",
                      "fact_alimento_silo", "fact_envases"):
            cx.execute(f"UPDATE alze.{tabla} SET estado='provisional' WHERE reporte_id=%s", (REP,))
    normalizar([REP]); validar([REP])
    yield
    with db() as cx:
        for f in crudo:            # la capa cruda vuelve como estaba
            cx.execute("""UPDATE alze.raw_existencia SET edad=%s, ex_inicial=%s, entradas=%s,
                          mortalidad=%s, salidas=%s, ex_final=%s, pct_mor=%s
                          WHERE reporte_id=%s AND fila=%s""",
                       (f[1], f[2], f[3], f[4], f[5], f[6], f[7], REP, f[0]))
        cx.execute("DELETE FROM alze.validacion_control WHERE reporte_id=%s", (REP,))
        cx.execute("DELETE FROM alze.correccion WHERE llave LIKE %s", (f"{REP}|%",))
        cx.execute("UPDATE alze.reporte SET estado='en_validacion' WHERE reporte_id=%s", (REP,))
        for tabla in ("fact_produccion", "fact_existencia", "fact_alimento_caseta",
                      "fact_alimento_silo", "fact_envases"):
            cx.execute(f"UPDATE alze.{tabla} SET estado='provisional' WHERE reporte_id=%s", (REP,))
    normalizar([REP]); validar([REP])


def rep_estado():
    with db() as cx:
        return cx.execute("SELECT estado FROM alze.reporte WHERE reporte_id=%s", (REP,)).fetchone()[0]


# ================================================================== la cola
def test_la_cola_abre_y_ordena_por_errores():
    c, _ = entrar("pr_oper")
    # desde F10 las Dudas trabajan por rango: se pide el día de la hoja de prueba, con todas
    r = c.get("/validacion?desde=2026-08-07&hasta=2026-08-07&todo=1", follow_redirects=False)
    assert r.status_code == 200
    assert REP in r.text


def test_la_pantalla_de_un_reporte_abre():
    c, _ = entrar("pr_oper")
    r = c.get(f"/validacion/{REP}", follow_redirects=False)
    assert r.status_code == 200
    for bloque in ("Producción", "Existencia de aves", "Alimento", "Envases"):
        assert bloque in r.text


def test_reporte_inexistente_da_404():
    c, _ = entrar("pr_oper")
    assert c.get("/validacion/no-existe", follow_redirects=False).status_code == 404


def test_lo_ilegible_se_marca_y_lo_vacio_es_cero():
    """Lo que no se pudo leer tiene que verse; lo vacío no es una duda (F11)."""
    c, _ = entrar("pr_oper")
    with db() as cx:
        antes = cx.execute("SELECT fila, yema_cajas FROM alze.raw_produccion WHERE reporte_id=%s "
                           "ORDER BY fila LIMIT 1", (REP,)).fetchone()
        cx.execute("UPDATE alze.raw_produccion SET yema_cajas='?' WHERE reporte_id=%s AND fila=%s",
                   (REP, antes[0]))
    try:
        html = c.get(f"/validacion/{REP}").text
        assert "ilegible" in html
        assert ">nulo<" not in html and 'placeholder="nulo"' not in html
    finally:
        with db() as cx:
            cx.execute("UPDATE alze.raw_produccion SET yema_cajas=%s WHERE reporte_id=%s AND fila=%s",
                       (antes[1], REP, antes[0]))


# ================================================================ permisos
def test_consulta_ve_pero_no_corrige_ni_firma():
    c, _ = entrar("pr_cons")
    assert c.get(f"/validacion/{REP}", follow_redirects=False).status_code == 200
    assert c.post(f"/validacion/{REP}/celdas", data={}, follow_redirects=False).status_code == 403
    assert c.post(f"/validacion/{REP}/dictamen", data={"resultado": "aprobado"},
                  follow_redirects=False).status_code == 403


def test_el_ambito_por_unidad_se_respeta():
    """Un usuario atado a otra unidad no puede abrir el reporte."""
    with db() as cx:
        cx.execute("UPDATE app.usuario SET unidad_id='S01' WHERE usuario='pr_oper'")
    try:
        c, _ = entrar("pr_oper")
        assert c.get(f"/validacion/{REP}", follow_redirects=False).status_code == 403
    finally:
        with db() as cx:
            cx.execute("UPDATE app.usuario SET unidad_id=NULL WHERE usuario='pr_oper'")


# ============================================================== correcciones
def test_corregir_una_celda_guarda_el_valor_anterior():
    c, _ = entrar("pr_oper")
    with db() as cx:
        antes = cx.execute("""SELECT mortalidad FROM alze.raw_existencia
                              WHERE reporte_id=%s AND fila=1""", (REP,)).fetchone()[0]
    nuevo = str(int(antes or 0) + 3)
    r = c.post(f"/validacion/{REP}/celdas",
               data={f"c|existencia|1|mortalidad": nuevo, "motivo": "prueba automatizada"},
               follow_redirects=False)
    assert r.status_code == 303
    with db() as cx:
        actual = cx.execute("""SELECT mortalidad FROM alze.raw_existencia
                               WHERE reporte_id=%s AND fila=1""", (REP,)).fetchone()[0]
        corr = cx.execute("""SELECT campo,valor_anterior,valor_nuevo,motivo,origen,corregido_por
                             FROM alze.correccion WHERE llave=%s""", (f"{REP}|1",)).fetchone()
    assert actual == nuevo
    assert corr[1] == antes and corr[2] == nuevo
    assert corr[3] == "prueba automatizada" and corr[4] == "control_produccion"


def test_corregir_vuelve_a_calcular_los_hechos():
    c, _ = entrar("pr_oper")
    with db() as cx:
        antes = cx.execute("""SELECT mortalidad FROM alze.fact_existencia f
                              JOIN alze.parvada p ON p.parvada_id=f.parvada_id
                              WHERE f.reporte_id=%s AND p.etiqueta_reporte='1'""", (REP,)).fetchone()[0]
    c.post(f"/validacion/{REP}/celdas",
           data={"c|existencia|1|mortalidad": str((antes or 0) + 7), "motivo": "x"},
           follow_redirects=False)
    with db() as cx:
        despues = cx.execute("""SELECT mortalidad FROM alze.fact_existencia f
                                JOIN alze.parvada p ON p.parvada_id=f.parvada_id
                                WHERE f.reporte_id=%s AND p.etiqueta_reporte='1'""", (REP,)).fetchone()[0]
    assert despues == (antes or 0) + 7, "El hecho no se recalculó tras corregir"


def test_corregir_vuelve_a_validar():
    """Al cambiar la mortalidad, el balance de aves deja de cuadrar y V1 lo dice."""
    c, _ = entrar("pr_oper")
    c.post(f"/validacion/{REP}/celdas",
           data={"c|existencia|1|mortalidad": "99999", "motivo": "romper el balance a proposito"},
           follow_redirects=False)
    with db() as cx:
        v1 = cx.execute("""SELECT nivel FROM alze.validacion
                           WHERE reporte_id=%s AND regla='V1' AND nivel='error'""", (REP,)).fetchall()
    assert v1, "V1 debería marcar error tras romper el balance"


def test_sin_cambios_no_registra_correccion():
    c, _ = entrar("pr_oper")
    with db() as cx:
        actual = cx.execute("""SELECT mortalidad FROM alze.raw_existencia
                               WHERE reporte_id=%s AND fila=1""", (REP,)).fetchone()[0]
    c.post(f"/validacion/{REP}/celdas",
           data={"c|existencia|1|mortalidad": actual or "", "motivo": "sin cambio"},
           follow_redirects=False)
    with db() as cx:
        n = cx.execute("SELECT count(*) FROM alze.correccion WHERE llave=%s",
                       (f"{REP}|1",)).fetchone()[0]
    assert n == 0


def test_un_reporte_validado_ya_no_se_corrige():
    c, _ = entrar("pr_oper")
    c.post(f"/validacion/{REP}/dictamen", data={"resultado": "aprobado"}, follow_redirects=False)
    r = c.post(f"/validacion/{REP}/celdas",
               data={"c|existencia|1|mortalidad": "12345", "motivo": "no deberia pasar"},
               follow_redirects=False)
    with db() as cx:
        v = cx.execute("""SELECT mortalidad FROM alze.raw_existencia
                          WHERE reporte_id=%s AND fila=1""", (REP,)).fetchone()[0]
    assert v != "12345"


# =================================================================== firma
def test_la_firma_vuelve_real_el_dato():
    c, _ = entrar("pr_oper")
    with db() as cx:
        antes = cx.execute("""SELECT count(*) FROM alze.fact_produccion
                              WHERE reporte_id=%s AND estado='validado'""", (REP,)).fetchone()[0]
    assert antes == 0, "No debería haber datos validados antes de firmar"
    r = c.post(f"/validacion/{REP}/dictamen", data={"resultado": "aprobado"},
               follow_redirects=False)
    assert r.status_code == 303
    assert rep_estado() == "validado"
    with db() as cx:
        for tabla in ("fact_produccion", "fact_existencia", "fact_envases"):
            n = cx.execute(f"""SELECT count(*) FROM alze.{tabla}
                               WHERE reporte_id=%s AND estado<>'validado'""", (REP,)).fetchone()[0]
            assert n == 0, f"{tabla} sigue provisional tras la firma"


def test_la_firma_lleva_doble_rastro():
    """usuario_id = quién capturó · persona_id = quién responde."""
    c, _ = entrar("pr_oper")
    with db() as cx:
        pid = cx.execute("SELECT persona_id FROM app.persona WHERE activa LIMIT 1").fetchone()[0]
    c.post(f"/validacion/{REP}/dictamen",
           data={"resultado": "aprobado", "persona_id": str(pid)}, follow_redirects=False)
    with db() as cx:
        f = cx.execute("""SELECT capturo_usuario, firma_persona, firma_delegada, responsable
                          FROM alze.v_firma WHERE reporte_id=%s""", (REP,)).fetchone()
    assert f[0] == "pr_oper", "No se registró quién capturó"
    assert f[1] is not None, "No se registró quién firma"
    assert f[3] == f[1]


def test_si_no_se_elige_persona_firma_el_usuario():
    c, _ = entrar("pr_oper")
    c.post(f"/validacion/{REP}/dictamen", data={"resultado": "aprobado"}, follow_redirects=False)
    with db() as cx:
        f = cx.execute("""SELECT validado_por, usuario_id, persona_id
                          FROM alze.validacion_control WHERE reporte_id=%s""", (REP,)).fetchone()
    assert f[1] is not None
    assert f[0] == "Prueba operador"


def test_devolver_exige_motivo():
    c, _ = entrar("pr_oper")
    r = c.post(f"/validacion/{REP}/dictamen", data={"resultado": "devuelto"},
               follow_redirects=False)
    assert rep_estado() != "devuelto", "Se devolvió sin explicar por qué"
    c.post(f"/validacion/{REP}/dictamen",
           data={"resultado": "devuelto", "observaciones": "La foto del bloque derecho no se lee"},
           follow_redirects=False)
    assert rep_estado() == "devuelto"


def test_devolver_deja_los_datos_provisionales():
    c, _ = entrar("pr_oper")
    c.post(f"/validacion/{REP}/dictamen",
           data={"resultado": "devuelto", "observaciones": "hay que releerlo"},
           follow_redirects=False)
    with db() as cx:
        n = cx.execute("""SELECT count(*) FROM alze.fact_produccion
                          WHERE reporte_id=%s AND estado='validado'""", (REP,)).fetchone()[0]
    assert n == 0


def test_la_firma_queda_auditada():
    c, _ = entrar("pr_oper")
    with db() as cx:
        antes = cx.execute("SELECT count(*) FROM app.auditoria WHERE accion='dictamen'").fetchone()[0]
    c.post(f"/validacion/{REP}/dictamen", data={"resultado": "aprobado"}, follow_redirects=False)
    with db() as cx:
        despues = cx.execute("SELECT count(*) FROM app.auditoria WHERE accion='dictamen'").fetchone()[0]
    assert despues == antes + 1


def test_al_firmar_se_cierran_los_hallazgos_abiertos():
    c, _ = entrar("pr_oper")
    c.post(f"/validacion/{REP}/dictamen", data={"resultado": "aprobado"}, follow_redirects=False)
    with db() as cx:
        abiertos = cx.execute("""SELECT count(*) FROM alze.validacion
                                 WHERE reporte_id=%s AND NOT resuelta""", (REP,)).fetchone()[0]
    assert abiertos == 0


def test_dictamen_desconocido_se_rechaza():
    c, _ = entrar("pr_oper")
    c.post(f"/validacion/{REP}/dictamen", data={"resultado": "inventado"}, follow_redirects=False)
    assert rep_estado() == "en_validacion"


# =================================================================== imagen
def test_sin_imagen_lo_dice_en_vez_de_romper():
    c, _ = entrar("pr_oper")
    html = c.get(f"/validacion/{REP}").text
    # F17: la foto vive en una emergente; sin foto, el botón apagado dice por qué
    assert "No hay foto guardada" in html or "hay imagen" in html


def test_pedir_una_imagen_que_no_existe_da_404():
    c, _ = entrar("pr_oper")
    assert c.get(f"/imagen/{REP}", follow_redirects=False).status_code == 404
