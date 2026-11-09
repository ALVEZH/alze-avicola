"""
F9 — el menú sigue el proceso y la semana manda (5-nov-2026).

Victor: «son muchos menús y como que muy revuelto… el proceso es: llega
imagen → interpreto → le pongo dudas al usuario para que valide → genero
reporte, con filtro de días, por default rango semanal de lunes a domingo».

Lo que se prueba: que el inicio sea la semana en curso de lunes a domingo;
que el menú tenga pocos grupos y que ninguna pantalla vieja se pierda; que el
reporte del rango cuadre contra la base; que Consulta no gane ningún botón; y
que si la tabla del menú se vacía, la aplicación siga en pie y lo diga.
"""
import html as _html
import re
import sys
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import httpx

sys.path.insert(0, "/opt/avicola/app")

from test_bloque_a import BASE, db, entrar, usuarios_de_prueba  # noqa: E402,F401


def hoy_local():
    with db() as cx:
        zona = cx.execute("SELECT COALESCE(valor,valor_default) FROM app.configuracion "
                          "WHERE clave='sistema.zona_horaria'").fetchone()
    return datetime.now(ZoneInfo(zona[0] if zona and zona[0] else "America/Mexico_City")).date()


def semana_de(d):
    with db() as cx:
        ini = cx.execute("SELECT COALESCE(valor,valor_default) FROM app.configuracion "
                         "WHERE clave='reporte.semana_inicia'").fetchone()
    inicio = 6 if ini and (ini[0] or "").lower() == "domingo" else 0
    primero = d - timedelta(days=(d.weekday() - inicio) % 7)
    return primero, primero + timedelta(days=6)


def grupos_del_menu(html):
    """Las entradas de primer nivel: los grupos (con despliegue) y los enlaces sueltos."""
    nav = re.search(r'<nav aria-label="Menú principal">(.*?)</nav>', html, re.S).group(1)
    # sólo las cabezas (class="cab…"); las entradas desplegadas no llevan esa clase
    return re.findall(r'<a href="[^"]+" class="cab[^"]*"[^>]*>([^<]+?)\s*(?:<span|</a>)', nav)


# ================================================================ inicio
def test_la_raiz_lleva_a_la_semana_sea_quien_sea():
    for perfil in ("pr_root", "pr_oper", "pr_cons"):
        c, _ = entrar(perfil)
        r = c.get("/", follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"] == "/semana", f"{perfil}: {r.headers}"


def test_sin_sesion_no_hay_semana():
    r = httpx.get(f"{BASE}/semana", follow_redirects=False, timeout=20)
    assert r.status_code == 303 and "/entrar" in r.headers["location"]


def test_la_semana_por_omision_es_la_que_corre_de_lunes_a_domingo():
    d1, d2 = semana_de(hoy_local())
    assert d1.weekday() == 0 and d2.weekday() == 6, "La semana por omisión no va de lunes a domingo"
    c, _ = entrar("pr_cons")
    t = c.get("/semana").text
    assert f"lunes {d1.day}" in t and f"domingo {d2.day}" in t, "El título no dice la semana en curso"
    assert len(re.findall(r"<tr class=\"(?:hoy|futuro|)\">", t)) == 7, "Deben salir los 7 días, haya datos o no"
    assert f"/semana?semana={d1 - timedelta(days=7)}" in t, "Falta el enlace a la semana anterior"
    assert f"/semana?semana={d1 + timedelta(days=7)}" in t, "Falta el enlace a la semana siguiente"
    assert ">hoy<" in t, "El día de hoy debe venir marcado"


def test_se_puede_ir_a_cualquier_semana_por_un_dia_cualquiera():
    c, _ = entrar("pr_cons")
    t = c.get("/semana?semana=2026-10-21").text
    assert "lunes 19" in t and "domingo 25" in t and "octubre" in t
    assert "/semana?semana=2026-10-12" in t and "/semana?semana=2026-10-26" in t
    assert 'href="/semana"' in t, "Desde otra semana debe poderse volver a la actual"


def test_una_fecha_mal_escrita_cae_en_la_semana_actual():
    c, _ = entrar("pr_cons")
    d1, _ = semana_de(hoy_local())
    assert f"lunes {d1.day}" in c.get("/semana?semana=no-es-fecha").text


def test_los_cuatro_pasos_llevan_a_su_pantalla():
    c, _ = entrar("pr_oper")
    t = c.get("/semana?semana=2026-10-21").text
    for destino in ('href="/imagenes"', 'href="/interpretacion"', 'href="/validacion"',
                    'href="/reporte?desde=2026-10-19&hasta=2026-10-25"'):
        assert destino in t, f"El paso {destino} no está en el inicio"
    assert 'href="/dia/2026-10-21"' in t and 'href="/reporte/dia/2026-10-21"' in t


def test_la_semana_cuadra_con_los_dias():
    """Los totales de la semana son la suma de v_dia, no otra cuenta."""
    with db() as cx:
        esperado = cx.execute("""SELECT COALESCE(sum(reportes),0), COALESCE(sum(celdas_en_duda),0)
                                 FROM alze.v_dia WHERE fecha BETWEEN '2026-10-19' AND '2026-10-25'""").fetchone()
    c, _ = entrar("pr_cons")
    t = c.get("/semana?semana=2026-10-21").text
    hojas = re.search(r'2 · Se leyeron</div><div class="tit">Hojas</div>\s*<div class="n">(\d+)</div>', t)
    dudas = re.search(r'3 · Por resolver</div><div class="tit">Dudas</div>\s*<div class="n">(\d+)</div>', t)
    assert hojas and int(hojas.group(1)) == esperado[0]
    assert dudas and int(dudas.group(1)) == esperado[1]


def test_consulta_no_ve_el_boton_de_leer_y_operador_si():
    """El botón que gasta el plan es de quien puede ejecutar, no de quien sólo mira."""
    c, _ = entrar("pr_cons")
    assert "Leer las pendientes ahora" not in c.get("/semana").text
    with db() as cx:
        pendientes = cx.execute("SELECT count(*) FROM alze.imagen WHERE estado='recibida'").fetchone()[0]
        activa = cx.execute("SELECT activa FROM app.tarea WHERE tarea_id='interpretar_imagenes'").fetchone()[0]
    if pendientes and not activa:
        c, _ = entrar("pr_oper")
        d1, _ = semana_de(hoy_local())
        with db() as cx:
            en_semana = cx.execute("""SELECT count(*) FROM alze.imagen WHERE estado='recibida'
                                      AND COALESCE(fecha_detectada, recibida_en::date) BETWEEN %s AND %s""",
                                   (d1, d1 + timedelta(days=6))).fetchone()[0]
        if en_semana:
            assert "Leer las pendientes ahora" in c.get("/semana").text


# ================================================================== menú
def test_el_menu_tiene_pocos_grupos_y_todos_del_proceso():
    for perfil in ("pr_root", "pr_oper", "pr_cons"):
        c, _ = entrar(perfil)
        grupos = [g.strip() for g in grupos_del_menu(c.get("/semana").text)]
        assert 1 <= len(grupos) <= 7, f"{perfil}: {len(grupos)} entradas de primer nivel: {grupos}"
        assert grupos[0] == "Semana", f"{perfil}: lo primero del menú debe ser la semana: {grupos}"
        for g in ("Fotos", "Lectura", "Dudas", "Reporte"):
            assert g in grupos, f"{perfil}: falta el paso «{g}» en el menú: {grupos}"


def test_ninguna_pantalla_vieja_se_pierde():
    """Las rutas de siempre siguen en la navegación (dentro de su grupo), según el perfil."""
    c, _ = entrar("pr_oper")
    html = c.get("/panel").text
    for ruta in ("/imagenes", "/calidad", "/interpretacion", "/reportes", "/tareas", "/validacion",
                 "/reporte", "/tablero/pivote", "/exportar", "/reportes/publicados",
                 "/catalogos", "/configuracion", "/usuarios", "/personas", "/roles", "/alertas",
                 "/auditoria", "/guia", "/manual", "/wiki", "/panel"):
        assert f'href="{ruta}"' in html, f"{ruta} ya no está en la navegación"
    assert 'href="/laboratorio"' not in html, "Operador no debe ver el laboratorio"
    c, _ = entrar("pr_root")
    assert 'href="/laboratorio"' in c.get("/panel").text


def test_el_grupo_activo_se_marca_y_sus_pestanas_salen():
    c, _ = entrar("pr_cons")
    t = c.get("/tablero/pivote").text
    assert 'class="cab on"' in t, "El grupo Reporte debe quedar marcado al estar en la tabla dinámica"
    assert '<div class="pestanas">' in t and 'href="/reporte"' in t
    t = c.get("/dia/2026-10-21").text
    assert 'href="/semana" class="cab on"' in t, "Un día cuelga de Semana"


def test_la_ruta_vieja_de_dias_redirige_a_la_semana():
    c, _ = entrar("pr_cons")
    r = c.get("/dia", follow_redirects=False)
    assert r.status_code == 301 and r.headers["location"] == "/semana"
    assert c.get("/dia/2026-10-21", follow_redirects=False).status_code == 200


def test_las_pantallas_nuevas_abren_para_los_tres_perfiles():
    for perfil in ("pr_root", "pr_oper", "pr_cons"):
        c, _ = entrar(perfil)
        for ruta in ("/semana", "/reporte", "/reporte?desde=2026-10-05&hasta=2026-11-01",
                     "/reporte?semana=2026-10-21", "/catalogos/menu"):
            r = c.get(ruta, follow_redirects=False)
            assert r.status_code in (200, 403), f"{perfil} {ruta} -> {r.status_code}"


def test_el_menu_se_edita_desde_catalogos_y_no_desde_el_codigo():
    c, _ = entrar("pr_root")
    t = c.get("/catalogos/menu").text
    assert "Menú de la aplicación" in t and "Dudas por resolver" in t
    with db() as cx:
        n = cx.execute("SELECT count(*) FROM app.menu_entrada WHERE activa").fetchone()[0]
    assert n >= 20


def test_si_la_tabla_del_menu_se_vacia_la_aplicacion_sigue_en_pie_y_lo_dice():
    # Se restaura EXACTAMENTE lo que había, no «todo activo»: el 9-nov esta prueba
    # volvió a encender «Tablero del día», que sql_f10 había apagado (la lección H50).
    with db() as cx:
        activas = [r[0] for r in cx.execute(
            "SELECT clave FROM app.menu_entrada WHERE activa").fetchall()]
        cx.execute("UPDATE app.menu_entrada SET activa=FALSE")
    try:
        c, _ = entrar("pr_root")
        r = c.get("/semana", follow_redirects=False)
        assert r.status_code == 200
        assert "Menú de respaldo" in r.text and 'href="/catalogos"' in r.text
    finally:
        with db() as cx:
            cx.execute("UPDATE app.menu_entrada SET activa = (clave = ANY(%s))", (activas,))
    c, _ = entrar("pr_root")
    assert "Menú de respaldo" not in c.get("/semana").text


# =============================================================== reporte
def test_el_reporte_por_omision_es_la_semana_en_curso():
    d1, d2 = semana_de(hoy_local())
    c, _ = entrar("pr_cons")
    t = c.get("/reporte").text
    assert f"lunes {d1.day}" in t and f"domingo {d2.day}" in t
    assert f'value="{d1}"' in t and f'value="{d2}"' in t, "El formulario de rango debe traer la semana"


def test_el_reporte_del_rango_cuadra_con_la_base():
    desde, hasta = "2026-10-19", "2026-10-25"
    with db() as cx:
        gran = cx.execute("SELECT COALESCE(sum(piezas_total),0) FROM alze.v_universo "
                          "WHERE fecha BETWEEN %s AND %s", (desde, hasta)).fetchone()[0]
        s09 = cx.execute("SELECT COALESCE(sum(piezas_total),0) FROM alze.v_universo "
                         "WHERE fecha BETWEEN %s AND %s AND unidad_id='S09'", (desde, hasta)).fetchone()[0]
        hojas = cx.execute("SELECT count(*) FROM alze.reporte WHERE fecha BETWEEN %s AND %s",
                           (desde, hasta)).fetchone()[0]
    c, _ = entrar("pr_cons")
    t = _html.unescape(c.get(f"/reporte?desde={desde}&hasta={hasta}").text)
    assert f"{gran:,}" in t, "El gran total no es la suma del universo"
    assert f"{s09:,}" in t, "El total de S09 no cuadra"
    assert f"{hojas} hoja(s) leídas en el rango" in t
    assert t.count("<th class=\"n\">") >= 8, "Debe haber una columna por día más el total"
    assert f"columna=fecha&medida=piezas_total&desde={desde}&hasta={hasta}" in t, "El Excel debe pedir el mismo rango"


def test_un_rango_largo_se_ve_por_semanas():
    c, _ = entrar("pr_cons")
    t = c.get("/reporte?desde=2026-10-05&hasta=2026-11-01").text
    assert "sem. 42" in t and "sem. 44" in t
    assert "columna=semana_iso" in t


def test_el_reporte_respeta_el_ambito_del_usuario():
    """Un usuario limitado a una unidad no ve las demás, aunque escriba el rango a mano."""
    with db() as cx:
        cx.execute("UPDATE app.usuario SET unidad_id='S09' WHERE usuario='pr_cons'")
    try:
        c, _ = entrar("pr_cons")
        t = c.get("/reporte?desde=2026-10-19&hasta=2026-10-25").text
        assert "S09" in t and ">S02<" not in t and "Seccion 2</b>" not in t
    finally:
        with db() as cx:
            cx.execute("UPDATE app.usuario SET unidad_id=NULL WHERE usuario='pr_cons'")


def test_un_rango_sin_hojas_lo_dice_en_vez_de_una_tabla_vacia():
    c, _ = entrar("pr_cons")
    t = c.get("/reporte?desde=2025-01-05&hasta=2025-01-11").text
    assert "No hay ninguna hoja leída en este rango" in t


def test_consulta_no_ve_acciones_que_no_puede_hacer():
    c, _ = entrar("pr_cons")
    t = c.get("/reporte?desde=2026-10-19&hasta=2026-10-25").text
    assert "Publicar" not in t
