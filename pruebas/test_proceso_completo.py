"""
Fase 2 y 3 del menú por proceso (9-nov-2026).

Victor, 9-nov: «lo que ocupo es que esto ya quede… dime si ya quedó sin deudas».
Lo que faltaba de la propuesta del 5-nov: las Dudas trabajan por semana y por
día (con Cotejar y Cerrar el día), el reporte del rango se publica desde su
propia pantalla, el Tablero es una pestaña del día y no una entrada del menú,
las alertas se ven en Semana, y la guía y el manual siguen el proceso.

Cada cifra que la pantalla enseña se compara contra la base, no contra otra
pantalla. Consulta se prueba intentando lo que no puede.
"""
import io
import os
import re
import sys
from datetime import date

import httpx

sys.path.insert(0, "/opt/avicola/app")

from test_bloque_a import BASE, db, entrar, usuarios_de_prueba  # noqa: E402,F401
from test_semana import grupos_del_menu, hoy_local, semana_de  # noqa: E402

DESDE, HASTA = date(2026, 10, 19), date(2026, 10, 25)   # una semana con hojas leídas

PENDIENTE = """(r.estado <> 'validado' OR EXISTS (
    SELECT 1 FROM alze.validacion v WHERE v.reporte_id = r.reporte_id
      AND NOT v.resuelta AND v.nivel IN ('error','warn')))"""


def hojas_en_base(desde, hasta, solo_pendientes=False):
    q = "SELECT count(*) FROM alze.reporte r WHERE r.fecha BETWEEN %s AND %s"
    if solo_pendientes:
        q += " AND " + PENDIENTE
    with db() as cx:
        return cx.execute(q, (desde, hasta)).fetchone()[0]


def ligas_a_hojas(html):
    return set(re.findall(r'href="/validacion/([^"?]+)\?dia=', html))


# ================================================================ Dudas por semana
def test_las_dudas_abren_en_la_semana_en_curso():
    c, _ = entrar("pr_oper")
    t = c.get("/validacion").text
    d1, d2 = semana_de(hoy_local())
    assert "Dudas por resolver" in t
    assert f'value="{d1}"' in t and f'value="{d2}"' in t, "el selector debe traer la semana en curso"
    assert "Semana anterior" in t and "Semana siguiente" in t


def test_las_dudas_del_rango_cuadran_con_la_base():
    c, _ = entrar("pr_oper")
    todas = ligas_a_hojas(c.get(f"/validacion?desde={DESDE}&hasta={HASTA}&todo=1").text)
    assert len(todas) == hojas_en_base(DESDE, HASTA) > 0
    pendientes = ligas_a_hojas(c.get(f"/validacion?desde={DESDE}&hasta={HASTA}").text)
    assert len(pendientes) == hojas_en_base(DESDE, HASTA, solo_pendientes=True)
    assert pendientes <= todas


def test_las_dudas_van_agrupadas_por_dia_y_en_orden():
    c, _ = entrar("pr_oper")
    t = c.get(f"/validacion?desde={DESDE}&hasta={HASTA}&todo=1").text
    fechas = re.findall(r"<h2[^>]*>\s*<span>\S+ (\d{2}/\d{2}/\d{4})</span>", t)
    como_fecha = [date(int(f[6:]), int(f[3:5]), int(f[:2])) for f in fechas]
    assert como_fecha and como_fecha == sorted(como_fecha)
    assert all(DESDE <= f <= HASTA for f in como_fecha)
    assert len(como_fecha) == len(set(como_fecha)), "un día, un grupo"


def test_consulta_ve_las_dudas_pero_no_los_botones():
    c, _ = entrar("pr_cons")
    t = c.get(f"/validacion?desde={DESDE}&hasta={HASTA}").text
    assert "Dudas por resolver" in t
    for boton in ("Cotejar esta hoja", ">Cotejar</a>", "Cerrar el día"):
        assert boton not in t, f"Consulta ve «{boton}»"
    with db() as cx:
        sin_cotejar = cx.execute("""SELECT count(*) FROM alze.reporte WHERE fecha BETWEEN %s AND %s
                                    AND cotejado_en IS NULL""", (DESDE, HASTA)).fetchone()[0]
    c, _ = entrar("pr_oper")
    t = c.get(f"/validacion?desde={DESDE}&hasta={HASTA}").text
    assert ("Cotejar esta hoja" in t) == (sin_cotejar > 0)


def test_lo_pendiente_de_otras_fechas_se_avisa_con_su_liga():
    c, _ = entrar("pr_oper")
    with db() as cx:
        fuera = cx.execute("SELECT count(*) FROM alze.reporte r WHERE r.fecha NOT BETWEEN %s AND %s AND "
                           + PENDIENTE, (DESDE, HASTA)).fetchone()[0]
    t = c.get(f"/validacion?desde={DESDE}&hasta={HASTA}").text
    assert (f"{fuera} hoja(s) de otras fechas" in t) == (fuera > 0)


def test_el_dia_y_el_cotejo_vuelven_a_las_dudas():
    c, _ = entrar("pr_oper")
    t = c.get(f"/dia/{DESDE}").text
    assert f'href="/validacion?semana={DESDE}"' in t
    with db() as cx:
        rid = cx.execute("SELECT reporte_id FROM alze.reporte WHERE fecha=%s ORDER BY 1 LIMIT 1",
                         (DESDE,)).fetchone()[0]
    t = c.get(f"/validacion/{rid}").text
    assert f'href="/validacion?semana={DESDE}">Dudas</a>' in t


# ================================================================ publicar desde el reporte
def test_consulta_no_puede_publicar_el_reporte():
    c, _ = entrar("pr_cons")
    assert "Publicar este reporte" not in c.get(f"/reporte?desde={DESDE}&hasta={HASTA}").text
    r = c.post("/reporte/publicar", data={"desde": str(DESDE), "hasta": str(HASTA)},
               follow_redirects=False)
    assert r.status_code == 403, "Consulta pudo publicar el reporte"


def test_operador_publica_el_reporte_del_rango_y_consulta_lo_descarga():
    from openpyxl import load_workbook
    from test_reportes_publicados import limpiar
    nombre = f"ALZE-produccion-{DESDE}-a-{HASTA}.xlsx"
    c, _ = entrar("pr_oper")
    assert "Publicar este reporte" in c.get(f"/reporte?desde={DESDE}&hasta={HASTA}").text
    r = c.post("/reporte/publicar", data={"desde": str(DESDE), "hasta": str(HASTA)},
               follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("/reportes/publicados?msg=Publicado")
    with db() as cx:
        fila = cx.execute("""SELECT archivo_id, titulo, ruta, huella, descripcion FROM app.reporte_publicado
                             WHERE activo AND nombre=%s ORDER BY archivo_id DESC LIMIT 1""",
                          (nombre,)).fetchone()
    assert fila, "No quedó registrado en app.reporte_publicado"
    aid, titulo, ruta, huella, descripcion = fila
    try:
        assert titulo.startswith("Producción · semana del lunes 19 al domingo 25 de octubre"), titulo
        assert "Publicado desde el reporte" in descripcion
        assert os.path.isfile(ruta) and os.path.basename(ruta) == f"{huella}.xlsx"
        lector, _ = entrar("pr_cons")
        assert titulo in lector.get("/reportes/publicados").text
        d = lector.get(f"/reportes/publicados/{aid}", follow_redirects=False)
        assert d.status_code == 200 and d.content[:2] == b"PK"
        wb = load_workbook(io.BytesIO(d.content), read_only=True, data_only=True)
        assert "Tabla dinámica" in wb.sheetnames, wb.sheetnames
        # la cifra del archivo es la de la base: piezas del rango en alze.v_universo
        with db() as cx:
            piezas = cx.execute("""SELECT COALESCE(sum(piezas_total),0) FROM alze.v_universo
                                   WHERE fecha BETWEEN %s AND %s""", (DESDE, HASTA)).fetchone()[0]
        celdas = [c_.value for fila_ in wb["Tabla dinámica"].iter_rows() for c_ in fila_
                  if isinstance(c_.value, (int, float))]
        assert int(piezas) in [int(v) for v in celdas], f"{piezas} no está en el archivo"
    finally:
        limpiar(huella)


def test_publicar_un_rango_sin_hojas_no_publica_nada():
    c, _ = entrar("pr_oper")
    with db() as cx:
        antes = cx.execute("SELECT count(*) FROM app.reporte_publicado").fetchone()[0]
    r = c.post("/reporte/publicar", data={"desde": "2031-01-06", "hasta": "2031-01-12"},
               follow_redirects=False)
    assert r.status_code == 303
    assert "nada que publicar" in httpx.URL(r.headers["location"]).params["msg"]
    with db() as cx:
        assert cx.execute("SELECT count(*) FROM app.reporte_publicado").fetchone()[0] == antes


# ================================================================ el Tablero es pestaña del día
def test_el_tablero_ya_no_es_entrada_del_menu_pero_sigue_abriendo():
    c, _ = entrar("pr_oper")
    html = c.get("/semana").text
    assert 'href="/tablero"' not in html and "Tablero del día" not in html
    r = c.get(f"/tablero?fecha={DESDE}", follow_redirects=False)
    assert r.status_code == 200 and "Cómo vamos" in r.text
    assert f'href="/reporte/dia/{DESDE}"' in r.text
    assert 'href="/reporte" class="cab on"' in r.text, "el día cuelga de Reporte"
    with db() as cx:
        activa = cx.execute("SELECT activa FROM app.menu_entrada WHERE clave='tablero'").fetchone()
    assert activa is not None and activa[0] is False


def test_el_reporte_del_dia_trae_las_pestanas_del_dia():
    c, _ = entrar("pr_cons")
    t = c.get(f"/reporte/dia/{DESDE}").text
    for liga in (f'href="/tablero?fecha={DESDE}"', f'href="/dia/{DESDE}"', 'href="/tablero/pivote"'):
        assert liga in t, liga
    assert 'href="/reporte" class="cab on"' in t


def test_el_menu_sigue_con_siete_grupos_y_la_semana_primero():
    c, _ = entrar("pr_root")
    grupos = [g.strip() for g in grupos_del_menu(c.get("/semana").text)]
    assert len(grupos) == 7 and grupos[0].startswith("Semana"), grupos


# ================================================================ alertas y guía
def test_las_alertas_se_ven_en_la_semana_para_quien_puede_verlas():
    c, _ = entrar("pr_root")
    t = c.get("/semana").text
    assert "<b>Alertas:</b>" in t and 'href="/alertas"' in t
    with db() as cx:
        n, tot = cx.execute("SELECT count(*) FILTER (WHERE activa), count(*) FROM app.alerta").fetchone()
    assert f"{n} de {tot} encendidas" in t


def test_la_guia_empieza_por_la_semana_y_sigue_el_proceso():
    c, _ = entrar("pr_cons")
    g = c.get("/guia").text
    titulos = re.findall(r'<h3 style="margin-top:0">([^<]+?) <span class="ayuda"><code>', g)
    assert titulos and titulos[0] == "Semana", titulos[:3]
    for a, b in (("Fotos que llegaron", "Lectura de las hojas"), ("Lectura de las hojas", "Dudas por resolver"),
                 ("Dudas por resolver", "Reporte de la semana")):
        assert titulos.index(a) < titulos.index(b), (a, b)
    assert "El menú sigue el proceso" in c.get("/manual").text


def test_ninguna_pantalla_dice_dia_a_dia_ni_cola_de_validacion():
    c, _ = entrar("pr_oper")
    for ruta in ("/semana", "/validacion", f"/dia/{DESDE}", f"/reporte/dia/{DESDE}",
                 f"/tablero?fecha={DESDE}", "/tablero/pivote", "/guia", "/manual"):
        t = c.get(ruta).text
        assert "Día a día" not in t and "Cola de validación" not in t, ruta
