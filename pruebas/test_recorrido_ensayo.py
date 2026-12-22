"""
Recorrido guiado «¿Cómo se usa?» de la pantalla de cotejo, manual y guía (plan de alertas, fase 6, 22-dic-2026).

SÓLO CONTRA EL ENSAYO: cambia textos del catálogo y el interruptor, y al terminar los deja como estaban. Si el DSN no es
una base «_ensayo», se salta entero.

    set -a; . $D/ensayo.env; . $D/tokens.env; set +a
    export AVICOLA_APP=/opt/avicola-ensayo/app AVICOLA_ENSAYO_BASE=http://127.0.0.1:8079
    /opt/avicola/venv/bin/python -m pytest -q -p no:cacheprovider pruebas/test_recorrido_ensayo.py

Contra qué se desmiente, anterior y ajeno a lo que se construyó:
  * Los textos del recorrido, contra app.recorrido_paso leído aquí: lo que la pantalla ofrece es lo del catálogo, y un
    cambio hecho desde Catálogos se ve sin publicar nada.
  * Los nombres de los colores del manual y de la guía, contra app.color_marca; el color de cada regla de la guía,
    contra app.regla_validacion.origen.
  * La explicación vieja de los colores («rojo, un error…; ámbar, un aviso»), que ya no debe estar en ninguna parte.
"""
import json
import os
import re
import sys

import pytest

DSN = os.environ.get("AVICOLA_DB_DSN", "")
if "_ensayo" not in DSN.rsplit("/", 1)[-1]:
    pytest.skip("test_recorrido_ensayo sólo corre contra la base de ensayo", allow_module_level=True)

sys.path.insert(0, os.environ.get("AVICOLA_APP", "/opt/avicola-ensayo/app"))

import httpx  # noqa: E402
import psycopg  # noqa: E402
from psycopg.rows import dict_row  # noqa: E402

BASE = os.environ.get("AVICOLA_ENSAYO_BASE", "http://127.0.0.1:8079")
TOK = {"oper": os.environ["OPER"], "cons": os.environ["CONS"], "root": os.environ["ROOT"]}
DONDES = {"centro", "faltan", "colores", "casilla", "foto", "historia", "firma"}


def db():
    return psycopg.connect(DSN, autocommit=True, row_factory=dict_row)


def pide(perfil, metodo, ruta, data=None):
    cookies = {"alze_sesion": TOK[perfil]} if perfil else {}
    with httpx.Client(base_url=BASE, cookies=cookies, timeout=180) as c:
        return c.request(metodo, ruta, data=data, follow_redirects=False)


def pasos_bd():
    with db() as cx:
        return cx.execute("""SELECT orden, donde, titulo, texto, activo FROM app.recorrido_paso
                             WHERE pantalla='cotejo' ORDER BY orden""").fetchall()


@pytest.fixture(scope="module")
def hoja():
    with db() as cx:
        r = cx.execute("""SELECT reporte_id FROM alze.reporte WHERE estado <> 'validado'
                          ORDER BY fecha DESC, reporte_id LIMIT 1""").fetchone()
    assert r, "el ensayo no tiene hojas sin firmar"
    return r["reporte_id"]


def pasos_en_pantalla(html):
    """Los pasos que la pantalla le entrega al recorrido (el JSON de la constante PASOS)."""
    m = re.search(r"const PASOS=(\[.*?\]), VERSION=(\"[^\"]*\")", html)
    return (json.loads(m.group(1)), json.loads(m.group(2))) if m else (None, None)


def solo(html):
    m = re.search(r'VERSION="[^"]*", SOLO=(true|false);', html)
    return m.group(1) if m else None


@pytest.fixture
def restaura():
    """Deja los pasos y el interruptor como estaban, pase lo que pase en la prueba."""
    antes = pasos_bd()
    with db() as cx:
        solo = cx.execute("SELECT valor FROM app.configuracion WHERE clave='ayuda.recorrido_solo'").fetchone()
    yield
    with db() as cx:
        for p in antes:
            cx.execute("""UPDATE app.recorrido_paso SET donde=%s, titulo=%s, texto=%s, activo=%s
                          WHERE pantalla='cotejo' AND orden=%s""",
                       (p["donde"], p["titulo"], p["texto"], p["activo"], p["orden"]))
        cx.execute("UPDATE app.configuracion SET valor=%s WHERE clave='ayuda.recorrido_solo'",
                   (solo["valor"] if solo else None,))


# ------------------------------------------------------------------ cómo nace

def test_nacen_siete_pasos_activos_y_el_interruptor_en_si():
    p = pasos_bd()
    assert [x["orden"] for x in p] == [1, 2, 3, 4, 5, 6, 7]
    assert all(x["activo"] for x in p)
    assert {x["donde"] for x in p} <= DONDES
    # Los colores se nombran con su marcador, no con su nombre escrito: el nombre vive en app.color_marca.
    tres = next(x for x in p if x["donde"] == "colores")["texto"]
    assert "{lectura}" in tres and "{papel}" in tres and "{rango}" in tres
    with db() as cx:
        v = cx.execute("""SELECT coalesce(valor, valor_default) v, tipo FROM app.configuracion
                          WHERE clave='ayuda.recorrido_solo'""").fetchone()
    assert v and v["v"] == "true" and v["tipo"] == "booleano"


# ------------------------------------------------------------------ la pantalla ofrece lo del catálogo

def test_la_hoja_ofrece_el_boton_y_los_pasos_del_catalogo(hoja):
    r = pide("oper", "GET", f"/validacion/{hoja}")
    assert r.status_code == 200
    assert 'id="btnrecorrido"' in r.text and "¿Cómo se usa?" in r.text
    pasos, version = pasos_en_pantalla(r.text)
    bd = [x for x in pasos_bd() if x["activo"]]
    assert [(p["orden"], p["donde"], p["titulo"], p["texto"]) for p in pasos] == \
           [(p["orden"], p["donde"], p["titulo"], p["texto"]) for p in bd]
    assert version and len(version) == 12
    assert solo(r.text) == "true"
    # Los anclajes a los que se refiere el recorrido existen en la hoja.
    for ancla in ('id="dato-faltan"', 'class="leyenda-marcas"', 'id="ayuda-historia"'):
        assert ancla in r.text, ancla


def test_un_cambio_en_catalogos_se_ve_sin_publicar_y_cambia_la_version(hoja, restaura):
    _, v1 = pasos_en_pantalla(pide("oper", "GET", f"/validacion/{hoja}").text)
    nuevo = "Texto de prueba del ensayo: {lectura} se resuelve mirando la foto."
    r = pide("oper", "POST", "/catalogos/recorrido", data={
        "accion": "editar", "pk_pantalla": "cotejo", "pk_orden": "3", "campo_texto": nuevo})
    assert r.status_code == 303 and "actualizados" in r.headers["location"]
    pasos, v2 = pasos_en_pantalla(pide("oper", "GET", f"/validacion/{hoja}").text)
    assert next(p for p in pasos if p["orden"] == 3)["texto"] == nuevo
    assert v2 != v1, "la versión no cambió: el recorrido no se volvería a abrir tras cambiar los textos"
    with db() as cx:
        a = cx.execute("""SELECT accion, entidad, llave FROM app.auditoria
                          ORDER BY auditoria_id DESC LIMIT 1""").fetchone()
    assert a["accion"] == "catalogo_editar" and a["entidad"] == "app.recorrido_paso" and a["llave"] == "cotejo|3"


def test_un_lugar_que_no_es_de_la_lista_no_se_guarda(restaura):
    r = pide("oper", "POST", "/catalogos/recorrido", data={
        "accion": "editar", "pk_pantalla": "cotejo", "pk_orden": "2", "campo_donde": "#cualquier-cosa"})
    assert r.status_code == 303
    assert next(p for p in pasos_bd() if p["orden"] == 2)["donde"] == "faltan"


def test_el_texto_del_catalogo_nunca_se_vuelve_html(hoja, restaura):
    with db() as cx:
        cx.execute("""UPDATE app.recorrido_paso SET texto='<img src=x onerror=alert(1)> y {papel}'
                      WHERE pantalla='cotejo' AND orden=4""")
    r = pide("oper", "GET", f"/validacion/{hoja}")
    assert r.status_code == 200
    assert "<img src=x" not in r.text
    pasos, _ = pasos_en_pantalla(r.text)
    assert next(p for p in pasos if p["orden"] == 4)["texto"].startswith("<img")   # llega como dato, no como etiqueta
    assert "dest.textContent=''" in r.text
    assert "insertAdjacentHTML" not in r.text and "innerHTML=t" not in r.text


def test_sin_pasos_activos_no_hay_boton_y_la_hoja_sigue(hoja, restaura):
    with db() as cx:
        cx.execute("UPDATE app.recorrido_paso SET activo=false WHERE pantalla='cotejo'")
    r = pide("oper", "GET", f"/validacion/{hoja}")
    assert r.status_code == 200
    assert 'id="btnrecorrido"' not in r.text and "const PASOS=" not in r.text
    assert 'id="frmceldas"' in r.text or 'class="leyenda-marcas"' in r.text


def test_con_el_interruptor_apagado_solo_se_abre_con_el_boton(hoja, restaura):
    with db() as cx:
        cx.execute("UPDATE app.configuracion SET valor='false' WHERE clave='ayuda.recorrido_solo'")
    r = pide("oper", "GET", f"/validacion/{hoja}")
    assert solo(r.text) == "false"
    assert 'id="btnrecorrido"' in r.text


def test_consulta_ve_la_ayuda_pero_no_cambia_sus_textos(hoja):
    r = pide("cons", "GET", f"/validacion/{hoja}")
    assert r.status_code == 200 and 'id="btnrecorrido"' in r.text
    antes = pasos_bd()
    r = pide("cons", "POST", "/catalogos/recorrido", data={
        "accion": "editar", "pk_pantalla": "cotejo", "pk_orden": "1", "campo_titulo": "cambiado por consulta"})
    assert r.status_code == 403
    assert pasos_bd() == antes
    assert pide(None, "GET", f"/validacion/{hoja}").status_code == 303


# ------------------------------------------------------------------ manual y guía

def test_el_manual_trae_el_proceso_con_los_colores_del_catalogo():
    r = pide("cons", "GET", "/manual")
    assert r.status_code == 200
    assert "Del papel a la firma" in r.text
    with db() as cx:
        nombres = {c["clave"]: c["nombre"] for c in cx.execute("SELECT clave, nombre FROM app.color_marca")}
    for k in ("lectura", "papel", "rango"):
        assert f'class="fig m-{k}"' in r.text and nombres[k] in r.text, k
    for paso in ("Foto", "Lectura", "Cotejo a ciegas", "Firma", "Reabrir", "Historia", "Patrones", "Bitácora",
                 "Resumen de la mañana"):
        assert f"<b>{paso}</b>" in r.text, paso


def test_la_guia_ya_no_explica_los_colores_viejos_y_dice_el_color_de_cada_regla():
    r = pide("cons", "GET", "/guia")
    assert r.status_code == 200
    assert "rojo, un error o una celda ilegible" not in r.text
    assert "¿Cómo se" in r.text and "cotejo a ciegas" in r.text
    with db() as cx:
        reglas = cx.execute("""SELECT codigo, origen FROM app.regla_validacion
                               WHERE origen IN ('lectura','papel','rango')""").fetchall()
    assert reglas
    filas = re.findall(r"<tr>\s*<td><code>([^<]+)</code></td>.*?</tr>", r.text, re.S)
    assert filas, "la guía no trae la tabla de revisiones"
    for g in reglas:
        m = re.search(r"<td><code>" + re.escape(g["codigo"]) + r"</code></td>(.*?)</tr>", r.text, re.S)
        assert m and f'class="fig m-{g["origen"]}"' in m.group(1), g["codigo"]
