"""
F17 (30-nov-2026) — cotejo en la grilla y cierre de semana contra el estándar.

Victor: «debes tener la grilla para que el usuario lo edite, pueda ver la imagen en emergente y que al
pasar el mouse o posicionarse en el dato con duda se le diga qué es lo que pasa… hay un estándar de la
raza para validar por sección si estamos por encima, en línea con la raza o por debajo».

Lo que se prueba:
  · la lista «Validaciones» ya no está; cada duda viaja en su celda (data-dudas) con qué hacer;
  · las reglas del motor, R5 y V12 dicen a qué bloque/renglón/campo apuntan;
  · Consulta ve las marcas sin inputs; el permiso de corregir no cambió;
  · /cierre exige sesión, Consulta lo ve, el Excel baja, el menú lo trae;
  · el cálculo del cierre cuadra con el universo y con cifras conocidas (faltante de S02 C2 del PDF: 7 cajas).
"""
import json
import os
import re
import sys
from datetime import date

import httpx
import pytest

sys.path.insert(0, "/opt/avicola/app")
from test_bloque_a import BASE, DSN, db, entrar, usuarios_de_prueba  # noqa: E402,F401

# main lee el DSN del ambiente; corriendo este archivo solo (sin el resto de la suite) nadie lo pone
os.environ.setdefault("AVICOLA_DB_DSN", DSN)
from test_ilegible import REP, una_celda_ilegible  # noqa: E402,F401

import cierre  # noqa: E402
import main  # noqa: E402
from normalizador import normalizar  # noqa: E402
from validador import validar  # noqa: E402


# =============================================================== la pantalla
def test_la_lista_de_validaciones_ya_no_esta_y_la_grilla_es_lo_primero():
    c, _ = entrar("pr_oper")
    html = c.get(f"/validacion/{REP}").text
    assert 'style="margin-top:0">Validaciones' not in html, "La lista de arriba tenía que irse"
    assert "barra-cotejo" in html and "Dudas abiertas" in html
    # la grilla (el primer bloque) viene antes que las firmas y el dictamen
    assert html.index('class="grupo">Producción') < html.index("Dictamen")


def test_sin_foto_el_boton_dice_por_que(una_celda_ilegible):
    """La hoja de prueba no tiene foto guardada: el botón apagado dice por qué, no se esconde."""
    c, _ = entrar("pr_oper")
    html = c.get(f"/validacion/{REP}").text
    assert "No hay foto guardada" in html
    assert 'id="pf"' not in html, "Sin foto no hay emergente que abrir"


def test_la_celda_ilegible_lleva_su_duda_y_que_hacer(una_celda_ilegible):
    c, _ = entrar("pr_oper")
    html = c.get(f"/validacion/{REP}").text
    celdas = re.findall(r"<td class=\"duda (\w+)\" data-dudas='([^']*)'", html)
    assert celdas, "Ninguna celda salió marcada"
    ilegibles = [json.loads(d.replace("&quot;", '"')) for _, d in celdas
                 if '"ilegible"' in d]
    assert ilegibles, "La celda «?» tiene que ser una duda"
    duda = ilegibles[0][0]
    assert duda["nivel"] == "ilegible" and duda["que_hacer"], duda
    assert "foto" in duda["que_hacer"].lower()
    assert 'placeholder="ilegible"' in html


def test_v2_apunta_al_renglon_total_de_su_columna(una_celda_ilegible):
    """Con una celda «?» en frágil 1, V2 no puede comprobar esa columna y lo dice en el TOTAL de frágil 1."""
    with db() as cx:
        filas = cx.execute("""SELECT bloque, fila_etiqueta, campo, nivel FROM alze.validacion
                              WHERE reporte_id=%s AND regla='V2' AND campo LIKE 'fragil1%%'""", (REP,)).fetchall()
    assert filas, "V2 tenía que señalar la columna frágil 1"
    assert all(b == "produccion" and f == "TOTAL" for b, f, _, _ in filas), filas


def test_las_reglas_del_motor_dicen_a_que_celda_apuntan(una_celda_ilegible):
    with db() as cx:
        sin = cx.execute("""SELECT regla, count(*) FROM alze.validacion
                            WHERE reporte_id=%s AND nivel IN ('error','warn') AND resuelta=false
                              AND bloque IS NULL AND regla NOT IN ('R4','V5')
                            GROUP BY regla""", (REP,)).fetchall()
    # R4 y V5 son del bloque entero y ya llevan bloque; lo demás abierto debe tener destino
    assert sin == [], f"Dudas abiertas sin destino: {sin}"


def test_consulta_ve_las_marcas_sin_poder_editar(una_celda_ilegible):
    c, _ = entrar("pr_cons")
    html = c.get(f"/validacion/{REP}").text
    assert 'class="duda ' in html and 'tabindex="0"' in html
    assert 'name="c|' not in html, "Consulta no debe ver inputs"
    assert c.post(f"/validacion/{REP}/celdas", data={}, follow_redirects=False).status_code == 403


def test_el_mapeo_de_dudas_a_celdas():
    """Sin base: cómo cuelga cada duda de su celda, renglón o bloque, incluida la etiqueta «CASETA 1»."""
    bloques = {
        "produccion": {"cols": [("blanco_cajas", "x"), ("total_cajas", "x")],
                       "filas": [{"fila": 1, "etiqueta": "CASETA 1", "blanco_cajas": "?", "total_cajas": "5"},
                                 {"fila": 2, "etiqueta": "TOTAL", "blanco_cajas": "3", "total_cajas": "5"}]},
        "envases": {"cols": [("ex_final", "x")],
                    "filas": [{"fila": 1, "etiqueta": "CONO DF", "ex_final": "4"}]},
    }
    validaciones = [
        {"regla": "V13", "nivel": "error", "mensaje": "m", "valor_esperado": "1", "valor_hallado": "2",
         "entidad": "caseta 1 · blanco_cajas", "bloque": "produccion", "fila_etiqueta": "1",
         "campo": "blanco_cajas", "resuelta": False},
        {"regla": "V2", "nivel": "error", "mensaje": "m", "valor_esperado": None, "valor_hallado": None,
         "entidad": "TOTAL piezas", "bloque": "produccion", "fila_etiqueta": "TOTAL",
         "campo": "total_cajas", "resuelta": False},
        {"regla": "R5", "nivel": "warn", "mensaje": "m", "valor_esperado": "a", "valor_hallado": "b",
         "entidad": "envases · renglón CONO DF", "bloque": "envases", "fila_etiqueta": "CONO DF",
         "campo": None, "resuelta": False},
        {"regla": "R4", "nivel": "warn", "mensaje": "m", "valor_esperado": None, "valor_hallado": None,
         "entidad": "YEMA", "bloque": "produccion", "fila_etiqueta": None, "campo": None, "resuelta": False},
        {"regla": "V1", "nivel": "ok", "mensaje": "ok", "valor_esperado": None, "valor_hallado": None,
         "entidad": "todas", "bloque": None, "fila_etiqueta": None, "campo": None, "resuelta": False},
        {"regla": "V7", "nivel": "error", "mensaje": "ya resuelta", "valor_esperado": None,
         "valor_hallado": None, "entidad": "caseta 1", "bloque": "produccion", "fila_etiqueta": "1",
         "campo": "blanco_cajas", "resuelta": True},
    ]
    d = main._dudas(bloques, validaciones, {"V13": "haz esto", "R5": "mira la foto"}, "ilegible: foto")
    assert [x["regla"] for x in d["celda"]["produccion|1|blanco_cajas"]] == ["?", "V13"]
    assert d["celda"]["produccion|1|blanco_cajas"][1]["que_hacer"] == "haz esto"
    assert "produccion|2|total_cajas" in d["celda"]
    assert [x["regla"] for x in d["fila"]["envases|1"]] == ["R5"]
    assert [x["regla"] for x in d["bloque"]["produccion"]] == ["R4"]
    assert d["general"] == []
    # Desde el 21-dic-2026 (plan de alertas, fase 1) el color sale del origen, no del nivel, y se cuentan puntos:
    # el «?» y su V13 son una casilla (azul: la lectura manda), el TOTAL es ámbar, el renglón de envases y el bloque
    # (R4) son azules. Faltan 4 para firmar. El detalle está en test_colores_por_origen.py.
    assert d["cuenta"]["lectura"] == 3 and d["cuenta"]["papel"] == 1
    assert d["faltan"] == 4 and d["abiertas"] == 4
    assert d["clase"]["produccion|1|blanco_cajas"] == "m-lectura" and d["clase"]["envases|1"] == "m-lectura"
    assert d["clase"]["produccion|2|total_cajas"] == "m-papel"


def test_las_reglas_tienen_que_hacer_y_se_editan_en_catalogos():
    with db() as cx:
        sin = cx.execute("SELECT count(*) FROM app.regla_validacion WHERE que_hacer IS NULL").fetchone()[0]
    assert sin == 0, "Toda regla dice qué hacer"
    c, _ = entrar("pr_oper")
    html = c.get("/catalogos/validaciones").text
    assert "Qué hacer" in html and "R5" in html
    assert entrar("pr_cons")[0].get("/catalogos/validaciones").status_code == 200


# ================================================================= el cierre
def test_el_cierre_exige_sesion_y_consulta_lo_ve():
    r = httpx.get(f"{BASE}/cierre", follow_redirects=False, timeout=20)
    assert r.status_code == 303 and r.headers["location"] == "/entrar"
    c, _ = entrar("pr_cons")
    r = c.get("/cierre?semana=2026-11-16")
    assert r.status_code == 200 and "Cierre de semana" in r.text
    assert "Contra el estándar" in r.text and "Mortalidad" in r.text
    x = c.get("/cierre.xlsx?semana=2026-11-16")
    assert x.status_code == 200 and x.headers["content-type"].startswith("application/vnd.openxml")
    assert len(x.content) > 5000


def test_el_menu_trae_el_cierre():
    with db() as cx:
        m = cx.execute("SELECT grupo, ruta, permiso, activa FROM app.menu_entrada WHERE clave='cierre'").fetchone()
    assert m == ("Reporte", "/cierre", "reportes.ver", True)


def test_comparar_con_el_estandar_usa_una_sola_convencion():
    assert cierre.comparar(90, 90, 0) == "por_encima"
    assert cierre.comparar(91.5, 90, 0) == "por_encima"
    assert cierre.comparar(89.9, 90, 0) == "por_debajo", "Con banda 0 no hay «en línea»"
    assert cierre.comparar(86, 90, 5) == "en_linea"
    assert cierre.comparar(84.9, 90, 5) == "por_debajo"
    assert cierre.comparar(None, 90, 5) == "sin_referencia"
    assert cierre.comparar(90, None, 5) == "sin_referencia"


def _fila(fecha, unidad, parvada, piezas, aves, std, raza="hyline_w80", mort=0, edad=50, **extra):
    f = {"fecha": fecha, "unidad_id": unidad, "parvada": parvada, "raza": raza, "edad_semanas": edad,
         "ex_inicial": (aves + mort) if aves is not None else None, "ex_final": aves, "mortalidad": mort,
         "piezas_total": piezas,
         "pct_prod_calculado": round(piezas / aves * 100, 2) if (piezas is not None and aves) else None,
         "estandar_pct_postura": std, "firmado": False, "sin_desglosar_piezas": 0,
         "bueno_piezas": piezas, "b1_piezas": 0, "extra_piezas": 0, "fragil1_piezas": 0, "fragil2_piezas": 0,
         "manchado_piezas": 0, "roto1_piezas": 0, "roto2_piezas": 0, "yema_piezas": 0}
    f.update(extra)
    return f


def test_faltante_de_cajas_reproduce_el_pdf_del_cierre():
    """S02 caseta 2, 16-nov: STD 94.00 %, 24,946 aves, 83.90 % obtenido → 7 cajas faltantes (PDF)."""
    d = date(2026, 11, 16)
    aves, std = 24946, 94.0
    piezas = round(aves * 0.839)
    u = [_fila(d, "S02", "2", piezas, aves, std)]
    secciones, total = cierre.contra_estandar(u, [d], 360, 5, {"S02": "Seccion 2"})
    c = secciones[0]["casetas"][0]
    assert c["dias"][d]["faltante"] == 7.0, c["dias"][d]
    assert c["estado"] == "por_debajo" and total["faltante"] == 7.0
    # por encima del estándar no hay faltante, y el estado lo dice
    u2 = [_fila(d, "S01", "1", round(27907 * 0.8714), 27907, 81.4)]
    s2, _ = cierre.contra_estandar(u2, [d], 360, 5, {})
    c2 = s2[0]["casetas"][0]
    assert c2["dias"][d]["faltante"] == 0.0 and c2["estado"] == "por_encima"
    # sin raza no hay referencia, y se cuenta
    u3 = [_fila(d, "S07", "1", 100, 1000, None, raza=None)]
    s3, t3 = cierre.contra_estandar(u3, [d], 360, 5, {})
    assert s3[0]["casetas"][0]["estado"] == "sin_referencia" and t3["sin_raza"] == 1


def test_produccion_por_dia_y_mortalidad_con_cifras_conocidas():
    d1, d2 = date(2026, 11, 16), date(2026, 11, 17)
    u = [_fila(d1, "S01", "1", 36000, 40000, 90, mort=5, extra_piezas=2400, bueno_piezas=33600),
         _fila(d1, "S01", "2", 18000, 20000, 90, mort=3),
         _fila(d2, "S01", "1", 35640, 39995, 90, mort=4, bueno_piezas=35640)]
    prod, total = cierre.produccion_por_dia(u, [d1, d2, date(2026, 11, 18)], 360, 240)
    assert prod[0]["piezas"] == 54000 and prod[0]["aves"] == 60000 and prod[0]["pct"] == 90.0
    # 33,600 + 18,000 bueno ÷ 360 = 143.33 cajas; 2,400 extra ÷ 240 = 10 cajas
    assert prod[0]["tipos"]["extra_piezas"] == 10.0 and prod[0]["cajas"] == round(51600 / 360 + 10, 2)
    assert prod[0]["pct_linea"] == 100.0 and prod[0]["pct_segunda"] == 0.0
    assert prod[2]["sin_hoja"] is True
    assert total["piezas"] == 54000 + 35640
    mort, mt = cierre.mortalidad(u, [d1, d2], {"S01": "Seccion 1"})
    c1 = mort[0]["casetas"][0]
    assert c1["aves_inicio"] == 40005 and c1["total"] == 9 and c1["pct"] == round(9 / 40005 * 100, 2)
    assert c1["dias"][d1] == {"n": 5, "alta": False}
    assert mort[0]["total"]["total"] == 12 and mt["total"] == 12
    ex, et = cierre.existencia(u, {"S01": "Seccion 1"})
    assert ex[0]["casetas"][0]["aves"] == 39995 and ex[0]["casetas"][0]["fecha"] == d2
    assert et == {"aves": 39995 + 20000, "sin_dato": 0}


def test_la_mortalidad_alta_se_marca_y_el_total_se_da_con_y_sin_ella():
    """S09 caseta 2, nov-2026: 1,680 y 3,392 «muertas» con 98 semanas eran una despoblación (crítica B3)."""
    d1, d2 = date(2026, 11, 19), date(2026, 11, 20)
    # 1,680 de 6,680 aves = 25 % (alta); 3 de 3,303 = 0.09 % (normal); 65 de 36,065 = 0.18 % (alta con 0.15)
    u = [_fila(d1, "S09", "2", 100, 5000, 70, mort=1680), _fila(d2, "S09", "2", 100, 3300, 70, mort=3),
         _fila(d1, "S09", "1", 30000, 36000, 85, mort=50)]
    mort, mt = cierre.mortalidad(u, [d1, d2], {}, mort_max_pct=0.15)
    c2 = [c for c in mort[0]["casetas"] if c["parvada"] == "2"][0]
    assert c2["dias"][d1]["alta"] is True and c2["dias"][d2]["alta"] is False
    assert c2["total"] == 1683 and c2["total_sin_altas"] == 3 and c2["altas"] == 1
    assert mt["total"] == 1733 and mt["total_sin_altas"] == 53
    # con el parámetro en 0 nada se marca: la convención la fija Control de Producción
    mort0, _ = cierre.mortalidad(u, [d1, d2], {}, mort_max_pct=0)
    assert all(not x["alta"] for c in mort0[0]["casetas"] for x in c["dias"].values())


def test_linea_y_segunda_sobre_lo_desglosado_y_lo_que_falta_se_nombra():
    """Con 25 % de cajas sin desglosar, el % de línea se calcula sobre lo desglosado y lo dice (crítica B2/B3)."""
    d = date(2026, 11, 16)
    # 36,000 piezas: 24,000 bueno, 3,000 roto, 9,000 sin desglosar
    u = [_fila(d, "S01", "1", 36000, 40000, 90, bueno_piezas=24000, roto1_piezas=3000, sin_desglosar_piezas=9000)]
    prod, _ = cierre.produccion_por_dia(u, [d], 360, 240, desglose_minimo=50)
    p = prod[0]
    assert p["cajas"] == 100.0 and p["sin_desglosar"] == 25.0 and p["pct_desglosado"] == 75.0
    assert p["pct_linea"] == round(24000 / 27000 * 100, 2) and p["pct_segunda"] == round(3000 / 27000 * 100, 2)
    assert round(p["pct_linea"] + p["pct_segunda"], 1) == 100.0
    prod2, _ = cierre.produccion_por_dia(u, [d], 360, 240, desglose_minimo=80)
    assert prod2[0]["pct_linea"] is None and prod2[0]["pct_desglosado"] == 75.0, "Por debajo del mínimo no se imprime"
    faltan = cierre.lo_que_falta(u, [d, date(2026, 11, 17)], ["S01", "S07"], {"S07": "Seccion 7"})
    assert [(x["unidad_id"], x["toda"], len(x["dias"])) for x in faltan] == [("S01", False, 1), ("S07", True, 2)]
    ex, et = cierre.existencia([_fila(d, "S11", "1", None, None, None)], {})
    assert ex[0]["casetas"][0]["aves"] is None and ex[0]["total"] is None and et == {"aves": 0, "sin_dato": 1}


def test_una_postura_imposible_es_dudosa_y_no_decide_el_estado():
    """S03 caseta 2 el 20-nov-2026: 482 % por una hoja mal leída (crítica, 2.ª vuelta, B2)."""
    d1, d2 = date(2026, 11, 19), date(2026, 11, 20)
    # 80.56 % contra un STD de 92 (más de 5 puntos abajo: por debajo); al día siguiente 482 %
    u = [_fila(d1, "S03", "2", 29000, 36000, 92), _fila(d2, "S03", "2", 17280, 3584, 92)]
    s, t = cierre.contra_estandar(u, [d1, d2], 360, 5, {}, postura_max=100)
    c = s[0]["casetas"][0]
    assert c["dias"][d2]["dudosa"] is True and c["dias"][d2]["estado"] == "sin_referencia"
    assert c["dudosas"] == 1 and c["pct"] == round(29000 / 36000 * 100, 2), "la semana va sin el día dudoso"
    assert c["estado"] == "por_debajo" and t["dudosas"] == 1
    s0, _ = cierre.contra_estandar(u, [d1, d2], 360, 5, {}, postura_max=0)
    assert s0[0]["casetas"][0]["dias"][d2]["dudosa"] is False, "con el parámetro en 0 no se marca nada"


def test_numerador_y_denominador_sobre_las_mismas_casetas():
    """Producción y mortalidad: la fila dice de cuántas casetas es cada cifra (crítica, 2.ª vuelta, B1)."""
    d = date(2026, 11, 20)
    u = [_fila(d, "S01", "1", 30000, 36000, 90, mort=10), _fila(d, "S11", "1", 90000, None, None, mort=33, ex_inicial=None)]
    prod, _ = cierre.produccion_por_dia(u, [d], 360, 240)
    p = prod[0]
    assert p["piezas"] == 120000 and p["aves"] == 36000 and p["casetas"] == 2 and p["casetas_con_aves"] == 1
    assert p["pct"] == round(30000 / 36000 * 100, 2), "el % va sobre la caseta que trae las dos cifras"
    mort, mt = cierre.mortalidad(u, [d], {}, mort_max_pct=5)
    assert mt["total"] == 43 and mt["aves_inicio"] == 36010 and mt["casetas"] == 2 and mt["casetas_con_aves"] == 1
    assert mt["pct"] == round(10 / 36010 * 100, 2), "la caseta sin aves lista sus muertas pero no entra al %"


def test_el_cierre_cuadra_con_el_universo_de_la_base():
    """Las cifras de la pantalla son las de alze.v_universo: se suma por SQL y por cierre.py."""
    d1, d2 = date(2026, 11, 16), date(2026, 11, 22)
    with db() as cx:
        piezas, mort = cx.execute("""SELECT COALESCE(sum(piezas_total),0), COALESCE(sum(mortalidad),0)
                                     FROM alze.v_universo WHERE fecha BETWEEN %s AND %s""", (d1, d2)).fetchone()
    if not piezas:
        pytest.skip("No hay hojas de esa semana en esta base")
    rango = main._rango("2026-11-16")
    u = main._universo(rango["desde"], rango["hasta"], False, None)
    datos = cierre.armar(u, u, rango, {"por_caja": 360, "por_extra": 240, "banda": 5, "n_semanas": 1},
                         {}, 11)
    assert datos["produccion_total"]["piezas"] == piezas
    assert datos["mortalidad_total"]["total"] == mort
    assert datos["semanas"][0]["piezas"] == piezas
