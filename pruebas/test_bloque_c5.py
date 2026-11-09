"""
Pruebas de C4/C5 — inicio en el tablero, flujo diario, reporte formal y
tablas dinámicas.

Lo que más importa: que **cotejar y firmar sigan siendo dos actos distintos**.
Si dar OK firmara, se estaría firmando foto por foto sin ver el día completo,
que es justo cuando se notan los faltantes.
"""
import io
import os
import sys
from datetime import date

import openpyxl
import pytest

sys.path.insert(0, "/opt/avicola/app")
os.environ.setdefault("AVICOLA_DB_DSN", next(
    l.split("=", 1)[1].strip() for l in open("/opt/avicola/.env", encoding="utf-8")
    if l.startswith("AVICOLA_DB_DSN=")))

from test_bloque_a import BASE, db, entrar, usuarios_de_prueba  # noqa: E402,F401

DIA = date(2026, 8, 7)
FACTS = ("fact_produccion", "fact_existencia", "fact_alimento_caseta",
         "fact_alimento_silo", "fact_envases")


@pytest.fixture
def dia_limpio():
    """Deja el día como estaba: ni cotejado ni cerrado."""
    def restaurar():
        with db() as cx:
            cx.execute("UPDATE alze.reporte SET cotejado_en=NULL, cotejado_por=NULL, "
                       "cotejo_nota=NULL WHERE fecha=%s", (DIA,))
            cx.execute("DELETE FROM alze.cierre_dia WHERE fecha=%s", (DIA,))
            reps = [r[0] for r in cx.execute(
                "SELECT reporte_id FROM alze.reporte WHERE fecha=%s", (DIA,)).fetchall()]
            for rid in reps:
                cx.execute("DELETE FROM alze.validacion_control WHERE reporte_id=%s", (rid,))
                cx.execute("UPDATE alze.reporte SET estado='en_validacion' WHERE reporte_id=%s",
                           (rid,))
                for t in FACTS:
                    cx.execute(f"UPDATE alze.{t} SET estado='provisional' WHERE reporte_id=%s",
                               (rid,))
    restaurar()
    yield
    restaurar()



@pytest.fixture
def segundo_reporte():
    """Un reporte extra del mismo día, para poder probar el «a medias»."""
    rid = f"prueba-c5-{DIA}"
    with db() as cx:
        unidad = cx.execute("""SELECT unidad_id FROM alze.dim_unidad
                               WHERE activa AND unidad_id <> 'S03' ORDER BY unidad_id
                               LIMIT 1""").fetchone()[0]
        cx.execute("DELETE FROM alze.reporte WHERE reporte_id=%s", (rid,))
        cx.execute("""INSERT INTO alze.reporte
                      (reporte_id,unidad_id,fecha,archivo_origen,estado,
                       n_casetas_leidas,procesado_por)
                      VALUES (%s,%s,%s,'prueba.jpg','en_validacion',0,'prueba')""",
                   (rid, unidad, DIA))
    yield rid
    with db() as cx:
        cx.execute("DELETE FROM alze.validacion_control WHERE reporte_id=%s", (rid,))
        cx.execute("DELETE FROM alze.reporte WHERE reporte_id=%s", (rid,))


def reportes_del_dia():
    with db() as cx:
        return [r[0] for r in cx.execute(
            "SELECT reporte_id FROM alze.reporte WHERE fecha=%s ORDER BY unidad_id",
            (DIA,)).fetchall()]


# =============================================== 1 · el inicio es el tablero
def test_la_raiz_lleva_a_la_semana_sea_quien_sea():
    """Hasta el 5-nov-2026 el inicio era el tablero de un día; ahora es la semana (F9)."""
    for perfil in ("pr_root", "pr_oper", "pr_cons"):
        c, _ = entrar(perfil)
        r = c.get("/", follow_redirects=False)
        assert r.status_code == 303
        assert r.headers["location"] == "/semana", f"{perfil} no cayó en la semana"


def test_sin_sesion_la_raiz_lleva_a_entrar():
    import httpx
    r = httpx.get(f"{BASE}/", follow_redirects=False, timeout=20)
    assert r.headers["location"] == "/entrar"


def test_al_entrar_se_llega_a_la_semana():
    """Desde F9 el inicio es la semana; el tablero es una pestaña del día (F10)."""
    c, r = entrar("pr_oper")
    assert r.status_code == 303
    seguido = c.get(r.headers["location"], follow_redirects=False)
    destino = seguido.headers.get("location", r.headers["location"])
    assert "/semana" in destino or "Semana del" in seguido.text


def test_la_semana_es_lo_primero_del_menu_y_el_tablero_sigue_abriendo():
    """Desde F9 el menú sigue el proceso: la semana va primero. Desde F10 el tablero ya no es
    entrada del menú —es la pestaña «Cómo vamos» del día— pero su ruta sigue abriendo."""
    c, _ = entrar("pr_cons")
    r = c.get("/tablero", follow_redirects=False)
    assert r.status_code == 200 and "Cómo vamos" in r.text
    html = r.text
    i_sem = html.index('href="/semana"')
    assert 'href="/tablero"' not in html, "El tablero ya no va en el menú: es pestaña del día"
    for otra in ('href="/reporte"', 'href="/reportes"', 'href="/catalogos"', 'href="/manual"'):
        if otra in html:
            assert i_sem < html.index(otra), f"{otra} aparece antes que la semana"


# ================================================= 2 y 3 · el flujo diario
def test_la_lista_de_dias_vive_en_la_semana():
    """Desde F9 la lista de días es la semana; la ruta vieja lleva ahí y el texto sigue."""
    c, _ = entrar("pr_oper")
    r = c.get("/dia", follow_redirects=False)
    assert r.status_code == 301 and r.headers["location"] == "/semana"
    assert "Cotejar y firmar son dos actos distintos" in c.get("/semana").text


def test_el_dia_muestra_sus_reportes_y_su_avance(dia_limpio):
    c, _ = entrar("pr_oper")
    html = c.get(f"/dia/{DIA}").text
    for rid in reportes_del_dia():
        assert rid in html
    assert "Cotejados" in html


def test_dar_ok_coteja_pero_no_firma(dia_limpio):
    """La invariante del bloque: dar OK no convierte el dato en real."""
    rid = reportes_del_dia()[0]
    c, _ = entrar("pr_oper")
    r = c.post(f"/dia/{DIA}/ok/{rid}", data={"aun_con_errores": "1", "nota": "revisado"},
               follow_redirects=False)
    assert r.status_code == 303
    with db() as cx:
        f = cx.execute("SELECT cotejado_en, cotejado_por, estado, cotejo_nota "
                       "FROM alze.reporte WHERE reporte_id=%s", (rid,)).fetchone()
        provisionales = cx.execute(
            "SELECT count(*) FROM alze.fact_produccion WHERE reporte_id=%s AND estado='validado'",
            (rid,)).fetchone()[0]
    assert f[0] is not None and f[1] == "pr_oper" and f[3] == "revisado"
    assert f[2] != "validado", "Dar OK firmó el reporte, y no debe"
    assert provisionales == 0, "Dar OK convirtió los hechos en validados"


def test_dar_ok_lleva_al_siguiente_pendiente(dia_limpio, segundo_reporte):
    reps = reportes_del_dia()
    assert len(reps) >= 2
    c, _ = entrar("pr_oper")
    r = c.post(f"/dia/{DIA}/ok/{reps[0]}", data={"aun_con_errores": "1"},
               follow_redirects=False)
    assert "/validacion/" in r.headers["location"]
    assert f"dia={DIA}" in r.headers["location"]


def test_con_errores_abiertos_pide_confirmar_antes_de_dar_ok(dia_limpio):
    """Un OK dado sin ver los errores es peor que no tener el paso."""
    with db() as cx:
        rid = cx.execute("""SELECT r.reporte_id FROM alze.reporte r
                            JOIN alze.validacion v ON v.reporte_id=r.reporte_id
                            WHERE r.fecha=%s AND v.nivel='error' AND NOT v.resuelta
                            LIMIT 1""", (DIA,)).fetchone()
    if not rid:
        pytest.skip("Ningún reporte de ese día tiene errores abiertos")
    c, _ = entrar("pr_oper")
    r = c.post(f"/dia/{DIA}/ok/{rid[0]}", data={}, follow_redirects=False)
    assert "error" in r.headers["location"].lower() or "%" in r.headers["location"]
    with db() as cx:
        assert cx.execute("SELECT cotejado_en FROM alze.reporte WHERE reporte_id=%s",
                          (rid[0],)).fetchone()[0] is None


def test_el_asistente_dice_en_que_paso_vas(dia_limpio):
    rid = reportes_del_dia()[0]
    c, _ = entrar("pr_oper")
    html = c.get(f"/validacion/{rid}?dia={DIA}").text
    assert "Paso" in html and "de" in html
    assert "no firma nada" in html.lower() or "No firma nada" in html


def test_sin_dia_la_validacion_se_ve_como_siempre():
    rid = reportes_del_dia()[0]
    c, _ = entrar("pr_oper")
    html = c.get(f"/validacion/{rid}").text
    assert 'href="/validacion?semana=' in html, "Vuelve a Dudas, no a una cola plana"
    assert "Doy OK" not in html, "El asistente no debe aparecer fuera del flujo del día"


def test_no_se_puede_cerrar_el_dia_a_medias(dia_limpio, segundo_reporte):
    """
    La regla que sostiene todo el flujo. Los datos reales traen un solo
    reporte por día, así que se agrega uno sintético: sin dos, esta regla
    no se puede comprobar.
    """
    reps = reportes_del_dia()
    assert len(reps) >= 2
    c, _ = entrar("pr_oper")
    c.post(f"/dia/{DIA}/ok/{reps[0]}", data={"aun_con_errores": "1"}, follow_redirects=False)
    r = c.post(f"/dia/{DIA}/cerrar", data={}, follow_redirects=False)
    from urllib.parse import unquote
    assert "cotejar" in unquote(r.headers["location"]).lower()
    with db() as cx:
        assert cx.execute("SELECT count(*) FROM alze.cierre_dia WHERE fecha=%s",
                          (DIA,)).fetchone()[0] == 0


def test_cotejado_todo_el_dia_se_puede_cerrar_y_firmar(dia_limpio):
    """El acto que convierte el día en real, una sola vez y viendo el conjunto."""
    reps = reportes_del_dia()
    c, _ = entrar("pr_oper")
    for rid in reps:
        c.post(f"/dia/{DIA}/ok/{rid}", data={"aun_con_errores": "1"}, follow_redirects=False)
    with db() as cx:
        persona = cx.execute("SELECT persona_id FROM app.persona WHERE activa LIMIT 1").fetchone()
    if not persona:
        pytest.skip("No hay personas en el catálogo")
    r = c.post(f"/dia/{DIA}/cerrar", data={"persona_id": persona[0], "nota": "cierre de prueba"},
               follow_redirects=False)
    assert r.status_code == 303
    assert f"/reporte/dia/{DIA}" in r.headers["location"]
    with db() as cx:
        cierre = cx.execute("SELECT usuario_txt, persona_id, reportes FROM alze.cierre_dia "
                            "WHERE fecha=%s", (DIA,)).fetchone()
        sin_firmar = cx.execute("SELECT count(*) FROM alze.reporte WHERE fecha=%s "
                                "AND estado <> 'validado'", (DIA,)).fetchone()[0]
        hechos = cx.execute("SELECT count(*) FROM alze.fact_produccion f "
                            "JOIN alze.reporte r ON r.reporte_id=f.reporte_id "
                            "WHERE r.fecha=%s AND f.vigente AND f.estado <> 'validado'",
                            (DIA,)).fetchone()[0]
    assert cierre[0] == "pr_oper", "Falta el rastro de quién capturó la firma"
    assert cierre[1] == persona[0], "Falta el rastro de quién responde por el dato"
    assert sin_firmar == 0 and hechos == 0


def test_consulta_no_puede_cotejar_ni_cerrar():
    rid = reportes_del_dia()[0]
    c, _ = entrar("pr_cons")
    assert c.post(f"/dia/{DIA}/ok/{rid}", follow_redirects=False).status_code == 403
    assert c.post(f"/dia/{DIA}/cerrar", follow_redirects=False).status_code == 403


def test_un_reporte_firmado_no_se_puede_reabrir(dia_limpio):
    rid = reportes_del_dia()[0]
    with db() as cx:
        cx.execute("UPDATE alze.reporte SET estado='validado', cotejado_en=now() "
                   "WHERE reporte_id=%s", (rid,))
    c, _ = entrar("pr_oper")
    c.post(f"/dia/{DIA}/reabrir/{rid}", follow_redirects=False)
    with db() as cx:
        assert cx.execute("SELECT cotejado_en FROM alze.reporte WHERE reporte_id=%s",
                          (rid,)).fetchone()[0] is not None


def test_una_fecha_ilegible_no_truena():
    c, _ = entrar("pr_oper")
    assert c.get("/dia/manana", follow_redirects=False).status_code == 400


# ==================================================== 4 · el reporte formal
def test_el_reporte_del_dia_trae_los_cuatro_bloques_del_papel():
    c, _ = entrar("pr_cons")
    html = c.get(f"/reporte/dia/{DIA}", follow_redirects=False)
    assert html.status_code == 200
    t = html.text
    for bloque in ("Existencia de aves", "Producción", "Alimento", "Envase"):
        assert bloque in t, f"Al reporte le falta el bloque {bloque}"


def test_el_reporte_y_el_tablero_conviven():
    """Responden preguntas distintas: «qué dijo el papel» y «cómo vamos»."""
    c, _ = entrar("pr_cons")
    t = c.get(f"/reporte/dia/{DIA}").text
    assert "qué dijo el papel" in t
    assert f'href="/tablero?fecha={DIA}"' in t, "el tablero es la pestaña «Cómo vamos» del día"


def test_el_reporte_cuadra_con_los_hechos():
    with db() as cx:
        esperado = cx.execute("""SELECT COALESCE(sum(piezas_total),0) FROM alze.v_universo
                                 WHERE fecha=%s""", (DIA,)).fetchone()[0]
    if not esperado:
        pytest.skip("Sin producción ese día")
    c, _ = entrar("pr_cons")
    assert f"{esperado:,}" in c.get(f"/reporte/dia/{DIA}").text


def test_el_reporte_avisa_cuando_es_provisional(dia_limpio):
    c, _ = entrar("pr_cons")
    t = c.get(f"/reporte/dia/{DIA}").text
    assert "Reporte provisional" in t
    assert "todavía no es un dato real" in t


def test_el_reporte_dice_de_donde_salio_cada_cifra():
    c, _ = entrar("pr_cons")
    t = c.get(f"/reporte/dia/{DIA}").text
    assert "De dónde salió" in t
    for rid in reportes_del_dia():
        assert rid in t


# =================================================== 5 · tablas dinámicas
def test_la_tabla_dinamica_abre():
    c, _ = entrar("pr_cons")
    r = c.get("/tablero/pivote", follow_redirects=False)
    assert r.status_code == 200
    assert "universo completo de datos" in r.text


def test_el_tablero_enlaza_a_la_dinamica():
    c, _ = entrar("pr_oper")
    assert "/tablero/pivote" in c.get("/tablero").text


def test_el_cruce_cuadra_con_la_base():
    import main
    with db() as cx:
        esperado = cx.execute("SELECT COALESCE(sum(piezas_total),0) FROM alze.v_universo"
                              ).fetchone()[0]
    if not esperado:
        pytest.skip("Sin datos")
    universo = main._universo(date(2000, 1, 1), date(2100, 1, 1))
    _, _, _, gran = main.pivotar(universo, "unidad_id", "", "piezas_total")
    assert gran == esperado, f"La dinámica dice {gran} y la base {esperado}"


def test_un_renglon_sin_medida_sigue_apareciendo():
    """Que salga vacío dice «no hay dato»; que desaparezca diría «no existe»."""
    import main
    filas = [{"unidad_id": "S03", "piezas_total": 100},
             {"unidad_id": "S04", "piezas_total": None}]
    _, renglones, _, _ = main.pivotar(filas, "unidad_id", "", "piezas_total")
    claves = [r["clave"] for r in renglones]
    assert "S04" in claves, "Se perdió un renglón por no tener medida"
    assert next(r for r in renglones if r["clave"] == "S04")["celdas"][0] is None


def test_una_dimension_inventada_no_llega_a_la_consulta():
    """Nada de lo que escriba el usuario debe poder tocar el SQL."""
    c, _ = entrar("pr_oper")
    r = c.get("/tablero/pivote?fila=; DROP TABLE alze.reporte", follow_redirects=False)
    assert r.status_code == 200
    with db() as cx:
        assert cx.execute("SELECT count(*) FROM alze.reporte").fetchone()[0] > 0


def test_el_excel_trae_la_dinamica_y_el_universo():
    c, _ = entrar("pr_oper")
    r = c.get("/tablero/pivote.xlsx?fila=unidad_id&medida=piezas_total",
              follow_redirects=False)
    assert r.status_code == 200
    assert r.content[:2] == b"PK"
    wb = openpyxl.load_workbook(io.BytesIO(r.content))
    assert wb.sheetnames[:2] == ["Tabla dinámica", "Datos"]
    assert "Cómo se armó" in wb.sheetnames
    datos = wb["Datos"]
    with db() as cx:
        n = cx.execute("SELECT count(*) FROM alze.v_universo").fetchone()[0]
    assert datos.max_row - 1 == n, "El universo no está completo"
    assert datos.auto_filter.ref, "La hoja de datos debe traer filtros puestos"
    encabezados = [c.value for c in datos[1]]
    assert "firmado" in encabezados, "Sin esa columna no se distingue lo real de lo provisional"


def test_el_excel_de_la_dinamica_explica_las_celdas_vacias():
    c, _ = entrar("pr_oper")
    r = c.get("/tablero/pivote.xlsx?fila=unidad_id&medida=piezas_total", follow_redirects=False)
    wb = openpyxl.load_workbook(io.BytesIO(r.content))
    texto = "\n".join(str(c.value) for c in wb["Cómo se armó"]["A"] if c.value)
    assert "NO que valga cero" in texto
    assert "Las dos hojas se necesitan" in texto


def test_la_descarga_de_la_dinamica_queda_en_auditoria():
    with db() as cx:
        antes = cx.execute("SELECT count(*) FROM app.auditoria "
                           "WHERE accion='exportar_pivote'").fetchone()[0]
    c, _ = entrar("pr_oper")
    c.get("/tablero/pivote.xlsx?fila=raza&medida=ex_final", follow_redirects=False)
    with db() as cx:
        despues = cx.execute("SELECT count(*) FROM app.auditoria "
                             "WHERE accion='exportar_pivote'").fetchone()[0]
    assert despues > antes


def test_el_universo_es_una_vista_con_dimensiones_y_medidas():
    with db() as cx:
        cols = {r[0] for r in cx.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema='alze' AND table_name='v_universo'").fetchall()}
    assert {"fecha", "semana_iso", "mes", "unidad_id", "parvada", "raza", "encargado",
            "firmado", "piezas_total", "ex_final", "mortalidad", "alimento_kg"} <= cols


def test_las_fechas_largas_van_en_espanol():
    """Dependía del locale del servidor y salía «07 de August de 2026»."""
    c, _ = entrar("pr_cons")
    t = c.get(f"/reporte/dia/{DIA}").text
    assert "de agosto de 2026" in t
    for mes in ("August", "January", "December"):
        assert mes not in t


def test_los_enteros_no_salen_con_decimal_de_adorno():
    """205146.0 se lee peor que 205,146 y hace dudar del número."""
    import main
    filas = [{"unidad_id": "S03", "piezas_total": 100}, {"unidad_id": "S03", "piezas_total": 46}]
    _, renglones, _, gran = main.pivotar(filas, "unidad_id", "", "piezas_total")
    assert renglones[0]["celdas"][0] == 146 and isinstance(renglones[0]["celdas"][0], int)
    assert gran == 146
    c, _ = entrar("pr_oper")
    html = c.get("/tablero/pivote?fila=unidad_id&medida=piezas_total").text
    assert ".0<" not in html and ".0 " not in html.split("Piezas totales")[-1][:2000]
