"""
Colores por origen y lo que falta para firmar (plan de alertas, fase 1, 21-dic-2026, TODO W47).

Contra qué se desmiente: los cuatro casos de la hoja 26-12-14-S01, careados contra la foto el 16 y el 19-dic
(_AGENT/prompts/2026-12-21-alertas-y-auditoria/00-prompt-maestro.md, «Contra qué se desmiente»):
  · ROTO: las casetas suman 1,240 y el TOTAL dice 1,440            → ámbar «no cuadra», sobran 200
  · el % de postura de la caseta 4 no reproduce sus piezas          → ámbar
  · alimento, consumo de las casetas 4 y 5: las lecturas no coinciden → azul «lectura dudosa» (una sola vez por casilla,
    aunque traiga el «?» y la marca R5)
  · el «=» de BLANCO ya no marca nada                               → sin color
Y el orden: una casilla con lectura dudosa Y no cuadra sale AZUL; «fecha de nacimiento» (V8b) no sale en la hoja; lo
que no se pudo comprobar es gris y no cuenta; lo fuera de rango se pinta pero no detiene la firma.

El origen de cada regla se lee de app.regla_validacion.origen cuando hay base (AVICOLA_DB_DSN): cambiar ahí el origen
de V2 a «lectura» tiene que poner en rojo test_los_cuatro_casos_de_la_hoja_del_14. Sin base, usa el respaldo de
marcas.py. AVICOLA_APP dice qué código se prueba (en el ensayo, /opt/avicola-ensayo/app).
"""
import os
import sys

sys.path.insert(0, os.environ.get("AVICOLA_APP", "/opt/avicola/app"))
os.environ.setdefault("AVICOLA_DB_DSN", "postgresql://nadie@127.0.0.1:9/ninguna")

import marcas  # noqa: E402
import main  # noqa: E402

COLS_PROD = main.BLOQUES["produccion"]["cols"]


def _origenes():
    """Los de la base si hay una con la columna; si no, el respaldo del módulo."""
    try:
        return main._origenes()
    except Exception:
        return {}


def _fila_prod(n, etiqueta, **valores):
    f = {"fila": n, "etiqueta": etiqueta}
    f.update({c[0]: None for c in COLS_PROD})
    f.update(valores)
    return f


def _hoja_del_14():
    bloques = {
        "produccion": {**main.BLOQUES["produccion"], "clave": "produccion", "filas": [
            _fila_prod(1, "1", roto1_restos="270", blanco_cajas="41", blanco_restos="="),
            _fila_prod(3, "3", roto1_restos="248", blanco_cajas="48", blanco_restos="55"),
            _fila_prod(4, "4", roto1_restos="176", blanco_cajas="47", blanco_restos="150", pct_prod="82.98"),
            _fila_prod(5, "5", roto1_restos="350", blanco_cajas="50", blanco_restos="="),
            _fila_prod(7, "TOTAL", roto1_cajas="1", roto1_restos="3+160", blanco_cajas="288", blanco_restos="345")]},
        "existencia": {**main.BLOQUES["existencia"], "clave": "existencia", "filas": [
            {"fila": 4, "etiqueta": "4", "edad": "60", "ex_inicial": "27530", "entradas": None,
             "mortalidad": "2/10", "salidas": None, "ex_final": "27518", "pct_mor": None}]},
        "alimento": {**main.BLOQUES["alimento"], "clave": "alimento", "filas": [
            {"fila": 4, "etiqueta": "4", "ex_inicial": None, "entrada": None, "consumo": "?", "ex_final": None,
             "tipo_alimento": None, "tinta": None, "es_silo": None},
            {"fila": 5, "etiqueta": "5", "ex_inicial": None, "entrada": None, "consumo": "?", "ex_final": None,
             "tipo_alimento": None, "tinta": None, "es_silo": None}]},
        "envases": {**main.BLOQUES["envases"], "clave": "envases", "filas": []},
    }

    def v(regla, nivel, bloque, fila, campo, esp=None, hal=None):
        return {"validacion_id": None, "regla": regla, "nivel": nivel, "mensaje": "m", "entidad": "e",
                "valor_esperado": esp, "valor_hallado": hal, "bloque": bloque, "fila_etiqueta": fila,
                "campo": campo, "resuelta": False}

    validaciones = [
        v("V2", "error", "produccion", "TOTAL", "roto1_cajas", "1240", "1440"),
        v("V3", "warn", "produccion", "4", "pct_prod", "83.58", "82.98"),
        v("R5", "warn", "alimento", "4", "consumo", "3054", "3034"),
        v("R5", "warn", "alimento", "5", "consumo", "2954", "2934"),
        v("V1", "error", "existencia", "4", None, "27530", "27518"),
        v("V8b", "warn", "existencia", "4", "edad", "1", "5"),
        v("V2", "no_verificable", "produccion", "TOTAL", "fragil1_cajas"),
    ]
    return bloques, validaciones


def _dudas(bloques, validaciones, origenes=None):
    return main._dudas(bloques, validaciones, {}, "", cat=marcas.catalogo_de([]),
                       origenes=_origenes() if origenes is None else origenes)


def test_los_cuatro_casos_de_la_hoja_del_14():
    d = _dudas(*_hoja_del_14())
    c = d["origen"]
    assert c["produccion|7|roto1_cajas"] == "papel", "ROTO: suma 1,240 contra TOTAL 1,440 es «no cuadra»"
    assert c["produccion|4|pct_prod"] == "papel", "el % de postura de la caseta 4 es «no cuadra»"
    assert c["alimento|4|consumo"] == "lectura" and c["alimento|5|consumo"] == "lectura", "consumo «?» es azul"
    assert c["existencia|4"] == "papel", "el balance de aves de la caseta 4 es «no cuadra»"
    assert not any(k.startswith("produccion|1|blanco") or k.startswith("produccion|5|blanco") for k in c), \
        "el «=» de BLANCO ya no marca nada"
    roto = d["celda"]["produccion|7|roto1_cajas"][0]
    assert roto["dif"]["texto"] == "sobran 200", roto["dif"]


def test_el_interrogante_y_su_r5_son_un_solo_punto_y_el_globito_los_cuenta_una_vez():
    d = _dudas(*_hoja_del_14())
    assert [x["regla"] for x in d["celda"]["alimento|4|consumo"]] == ["?", "R5"]
    # ROTO, % caseta 4, balance caseta 4 (ámbar) + consumo 4 y 5 (azul) = 5. V8b y el no verificable no cuentan.
    assert d["cuenta"]["papel"] == 3 and d["cuenta"]["lectura"] == 2, d["cuenta"]
    assert d["faltan"] == 5, d["faltan"]


def test_fecha_de_nacimiento_no_sale_en_la_hoja_y_lo_no_comprobable_es_gris():
    d = _dudas(*_hoja_del_14())
    assert d["del_catalogo"] == 1
    assert all(x["regla"] != "V8b" for g in ("celda", "fila", "bloque") for lst in d[g].values() for x in lst)
    assert d["origen"]["produccion|7|fragil1_cajas"] == "gris" and d["cuenta"]["gris"] == 1


def test_lectura_dudosa_y_no_cuadra_en_la_misma_casilla_sale_azul():
    bloques, validaciones = _hoja_del_14()
    validaciones.append({"validacion_id": None, "regla": "R5", "nivel": "warn", "mensaje": "m", "entidad": "e",
                         "valor_esperado": "1440", "valor_hallado": "1240", "bloque": "produccion",
                         "fila_etiqueta": "TOTAL", "campo": "roto1_cajas", "resuelta": False})
    d = _dudas(bloques, validaciones)
    assert d["origen"]["produccion|7|roto1_cajas"] == "lectura", "mientras la máquina dude, no se culpa al papel"
    assert [x["origen"] for x in d["celda"]["produccion|7|roto1_cajas"]] == ["lectura", "papel"]


def test_fuera_de_rango_se_pinta_pero_no_detiene_la_firma():
    bloques, _ = _hoja_del_14()
    validaciones = [{"validacion_id": None, "regla": "V13", "nivel": "error", "mensaje": "m", "entidad": "e",
                     "valor_esperado": "30", "valor_hallado": "300", "bloque": "produccion", "fila_etiqueta": "3",
                     "campo": "blanco_cajas", "resuelta": False}]
    d = _dudas(bloques, validaciones)
    assert d["origen"]["produccion|3|blanco_cajas"] == "rango"
    # la hoja trae además los dos «?» del consumo (azules): el magenta no suma a lo que falta para firmar
    assert d["cuenta"]["rango"] == 1 and d["faltan"] == d["cuenta"]["lectura"] == 2


def test_las_resueltas_no_cuentan():
    bloques, validaciones = _hoja_del_14()
    for x in validaciones:
        x["resuelta"] = True
    d = _dudas(bloques, validaciones)
    # quedan sólo los dos «?» del consumo, que son de la hoja y no de la tabla de validaciones
    assert d["faltan"] == 2 and d["cuenta"]["papel"] == 0


def test_un_color_que_no_es_color_no_llega_a_la_hoja_de_estilo():
    cat = marcas.catalogo_de([{"clave": "lectura", "color": "red;}</style><script>", "nombre": "X"}])
    assert cat["lectura"]["color"] == marcas.RESPALDO["lectura"]["color"] and cat["lectura"]["nombre"] == "X"
