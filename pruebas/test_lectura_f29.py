"""
F29 (30-dic-2026) — «a+b» en las piezas sueltas: la a es cajas sólo si es menor que el parámetro.

Contra qué se desmiente, anterior y ajeno a este cambio:
  * la regla de agosto, confirmada en S03 y S04: «3+67» = 3 cajas y 67 piezas (cabecera del normalizador);
  * el Excel de Control de Producción: con la a de 10 o más, coincide con «a más b piezas» en 116 de 151 casetas y
    con «a cajas más b» en ninguna (_AGENT/conocimiento/lectura-vs-excel-2026-12-30.md);
  * una sola cuenta: el validador no puede contar distinto que el normalizador (había dos copias).

Sin base y sin gastar. Corre contra AVICOLA_APP (el ensayo) si se da; si no, contra /opt/avicola/app.
"""
import os
import sys

import pytest

sys.path.insert(0, os.environ.get("AVICOLA_APP", "/opt/avicola/app"))

import normalizador  # noqa: E402
import validador  # noqa: E402
from normalizador import a_piezas  # noqa: E402

CAJA, EXTRA = 360, 240


@pytest.fixture
def umbral():
    """Pone el umbral y lo regresa como estaba al terminar."""
    antes = normalizador.MAS_CAJAS_MENOR_QUE["valor"]

    def poner(v):
        normalizador.MAS_CAJAS_MENOR_QUE["valor"] = v
    yield poner
    normalizador.MAS_CAJAS_MENOR_QUE["valor"] = antes


def test_sin_umbral_la_a_es_cajas_como_siempre(umbral):
    umbral(None)
    assert a_piezas(None, "3+67", CAJA) == 3 * CAJA + 67, "«3+67» = 3 cajas y 67 piezas (S03 y S04, agosto)"
    assert a_piezas(None, "310+108", CAJA) == 310 * CAJA + 108, "sin parámetro, la cuenta de antes"


def test_con_umbral_la_a_grande_son_piezas_y_la_chica_cajas(umbral):
    umbral(10)
    assert a_piezas(None, "3+67", CAJA) == 3 * CAJA + 67, "la a chica sigue siendo cajas"
    assert a_piezas(None, "9+5", CAJA) == 9 * CAJA + 5
    assert a_piezas(None, "10+5", CAJA) == 15, "«menor que 10»: el 10 ya son piezas"
    assert a_piezas(None, "310+108", CAJA) == 418, "310 cajas de un tipo en una caseta no existen: son 310 piezas"
    assert a_piezas("2", "300+120", CAJA) == 2 * CAJA + 420, "las cajas de su columna se suman igual"
    assert a_piezas(None, "3+10", EXTRA) == 3 * EXTRA + 10, "la caja de EXTRA es de 240"


def test_lo_ilegible_sigue_siendo_no_se_sabe(umbral):
    umbral(10)
    assert a_piezas(None, "?+5", CAJA) is None
    assert a_piezas(None, "12+?", CAJA) is None


def test_el_validador_cuenta_igual_que_el_normalizador(umbral):
    for v in (None, 10):
        umbral(v)
        for cajas, restos in ((None, "310+108"), ("4", "3+67"), (None, "10+5"), ("=", "="), ("?", None)):
            assert validador._pz(cajas, restos, CAJA) == a_piezas(cajas, restos, CAJA), \
                f"umbral {v}: el validador contó «{cajas}|{restos}» distinto que el normalizador"


class _Cx:
    def __init__(self, umbral, marcas="- -- — – _ ="):
        self.v = {"lectura.marcas_nada": marcas, "lectura.mas_a_es_cajas_si_menor_que": umbral}
        self._ultima = None

    def execute(self, sql, params=None):
        assert "app.configuracion" in sql, sql
        self._ultima = (params or (None,))[0]
        return self

    def fetchone(self):
        v = self.v.get(self._ultima)
        return None if v is None else {"v": v}


@pytest.mark.parametrize("valor, esperado", [("10", 10), (" 25 ", 25), ("", None), ("abc", None), ("0", None),
                                              ("-3", None), (None, None)])
def test_el_parametro_manda_y_un_valor_raro_deja_la_cuenta_de_antes(valor, esperado):
    antes = normalizador.MAS_CAJAS_MENOR_QUE["valor"]
    try:
        assert normalizador.cargar_notacion(_Cx(valor)) == esperado
        assert normalizador.MAS_CAJAS_MENOR_QUE["valor"] == esperado
    finally:
        normalizador.MAS_CAJAS_MENOR_QUE["valor"] = antes
        normalizador.cargar_marcas_nada(_Cx(None))


def test_el_normalizador_y_el_validador_cargan_el_umbral():
    import inspect
    assert "cargar_notacion(cx)" in inspect.getsource(normalizador.normalizar), \
        "normalizar() no carga el umbral: leería «a+b» con lo que hubiera quedado en memoria"
    assert "cargar_notacion(cx)" in inspect.getsource(validador.Motor.__init__), "el validador no carga el umbral"
