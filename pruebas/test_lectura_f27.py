"""
F27 (30-dic-2026) — lector claude-opus-5-6 y piezas de la caseta cuando su TOTAL no es la suma de sus tipos.

Contra qué se desmiente, anterior y ajeno a este cambio:
  * el comportamiento de siempre del normalizador: con TOTAL escrito manda el TOTAL, y sin TOTAL con un «?» no se
    sabe (W30, 21-dic-2026, test_igual_vale_nada / test_ilegible);
  * las 292 casillas de TOTAL que se corrigieron con el Excel de Control de Producción (13 y 28-nov-2026): son la
    cifra buena y una regla nueva no las puede pisar;
  * la medición del 30-dic contra ese Excel (_AGENT/conocimiento/lectura-vs-excel-2026-12-30.md).

Sin base y sin gastar: funciones puras, una base falsa para V14 y un cliente falso para el lector. Corre contra el
código de AVICOLA_APP (el del ensayo) si se da; si no, contra /opt/avicola/app.
"""
import os
import sys

import pytest

sys.path.insert(0, os.environ.get("AVICOLA_APP", "/opt/avicola/app"))

import interprete  # noqa: E402
import normalizador  # noqa: E402
import validador  # noqa: E402
from normalizador import piezas_caseta  # noqa: E402

CAJA = 360
# Una caseta como las de S01: 60 cajas y 100 piezas de bueno, algo de roto y manchado, B1 y extra en cero.
TIPOS_OK = {"bueno_piezas": 60 * CAJA + 100, "roto1_piezas": 1 * CAJA + 20, "roto2_piezas": 0,
            "manchado_piezas": 2 * CAJA, "fragil1_piezas": 0, "fragil2_piezas": 0, "yema_piezas": 0,
            "b1_piezas": 0, "extra_piezas": 0}
SUMA = sum(TIPOS_OK.values())            # 63 cajas y 120 piezas
TOTAL_MAL = SUMA + 260                   # la granja (o la lectura del TOTAL) dice 260 piezas más


# ================================================================ normalizador: piezas_caseta
def test_todos_los_tipos_leidos_y_no_cuadra_cuenta_la_suma():
    total, sin = piezas_caseta(TOTAL_MAL, TIPOS_OK, "suma_de_tipos")
    assert total == SUMA, f"Con la regla «suma_de_tipos» debía contar la suma {SUMA:,}; contó {total:,}"
    assert sin == 0, "Si cuenta la suma, todo quedó desglosado: no hay piezas sin desglosar"


def test_con_total_escrito_manda_el_total_como_siempre():
    total, sin = piezas_caseta(TOTAL_MAL, TIPOS_OK, "total_escrito")
    assert (total, sin) == (TOTAL_MAL, 260), "«total_escrito» es el comportamiento de antes del 30-dic"


@pytest.mark.parametrize("regla", ["", "SUMA_DE_TIPOS", "suma", "suma_de_tipos ", None])
def test_un_valor_vacio_o_mal_escrito_deja_el_comportamiento_de_siempre(regla):
    total, _ = piezas_caseta(TOTAL_MAL, TIPOS_OK, regla)
    assert total == TOTAL_MAL, f"Con «{regla}» sólo vale el valor exacto: debía quedar el TOTAL escrito"


def test_con_un_tipo_ilegible_manda_el_total():
    tipos = {**TIPOS_OK, "yema_piezas": None}
    assert piezas_caseta(TOTAL_MAL, tipos, "suma_de_tipos") == (TOTAL_MAL, 0), \
        "Con un «?» la suma es parcial: no puede ganarle al TOTAL escrito"


def test_sin_total_escrito_cuenta_la_suma_y_con_un_ilegible_no_se_sabe():
    assert piezas_caseta(None, TIPOS_OK, "suma_de_tipos") == (SUMA, 0)
    assert piezas_caseta(None, {**TIPOS_OK, "b1_piezas": None}, "suma_de_tipos") == (None, 0), "W30: no se sabe"


def test_un_total_que_corrigio_una_persona_manda_siempre():
    total, sin = piezas_caseta(TOTAL_MAL, TIPOS_OK, "suma_de_tipos", total_corregido=True)
    assert total == TOTAL_MAL, "El TOTAL corregido con el Excel o a mano no lo puede pisar la suma que leyó la máquina"
    assert sin == 260


def test_si_cuadra_no_cambia_nada():
    assert piezas_caseta(SUMA, TIPOS_OK, "suma_de_tipos") == (SUMA, 0)
    assert piezas_caseta(SUMA, TIPOS_OK, "total_escrito") == (SUMA, 0)


# ================================================================ validador: V14
def renglon(etiqueta, fila, total_cajas, total_restos, **tipos):
    r = {"etiqueta_caseta": etiqueta, "fila": fila, "total_cajas": total_cajas, "total_restos": total_restos}
    for t in validador.TIPOS:
        r[f"{t}_cajas"], r[f"{t}_restos"] = tipos.get(t, (None, None))
    return r


# 63 cajas y 120 de tipos; el TOTAL escrito dice 63 y 380 (260 de más)
CASETA_MAL = renglon("1", 1, "63", "380", blanco=("60", "100"), roto1=("1", "20"), manchado=("2", None))
CASETA_BIEN = renglon("2", 2, "63", "120", blanco=("60", "100"), roto1=("1", "20"), manchado=("2", "="))
CASETA_ILEGIBLE = renglon("3", 3, "63", "380", blanco=("60", "100"), yema=("?", None))
CASETA_SIN_TOTAL = renglon("4", 4, None, "380", blanco=("60", "100"))
RENGLON_TOTAL = renglon("TOTAL", 5, "189", "880", blanco=("180", "300"))


def test_tipos_contra_total_compara_solo_lo_que_se_puede_comparar():
    assert validador.tipos_contra_total(CASETA_MAL, CAJA, 240) == (SUMA, TOTAL_MAL)
    assert validador.tipos_contra_total(CASETA_BIEN, CAJA, 240) == (SUMA, SUMA), "«=» en el papel es nada (W29)"
    assert validador.tipos_contra_total(CASETA_ILEGIBLE, CAJA, 240) is None, "Con un «?» no hay qué comparar"
    assert validador.tipos_contra_total(CASETA_SIN_TOTAL, CAJA, 240) is None, "Sin cajas en el TOTAL no hay TOTAL"


class _Resultado:
    def __init__(self, filas):
        self.filas = filas

    def fetchall(self):
        return self.filas

    def fetchone(self):
        return self.filas[0] if self.filas else None


class BaseFalsa:
    """
    Lo único que V14 le pregunta a la base: los parámetros, qué modelo leyó la hoja (F29), las correcciones de la hoja
    y sus renglones.
    """

    def __init__(self, renglones, regla="suma_de_tipos", corregidos=(), lector="claude-opus-5-6",
                 lista="claude-opus-5-6"):
        self.renglones, self.regla, self.corregidos = renglones, regla, corregidos
        self.cfg = {"normalizacion.piezas_si_no_cuadra": regla, "normalizacion.suma_solo_con_lector": lista}
        self.lector = lector

    def execute(self, sql, params=None):
        if "app.configuracion" in sql:
            v = self.cfg.get((params or (None,))[0])
            return _Resultado([] if v is None else [{"v": v}])
        if "alze.interpretacion" in sql:
            return _Resultado([] if self.lector is None else [{"modelo": self.lector}])
        if "alze.correccion" in sql:
            return _Resultado([{"fila": str(f)} for f in self.corregidos])
        if "alze.raw_produccion" in sql:
            return _Resultado(self.renglones)
        raise AssertionError(f"V14 no debía preguntar esto: {sql[:80]}")


def motor(base):
    m = validador.Motor.__new__(validador.Motor)
    m.cx, m.por_caja, m.por_extra, m.resultados = base, CAJA, 240, []
    m.reglas = {"V14": {"codigo": "V14", "nivel": "error", "parametros": {}}}
    return m


def test_v14_marca_la_caseta_que_no_cuadra_en_su_total_y_dice_que_cuenta():
    m = motor(BaseFalsa([CASETA_MAL, CASETA_BIEN, CASETA_ILEGIBLE, CASETA_SIN_TOTAL, RENGLON_TOTAL]))
    m.v14_tipos_contra_total("26-12-30-S99")
    marcas = [r for r in m.resultados if r["nivel"] != "ok"]
    assert len(marcas) == 1, f"Sólo la caseta 1 no cuadra; salieron {len(marcas)}: {marcas}"
    v = marcas[0]
    assert (v["regla"], v["bloque"], v["fila_etiqueta"], v["campo"]) == ("V14", "produccion", "1", "total_cajas")
    assert (v["valor_esperado"], v["valor_hallado"]) == (str(SUMA), str(TOTAL_MAL)), \
        "esperado = lo que da la cuenta (la suma); hallado = lo que dice el papel (el TOTAL)"
    assert "cuenta la suma de los tipos" in v["mensaje"], v["mensaje"]


def test_v14_no_marca_donde_cuenta_el_total_escrito():
    """F29 (31-dic-2026): la marca acompaña a la suma. Antes decía «cuenta el TOTAL escrito» y marcaba igual."""
    m = motor(BaseFalsa([CASETA_MAL], regla="total_escrito"))
    m.v14_tipos_contra_total("26-12-30-S99")
    assert m.resultados == [], f"Con «total_escrito» no hay suma que mirar: {m.resultados}"


@pytest.mark.parametrize("lector, lista", [("claude-opus-5-5", "claude-opus-5-6"), (None, "claude-opus-5-6"),
                                           ("claude-opus-5-6", ""), ("claude-opus-5-6", None)])
def test_v14_y_la_suma_solo_en_las_hojas_del_lector_de_la_lista(lector, lista):
    """F29: la suma sólo gana con el lector que la midió (543 -> 560 con 5.6; 515 -> 503 con 5.5)."""
    base = BaseFalsa([CASETA_MAL], lector=lector, lista=lista)
    assert normalizador.regla_de_la_hoja(base, "x") == "total_escrito", (lector, lista)
    m = motor(base)
    m.v14_tipos_contra_total("x")
    assert m.resultados == [], f"lector {lector}, lista {lista!r}: no debía marcar {m.resultados}"


def test_la_suma_vale_con_el_lector_de_la_lista_aunque_vengan_varios():
    base = BaseFalsa([CASETA_MAL], lector="claude-opus-5-6", lista="claude-fable-5-2 | claude-opus-5-6")
    assert normalizador.regla_de_la_hoja(base, "x") == "suma_de_tipos"


def test_v14_no_marca_un_total_que_corrigio_una_persona():
    m = motor(BaseFalsa([CASETA_MAL, CASETA_BIEN], corregidos=(1,)))
    m.v14_tipos_contra_total("26-12-30-S99")
    assert [r["nivel"] for r in m.resultados] == ["ok"], m.resultados


def test_v14_todo_cuadra_da_ok_y_sin_nada_comparable_no_dice_nada():
    m = motor(BaseFalsa([CASETA_BIEN, RENGLON_TOTAL]))
    m.v14_tipos_contra_total("x")
    assert [r["nivel"] for r in m.resultados] == ["ok"]
    m = motor(BaseFalsa([CASETA_ILEGIBLE, CASETA_SIN_TOTAL]))
    m.v14_tipos_contra_total("x")
    assert m.resultados == [], "Si nada se pudo comparar, decir «todo cuadra» sería falso"


def test_v14_esta_en_la_lista_de_reglas_que_corre_el_motor():
    assert ("V14", "v14_tipos_contra_total") in validador.ORDEN


# ================================================================ lector: claude-opus-5-6
def test_la_respuesta_que_no_se_ajusto_al_esquema_se_vuelve_a_pedir():
    llamadas = []

    def leer():
        llamadas.append(1)
        if len(llamadas) == 1:
            raise RuntimeError("schema_enforcement_failed: la respuesta no se ajustó al esquema; se vuelve a pedir")
        return "lectura"

    assert interprete._con_reintento(leer, espera=0) == ("lectura", None)
    assert len(llamadas) == 2


def test_un_error_que_no_es_temporal_no_se_reintenta():
    llamadas = []

    def leer():
        llamadas.append(1)
        raise RuntimeError("El modelo se negó a leer la foto (refusal).")

    valor, error = interprete._con_reintento(leer, espera=0)
    assert valor is None and "refusal" in error and len(llamadas) == 1


class _Mensaje:
    def __init__(self, stop_reason, texto):
        self.stop_reason = stop_reason
        self.usage = type("U", (), {"input_tokens": 10, "output_tokens": 5})()
        self.content = [type("B", (), {"type": "text", "text": texto})()] if texto else []


class _Flujo:
    def __init__(self, mensaje):
        self.mensaje = mensaje

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def get_final_message(self):
        return self.mensaje


def cliente_falso(stop_reason, texto=None):
    c = interprete.ClienteAnthropic.__new__(interprete.ClienteAnthropic)
    c.modelo, c.esfuerzo, c.max_tokens, c.precios = "claude-opus-5-6", "high", 32000, (4.0, 20.0)
    mensajes = type("M", (), {"stream": lambda self, **kw: _Flujo(_Mensaje(stop_reason, texto))})()
    c.cliente = type("C", (), {"messages": mensajes})()
    return c


def test_el_corte_por_esquema_llega_como_error_con_nombre(monkeypatch):
    monkeypatch.setattr(interprete, "sistema", lambda: "instrucciones")
    with pytest.raises(RuntimeError, match="schema_enforcement_failed"):
        cliente_falso("schema_enforcement_failed").leer(b"\xff\xd8\xff", "lee", {"type": "object"})
    # control positivo: la misma llamada con una respuesta normal sí devuelve la lectura
    lectura, uso = cliente_falso("end_turn", '{"filas": []}').leer(b"\xff\xd8\xff", "lee", {"type": "object"})
    assert lectura == {"filas": []} and uso == {"entrada": 10, "salida": 5}
