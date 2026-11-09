"""
Pruebas de C1 — tablero.

Un tablero equivocado es peor que no tener tablero: hace que se tomen
decisiones malas con confianza. Lo que se prueba aquí es sobre todo lo que
el tablero NO debe hacer — inventar un estándar que no existe, dar por bueno
un dato sin firma, o mostrar un número que no se pueda rastrear al papel.
"""
import os
import sys
from datetime import date

import pytest

sys.path.insert(0, "/opt/avicola/app")
# main.py espera el DSN en el ambiente porque el servicio se lo pasa.
os.environ.setdefault("AVICOLA_DB_DSN", next(
    l.split("=", 1)[1].strip() for l in open("/opt/avicola/.env", encoding="utf-8")
    if l.startswith("AVICOLA_DB_DSN=")))

from test_bloque_a import BASE, db, entrar, usuarios_de_prueba  # noqa: E402,F401

DIA = date(2026, 8, 5)


def html_tablero(perfil="pr_oper", fecha=DIA):
    c, _ = entrar(perfil)
    r = c.get(f"/tablero?fecha={fecha}", follow_redirects=False)
    assert r.status_code == 200, r.status_code
    return r.text


# ================================================================ acceso
def test_el_tablero_abre_para_los_tres_perfiles():
    for perfil in ("pr_root", "pr_oper", "pr_cons"):
        c, _ = entrar(perfil)
        assert c.get("/tablero", follow_redirects=False).status_code == 200


def test_sin_sesion_no_hay_tablero():
    import httpx
    r = httpx.get(f"{BASE}/tablero", follow_redirects=False, timeout=20)
    assert r.status_code == 303


def test_el_tablero_sigue_abriendo_como_pestana_del_dia():
    """Desde F10 (9-nov-2026) el tablero no es entrada del menú: se llega desde el día."""
    c, _ = entrar("pr_cons")
    assert 'href="/tablero"' not in c.get("/panel").text
    assert c.get("/tablero", follow_redirects=False).status_code == 200


# ============================================== lo que NO debe hacer
def test_sin_curvas_de_estandar_no_se_inventa_ninguna():
    """
    Es el error más caro posible en esta pantalla: comparar contra una curva
    que nadie cargó y dar por malo un lote que va bien.
    """
    with db() as cx:
        hay = cx.execute("SELECT count(*) FROM alze.estandar").fetchone()[0]
    html = html_tablero()
    if hay == 0:
        assert "No hay curvas de estándar cargadas" in html
        assert "No se inventa una curva" in html
        assert "sin referencia" in html


def test_la_conversion_no_se_muestra_sin_peso_de_huevo():
    """Sin la curva no hay peso del huevo, y sin peso cualquier conversión es inventada."""
    with db() as cx:
        hay = cx.execute("SELECT count(*) FROM alze.estandar WHERE peso_huevo_g IS NOT NULL"
                         ).fetchone()[0]
    if hay:
        pytest.skip("Ya hay pesos de huevo cargados")
    html = html_tablero()
    assert "sería inventado" in html


def test_los_datos_sin_firma_salen_marcados_como_provisionales():
    html = html_tablero()
    with db() as cx:
        sin_firmar = cx.execute("""SELECT count(*) FROM alze.fact_existencia
                                   WHERE fecha=%s AND vigente AND estado <> 'validado'""",
                                (DIA,)).fetchone()[0]
    if sin_firmar:
        assert "provisional" in html.lower()
        assert "no para tomar una decisión" in html or "provisionales" in html


def test_capturar_y_validar_son_dos_numeros_distintos():
    html = html_tablero()
    assert "Capturar no es validar" in html
    assert "Reportaron" in html and "Firmadas" in html


def test_la_banda_del_semaforo_se_declara_como_convencion():
    """La banda amarilla es una decisión de ALZE, no una regla de la genética."""
    html = html_tablero()
    assert "convención de ALZE" in html
    assert "binario" in html


# ================================================== lo que SÍ debe hacer
def test_cada_unidad_lleva_su_reporte_y_su_foto():
    """Trazable hasta el papel: si no, es un número sin respaldo."""
    with db() as cx:
        rep = cx.execute("SELECT reporte_id FROM alze.reporte WHERE fecha=%s LIMIT 1",
                         (DIA,)).fetchone()
    if not rep:
        pytest.skip("No hay reportes en la fecha de prueba")
    html = html_tablero()
    assert f'href="/validacion/{rep[0]}"' in html


def test_las_piezas_del_tablero_cuadran_con_los_hechos():
    """El tablero no puede decir una cifra distinta a la que está en la base."""
    with db() as cx:
        esperado = cx.execute("""
            SELECT COALESCE(sum(f.piezas_total),0)
            FROM alze.fact_produccion f
            JOIN alze.fact_existencia e
              ON e.fecha=f.fecha AND e.parvada_id=f.parvada_id AND e.vigente
            WHERE f.fecha=%s AND f.vigente""", (DIA,)).fetchone()[0]
    if not esperado:
        pytest.skip("No hay producción en la fecha de prueba")
    html = html_tablero()
    assert f"{esperado:,}" in html, f"El tablero no muestra las {esperado:,} piezas de la base"


def test_el_semaforo_es_binario_cuando_la_banda_es_cero():
    """Con banda 0 no debe aparecer ningún amarillo: o cumple o no cumple."""
    import main
    assert main._semaforo(90, 92, 0) == "rojo"
    assert main._semaforo(92, 92, 0) == "verde"
    assert main._semaforo(90, 92, 5) == "amarillo"


def test_sin_estandar_el_semaforo_dice_sin_referencia_no_verde():
    """Callar la falta de referencia haría pasar por bueno algo que nadie midió."""
    import main
    assert main._semaforo(90, None, 5) == "sin_referencia"
    assert main._semaforo(None, 92, 5) == "sin_referencia"
    assert main._semaforo(90, 0, 5) == "sin_referencia"


def test_una_fecha_sin_datos_no_truena():
    html = html_tablero(fecha="2001-01-01")
    assert "Ninguna unidad reportó" in html or "Sin parvadas" in html


def test_una_fecha_ilegible_cae_en_la_ultima_con_datos():
    c, _ = entrar("pr_oper")
    r = c.get("/tablero?fecha=no-es-una-fecha", follow_redirects=False)
    assert r.status_code == 200


def test_la_proyeccion_de_envases_se_declara_como_proyeccion():
    html = html_tablero()
    assert "Es una proyección, no un compromiso" in html


def test_los_umbrales_del_tablero_son_configurables():
    with db() as cx:
        claves = {r[0] for r in cx.execute(
            "SELECT clave FROM app.configuracion WHERE grupo='Indicadores'").fetchall()}
    assert {"tablero.banda_amarilla_pct", "tablero.dias_envase",
            "tablero.alerta_mortalidad_pct"} <= claves


def test_la_vista_de_cobertura_separa_reportado_de_validado():
    with db() as cx:
        cols = {r[0] for r in cx.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema='alze' AND table_name='v_cobertura_dia'").fetchall()}
    assert {"unidades_activas", "unidades_con_reporte", "unidades_validadas"} <= cols


def test_primera_mas_segunda_puede_no_sumar_el_total_y_se_explica():
    """
    En S03 faltan piezas entre el desglose y el TOTAL del papel: es el bloque
    derecho ilegible. Si la tabla no lo dice, parece que está mal sumada.
    """
    import main
    filas = main._dia(DIA)
    if not filas:
        pytest.skip("No hay datos en la fecha de prueba")
    t = main._totales(filas)
    if not t["sin_desglosar"]:
        pytest.skip("Ese día el papel sí desglosa todo")
    html = html_tablero()
    assert "no suma el total, y está bien" in html
    assert "sería inventar" in html
    assert f"{t['sin_desglosar']:,}" in html


def test_las_piezas_sin_desglosar_no_se_reparten():
    import main
    filas = main._dia(DIA)
    if not filas:
        pytest.skip("No hay datos en la fecha de prueba")
    t = main._totales(filas)
    assert (t["primera"] or 0) + (t["segunda"] or 0) + t["sin_desglosar"] == t["piezas"],         "El desglose y el total dejaron de cuadrar"


def test_la_mortalidad_acumulada_dice_desde_cuando_suma():
    """
    «Acumulada» normalmente significa desde que entró la parvada. Si el
    sistema solo tiene tres días, decirlo a secas sería mentir por omisión.
    """
    html = html_tablero()
    assert "Mort. acumulada" in html
    with db() as cx:
        completa = cx.execute("""
            SELECT bool_and(x.desde <= p.fecha_ingreso)
            FROM (SELECT parvada_id, min(fecha) desde FROM alze.fact_existencia
                   WHERE vigente GROUP BY parvada_id) x
            JOIN alze.parvada p ON p.parvada_id = x.parvada_id
            WHERE p.fecha_ingreso IS NOT NULL""").fetchone()[0]
    if not completa:
        assert "Ojo con la acumulada" in html
        assert "no desde que entró la parvada" in html
