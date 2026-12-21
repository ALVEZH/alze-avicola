"""
Cerrar una marca con su causa, el texto del candado y la huella de la firma (plan de alertas, fase 2, 21-dic-2026).

Sin base: prueba la lógica pura de marcas.py y el _dudas de main.py. Las rutas (firmar, cerrar el día, reabrir, el
POST a mano) se prueban contra el ensayo en test_candado_de_firma.py.

Contra qué se desmiente: la hoja 26-12-14-S01, firmada el 15-dic con 5 «?» y 0 correcciones (W30): una casilla «?»
no se puede cerrar con «Revisé la foto», y una vez cerrada con «No se puede saber» deja de contar para firmar.
"""
import os
import sys

sys.path.insert(0, os.environ.get("AVICOLA_APP", "/opt/avicola/app"))
os.environ.setdefault("AVICOLA_DB_DSN", "postgresql://nadie@127.0.0.1:9/ninguna")

import marcas  # noqa: E402
import main  # noqa: E402

CAT = marcas.catalogo_de([])
# Las mismas que siembra esquema/sql_f22.sql
CAUSAS = {c["clave"]: c for c in marcas.causas_de([
    {"clave": "revisada", "nombre": "Revisé la foto: así dice", "aplica_a": "lectura", "orden": 10},
    {"clave": "maquina", "nombre": "La foto dice otra cosa (lo leyó mal la máquina)", "aplica_a": "lectura papel",
     "al_corregir": True, "orden": 20},
    {"clave": "granja", "nombre": "Así lo escribió la granja", "aplica_a": "papel", "orden": 30},
    {"clave": "explicacion", "nombre": "Está bien, hay explicación", "aplica_a": "papel rango", "exige_nota": True,
     "orden": 40},
    {"clave": "no_se_sabe", "nombre": "No se puede saber", "aplica_a": "lectura papel rango", "exige_nota": True,
     "sirve_ilegible": True, "orden": 50},
    {"clave": "vieja", "nombre": "Ya no se usa", "aplica_a": "papel", "activa": False, "orden": 60},
])}


def test_la_causa_tiene_que_servir_para_ese_color():
    assert marcas.error_de_causa(CAUSAS["granja"], {"papel"}, False, "") is None
    assert "no sirve" in marcas.error_de_causa(CAUSAS["granja"], {"lectura"}, False, "")
    # control: la misma marca de lectura sí se cierra con la causa de lectura
    assert marcas.error_de_causa(CAUSAS["revisada"], {"lectura"}, False, "") is None


def test_una_casilla_ilegible_solo_se_cierra_con_no_se_puede_saber_y_su_nota():
    assert "«?»" in marcas.error_de_causa(CAUSAS["revisada"], {"lectura"}, True, "")
    assert "pide escribir" in marcas.error_de_causa(CAUSAS["no_se_sabe"], {"lectura"}, True, "")
    assert marcas.error_de_causa(CAUSAS["no_se_sabe"], {"lectura"}, True, "la foto está cortada") is None


def test_la_que_pide_nota_no_pasa_sin_nota():
    assert "pide escribir" in marcas.error_de_causa(CAUSAS["explicacion"], {"papel"}, False, "  ")
    assert marcas.error_de_causa(CAUSAS["explicacion"], {"papel"}, False, "traspaso de 200 a la caseta 7") is None


def test_sin_causa_o_sin_marcas_no_se_cierra_nada():
    assert "no existe" in marcas.error_de_causa(None, {"papel"}, False, "x")
    assert "ninguna marca" in marcas.error_de_causa(CAUSAS["granja"], set(), False, "")


def test_las_inactivas_no_se_ofrecen():
    assert "vieja" not in CAUSAS
    assert [c["clave"] for c in CAUSAS.values()] == ["revisada", "maquina", "granja", "explicacion", "no_se_sabe"]


def test_el_boton_apagado_dice_cuantas_y_de_que_color():
    t = marcas.texto_faltan({"lectura": 2, "papel": 1, "rango": 4, "gris": 3}, CAT)
    assert t == "faltan 3: 2 lectura dudosa, 1 no cuadra", t
    assert marcas.texto_faltan({"lectura": 0, "papel": 0, "rango": 9}, CAT) == ""


def test_la_huella_es_la_misma_para_las_mismas_cifras_y_cambia_con_una_sola():
    a = {"produccion": [{"fila": "1", "etiqueta": "1", "bueno_cajas": "41"}], "alimento": []}
    b = {"alimento": [], "produccion": [{"bueno_cajas": "41", "etiqueta": "1", "fila": "1"}]}
    assert marcas.huella(a) == marcas.huella(b)
    c = {"produccion": [{"fila": "1", "etiqueta": "1", "bueno_cajas": "42"}], "alimento": []}
    assert marcas.huella(a) != marcas.huella(c)
    assert len(marcas.huella(a)) == 64


def _bloques_con_ilegible():
    cols_ali = main.BLOQUES["alimento"]["cols"]
    fila = {"fila": 4, "etiqueta": "4"}
    fila.update({c[0]: None for c in cols_ali})
    fila["consumo"] = "?"
    bloques = {}
    for clave, b in main.BLOQUES.items():
        bloques[clave] = {**b, "clave": clave, "filas": [fila] if clave == "alimento" else []}
    return bloques


def test_la_casilla_ilegible_cerrada_ya_no_cuenta_para_firmar():
    bloques = _bloques_con_ilegible()
    abierta = main._dudas(bloques, [], {}, "", cat=CAT, origenes={})
    assert abierta["faltan"] == 1 and abierta["cuenta"]["lectura"] == 1
    cerrada = {"validacion_id": 9, "regla": "?", "nivel": "warn", "resuelta": True, "bloque": "alimento",
               "fila_etiqueta": "4", "campo": "consumo", "mensaje": "Celda ilegible", "entidad": None,
               "valor_esperado": None, "valor_hallado": None}
    d = main._dudas(bloques, [cerrada], {}, "", cat=CAT, origenes={})
    assert d["faltan"] == 0, d["cuenta"]
    # control: cerrar la casilla de OTRA caseta no cierra ésta
    otra = {**cerrada, "fila_etiqueta": "5"}
    assert main._dudas(bloques, [otra], {}, "", cat=CAT, origenes={})["faltan"] == 1


class _Cx:
    """Una conexión de mentira: devuelve las filas que se le dan, sea cual sea la consulta."""
    def __init__(self, filas):
        self.filas = filas

    def execute(self, *a, **k):
        return self

    def fetchall(self):
        return self.filas


def _motor(filas):
    import validador
    m = validador.Motor.__new__(validador.Motor)
    m.cx, m.por_caja, m.por_extra, m.resultados = _Cx(filas), 360, 240, []
    m.reglas = {c: {"codigo": c, "nivel": "error" if c == "V2" else "warn", "parametros": {}}
                for c in ("V2", "V3")}
    return m


def test_la_cuenta_va_en_esperado_y_el_papel_en_hallado():
    """
    El globito dice «La cuenta da {esperado}; el papel dice {hallado}» y calcula «sobran / faltan» con
    hallado − esperado. V2 y V3 guardaban al revés: en la caseta 4 del 14-dic el papel dice 83.58 % y la
    cuenta da 82.98 %, y el globito decía «la cuenta da 83.58».
    """
    m = _motor([{"e": "4", "d": 83.58, "c": 82.98}])
    m.v3_pct_declarado(1)
    v3 = [r for r in m.resultados if r["regla"] == "V3" and r["nivel"] != "ok"][0]
    assert (v3["valor_esperado"], v3["valor_hallado"]) == ("82.98", "83.58"), v3

    vacia = {f"{t}_{x}": None for t in [*__import__("validador").TIPOS, "total"] for x in ("cajas", "restos")}
    # la hoja del 14-dic: las casetas suman 1,440 rotos y el TOTAL escrito dice «3+160» = 1,240
    casetas = [{**vacia, "etiqueta_caseta": str(i), "roto1_restos": r}
               for i, r in enumerate(("270", "300", "248", "176", "350", "96"), 1)]
    total = {**vacia, "etiqueta_caseta": "TOTAL", "roto1_restos": "3+160"}
    m = _motor(casetas + [total])
    m.v2_suma_contra_total(1)
    v2 = [r for r in m.resultados if r["regla"] == "V2" and r["nivel"] == "error"][0]
    assert (v2["valor_esperado"], v2["valor_hallado"]) == ("1440", "1240"), v2
    assert marcas.diferencia(v2["valor_esperado"], v2["valor_hallado"])["texto"] == "faltan 200"
