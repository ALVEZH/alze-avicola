"""
F15 — el tablero dice lo que importa, las alertas llevan la información, y lo corregido
se ve (27/28-nov-2026).

Victor: «mejorar el dashboard, programar alertas con la información por el bot de ALZE,
esto parametrizable, configurable y dinámico en la aplicación».

Lo que se prueba: que Calidad muestre lo corregido con el mismo conteo que la base; que
Semana traiga la cobertura sección × día y cuadre con alze.reporte; que el Reporte traiga
la referencia de postura y los días sin hoja; que las alertas nuevas existan apagadas; que
la hora y los días se respeten; que la plantilla con marcadores redacte; que cada regla
cuadre con la base o no truene; que en simulación nada llame a Evolution; y que la vista
previa salga en pantalla sin guardar nada. Ninguna prueba manda un mensaje real.
"""
import os
import re
import sys
from datetime import date, datetime, timedelta

import pytest

sys.path.insert(0, "/opt/avicola/app")
os.environ.setdefault("AVICOLA_DB_DSN", next(
    l.split("=", 1)[1].strip() for l in open("/opt/avicola/.env", encoding="utf-8")
    if l.startswith("AVICOLA_DB_DSN=")))

import alertas  # noqa: E402
from test_bloque_a import db, entrar, usuarios_de_prueba  # noqa: E402,F401

NUEVAS = {"resumen_diario", "seccion_sin_hoja", "postura_baja", "caida_produccion",
          "gasto_lectura", "hojas_sin_cotejar"}


def _alerta(alerta_id, **cambios):
    with alertas._cx() as cx:
        a = dict(cx.execute("SELECT * FROM app.alerta WHERE alerta_id=%s", (alerta_id,)).fetchone())
    a.update(cambios)
    return a


# ================================================================ lo corregido
def test_calidad_muestra_lo_corregido_con_el_conteo_de_la_base():
    c, _ = entrar("pr_oper")
    r = c.get("/calidad")
    assert r.status_code == 200
    assert "Lo que se ha corregido" in r.text
    with db() as cx:
        n = cx.execute("""SELECT count(*) FROM alze.correccion
                          WHERE tabla='alze.raw_produccion'
                            AND corregido_en >= now() - interval '90 days'""").fetchone()[0]
    assert f"<b>{n:,}</b>" in r.text, "El total de celdas corregidas no es el de la base"


# ==================================================================== tablero
def test_semana_trae_la_cobertura_por_seccion_y_cuadra():
    c, _ = entrar("pr_cons")
    r = c.get("/semana?semana=2026-11-17")
    assert r.status_code == 200
    assert "Qué sección mandó hoja" in r.text
    m = re.search(r"Hay hoja de <b>(\d+) de (\d+)</b>", r.text)
    assert m, "No aparece el total de cobertura"
    with db() as cx:
        con = cx.execute("""SELECT count(DISTINCT (r.unidad_id, r.fecha)) FROM alze.reporte r
                            JOIN alze.dim_unidad d ON d.unidad_id = r.unidad_id
                            WHERE d.activa AND d.tipo='produccion' AND r.estado <> 'rechazado'
                              AND r.fecha BETWEEN '2026-11-16' AND '2026-11-22'""").fetchone()[0]
        secciones = cx.execute("SELECT count(*) FROM alze.dim_unidad WHERE activa AND tipo='produccion'"
                               ).fetchone()[0]
    assert int(m.group(1)) == con
    assert int(m.group(2)) == secciones * 7
    assert "Lectura por la API esta semana" in r.text


def test_reporte_trae_referencia_de_postura_y_dias_sin_hoja():
    c, _ = entrar("pr_cons")
    r = c.get("/reporte?semana=2026-11-17")
    assert r.status_code == 200
    assert "<th class=\"n\">Referencia</th>" in r.text
    assert "<th class=\"n\">Sin hoja</th>" in r.text
    assert "sem. antes" in r.text or "estándar" in r.text
    assert "Configuración → Tablero" in r.text


def test_el_parametro_de_semanas_de_referencia_existe():
    with db() as cx:
        v = cx.execute("SELECT COALESCE(valor,valor_default) FROM app.configuracion "
                       "WHERE clave='tablero.semanas_referencia'").fetchone()
    assert v and int(v[0]) >= 0


# ==================================================================== alertas
def test_las_alertas_nuevas_existen_apagadas_y_con_hora():
    with db() as cx:
        filas = cx.execute("SELECT alerta_id, activa, tipo, plantilla FROM app.alerta").fetchall()
    por_id = {f[0]: f for f in filas}
    assert NUEVAS <= set(por_id)
    for a in NUEVAS:
        assert por_id[a][1] is False, f"{a} nació encendida"
        assert por_id[a][2] in ("aviso", "resumen")
        assert por_id[a][3], f"{a} sin plantilla"


def test_toca_respeta_la_hora_y_los_dias():
    lunes_7 = datetime(2026, 11, 23, 7, 0)      # lunes
    lunes_8 = datetime(2026, 11, 23, 8, 15)
    domingo = datetime(2026, 11, 22, 9, 0)
    a = {"hora": "07:30", "dias": "L,M,X,J,V"}
    assert alertas.toca(a, lunes_7) is False, "Disparó antes de su hora"
    assert alertas.toca(a, lunes_8) is True
    assert alertas.toca(a, domingo) is False, "Disparó un día que no es suyo"
    assert alertas.toca({"hora": None, "dias": None}, domingo) is True
    assert alertas.toca({"alerta_id": "x", "umbral": None, "destino": None}, lunes_7) is True


def test_la_plantilla_redacta_con_marcadores_y_sin_tronar():
    caso = {"mensaje": "de fábrica", "datos": {"fecha": "23/11/2026", "n": 3}}
    a = {"plantilla": "Hoy {fecha}: {n} cosas y {otro}"}
    assert alertas.redactar(a, caso, "— firma") == "Hoy 23/11/2026: 3 cosas y {otro}\n\n— firma"
    assert alertas.redactar({"plantilla": None}, caso, "") == "de fábrica"
    assert alertas.redactar({"plantilla": "mal {"}, caso, "") == "de fábrica"


def test_los_destinatarios_pueden_ser_varios():
    assert alertas.destinos_de({"destinos": "a, b ,c"}, "g") == ["a", "b", "c"]
    assert alertas.destinos_de({"destinos": None, "destino": None}, "g") == ["g"]
    assert alertas.destinos_de({"destinos": None, "destino": None}, None) == []


def test_el_resumen_diario_cuadra_con_la_base():
    hoy = date(2026, 11, 24)
    with alertas._cx() as cx:
        casos = alertas._resumen_diario(cx, _alerta("resumen_diario"), hoy)
        esperado = cx.execute("""SELECT unidad_id, sum(piezas_total) p FROM alze.v_universo
                                 WHERE fecha = %s GROUP BY 1 ORDER BY 1""", (hoy - timedelta(days=1),)).fetchall()
    assert len(casos) == 1
    m = casos[0]["mensaje"]
    assert "23/11/2026" in m
    for f in esperado:
        if f["p"] is not None:
            assert f"*{f['unidad_id']}*" in m and f"{int(f['p']):,} piezas" in m
    assert "Sin hoja" in m or "Todas las secciones" in m


def test_seccion_sin_hoja_dice_quien_falta():
    hoy = date(2026, 11, 23)
    with alertas._cx() as cx:
        casos = alertas._seccion_sin_hoja(cx, _alerta("seccion_sin_hoja", hora="11:00"), hoy)
        con = {r["unidad_id"] for r in cx.execute(
            "SELECT DISTINCT unidad_id FROM alze.reporte WHERE fecha=%s AND estado<>'rechazado'", (hoy,))}
        todas = {r["unidad_id"] for r in cx.execute(
            "SELECT unidad_id FROM alze.dim_unidad WHERE activa AND tipo='produccion'")}
    faltan = sorted(todas - con)
    if faltan:
        assert casos and all(f in casos[0]["mensaje"] for f in faltan)
        assert "11:00" in casos[0]["mensaje"]
    else:
        assert casos == []


def test_postura_baja_y_caida_no_truenan_y_respetan_el_umbral():
    hoy = date(2026, 11, 24)
    with alertas._cx() as cx:
        assert alertas._postura_baja(cx, _alerta("postura_baja", umbral="1000"), hoy) == []
        assert alertas._caida_produccion(cx, _alerta("caida_produccion", umbral="1000"), hoy) == []
        bajas = alertas._postura_baja(cx, _alerta("postura_baja", umbral="0"), hoy)
        caidas = alertas._caida_produccion(cx, _alerta("caida_produccion", umbral="0"), hoy)
    for casos in (bajas, caidas):
        assert isinstance(casos, list)
        if casos:
            assert casos[0]["datos"]["n"] >= 1 and "23/11/2026" in casos[0]["mensaje"]


def test_gasto_lectura_dispara_arriba_del_tope_y_calla_abajo():
    with alertas._cx() as cx:
        zona = alertas.config(cx, "sistema.zona_horaria", "America/Mexico_City")
        dia = cx.execute("""SELECT (corrida_en AT TIME ZONE %s)::date f, sum(costo_usd) usd
                            FROM alze.interpretacion WHERE costo_usd > 0
                            GROUP BY 1 ORDER BY 2 DESC LIMIT 1""", (zona,)).fetchone()
        if not dia:
            pytest.skip("Todavía no hay ninguna lectura con costo")
        alto = alertas._gasto_lectura(cx, _alerta("gasto_lectura", umbral="1000000"), dia["f"])
        bajo = alertas._gasto_lectura(cx, _alerta("gasto_lectura", umbral="0.0001"), dia["f"])
    assert alto == []
    assert len(bajo) == 1 and f"{float(dia['usd']):.2f}" in bajo[0]["mensaje"]


def test_hojas_sin_cotejar_cuenta_las_de_la_base():
    hoy = date.today()
    with alertas._cx() as cx:
        n = cx.execute("""SELECT count(*) FROM alze.reporte WHERE cotejado_en IS NULL
                          AND estado NOT IN ('validado','rechazado') AND fecha < %s - 1""", (hoy,)).fetchone()["count"]
        casos = alertas._hojas_sin_cotejar(cx, _alerta("hojas_sin_cotejar", umbral="1"), hoy)
        nada = alertas._hojas_sin_cotejar(cx, _alerta("hojas_sin_cotejar", umbral="100000"), hoy)
    assert nada == []
    if n:
        assert casos and casos[0]["datos"]["n"] == n and f"*{n} hoja(s)" in casos[0]["mensaje"]
    else:
        assert casos == []


@pytest.fixture
def resumen_encendido():
    """Enciende el resumen sin hora ni días, y lo deja como estaba."""
    with db() as cx:
        previo = cx.execute("SELECT activa, hora, dias FROM app.alerta WHERE alerta_id='resumen_diario'"
                            ).fetchone()
        cx.execute("DELETE FROM app.alerta_enviada WHERE alerta_id='resumen_diario'")
        cx.execute("UPDATE app.alerta SET activa=TRUE, hora=NULL, dias='L,M,X,J,V,S,D' "
                   "WHERE alerta_id='resumen_diario'")
    yield
    with db() as cx:
        cx.execute("DELETE FROM app.alerta_enviada WHERE alerta_id='resumen_diario'")
        cx.execute("UPDATE app.alerta SET activa=%s, hora=%s, dias=%s WHERE alerta_id='resumen_diario'",
                   previo)


def test_en_simulacion_el_resumen_se_redacta_y_nadie_llama_a_evolution(resumen_encendido, monkeypatch):
    def no_debe_llamarse(*a, **k):
        raise AssertionError("En simulación se intentó mandar por Evolution")
    monkeypatch.setattr(alertas, "mandar", no_debe_llamarse)
    with db() as cx:
        reales_antes = cx.execute("SELECT count(*) FROM app.alerta_enviada WHERE NOT simulada").fetchone()[0]
        cx.execute("UPDATE app.configuracion SET valor='true' WHERE clave='alertas.solo_simular'")
    r = alertas.revisar(hoy=date(2026, 11, 24))
    assert r["simuladas"] >= 1
    with db() as cx:
        fila = cx.execute("""SELECT simulada, mensaje FROM app.alerta_enviada
                             WHERE alerta_id='resumen_diario' ORDER BY momento DESC LIMIT 1""").fetchone()
        reales = cx.execute("SELECT count(*) FROM app.alerta_enviada WHERE NOT simulada").fetchone()[0]
    assert fila and fila[0] is True and "23/11/2026" in fila[1]
    assert reales == reales_antes


def test_una_alerta_fuera_de_su_hora_no_se_evalua(resumen_encendido):
    with db() as cx:
        cx.execute("UPDATE app.alerta SET hora='23:59', dias='L,M,X,J,V,S,D' WHERE alerta_id='resumen_diario'")
    r = alertas.revisar(hoy=date(2026, 11, 24))
    assert r["fuera_de_horario"] >= 1
    with db() as cx:
        n = cx.execute("SELECT count(*) FROM app.alerta_enviada WHERE alerta_id='resumen_diario'").fetchone()[0]
    assert n == 0


# ==================================================================== pantalla
def test_la_vista_previa_sale_en_pantalla_sin_guardar_nada():
    c, _ = entrar("pr_oper")
    with db() as cx:
        antes = cx.execute("SELECT count(*) FROM app.alerta_enviada").fetchone()[0]
    r = c.post("/alertas/resumen_diario/redactar", data={"fecha": "2026-11-24"})
    assert r.status_code == 303 and "vista=resumen_diario" in r.headers["location"]
    r = c.get(r.headers["location"])
    assert r.status_code == 200
    assert "Así saldría" in r.text and "23/11/2026" in r.text
    with db() as cx:
        despues = cx.execute("SELECT count(*) FROM app.alerta_enviada").fetchone()[0]
    assert despues == antes


def test_consulta_ve_las_alertas_pero_no_redacta_ni_guarda():
    c, _ = entrar("pr_cons")
    assert c.get("/alertas").status_code == 200
    assert c.post("/alertas/resumen_diario/redactar", data={"fecha": "2026-11-24"}).status_code == 403
    assert c.post("/alertas/resumen_diario", data={"activa": "true"}).status_code == 403


def test_guardar_una_alerta_con_hora_dias_y_destinatarios():
    c, _ = entrar("pr_oper")
    with db() as cx:
        previo = cx.execute("SELECT activa, umbral, hora, dias, destinos, plantilla FROM app.alerta "
                            "WHERE alerta_id='hojas_sin_cotejar'").fetchone()
    try:
        r = c.post("/alertas/hojas_sin_cotejar",
                   data={"activa": "false", "umbral": "4", "hora": "9:15", "dias": ["L", "X"],
                         "destinos": "5212220000001, 5212220000002", "plantilla": "Hay {n} hojas"})
        assert r.status_code == 303
        with db() as cx:
            fila = cx.execute("SELECT activa, umbral, hora, dias, destinos, plantilla FROM app.alerta "
                              "WHERE alerta_id='hojas_sin_cotejar'").fetchone()
        assert fila == (False, "4", "09:15", "L,X", "5212220000001, 5212220000002", "Hay {n} hojas")
        r = c.post("/alertas/hojas_sin_cotejar", data={"activa": "false", "hora": "25:00"})
        from urllib.parse import unquote
        assert r.status_code == 303 and "no es válida" in unquote(r.headers["location"])
    finally:
        with db() as cx:
            cx.execute("UPDATE app.alerta SET activa=%s, umbral=%s, hora=%s, dias=%s, destinos=%s, "
                       "plantilla=%s WHERE alerta_id='hojas_sin_cotejar'", previo)
