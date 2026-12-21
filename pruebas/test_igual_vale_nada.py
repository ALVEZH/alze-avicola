"""
«=» vale «nada» en las casillas de cantidad (TODO W29, 20-dic-2026).

La Sección 1 escribe «=» donde no hubo piezas sueltas. El sistema no conocía el signo: lo tomaba por ilegible y
dejaba vacío el huevo bueno de toda la caseta. Hoja 26-12-14-S01: 41 cajas y «=» en la caseta 1, 50 cajas y «=» en
la 5; 32,760 piezas fuera. La propia hoja lo confirma: en 20 columnas el TOTAL del papel cuadra con «=» = 0 y en
ninguna con «=» = «igual que arriba» (`_AGENT/entregas/2026-12-20-igual-vale-nada/evidencia/medir_igual_antes.out`).

No toca ninguna base: el parámetro se prueba con una conexión de mentira. AVICOLA_APP dice qué código se prueba
(por omisión el de producción; en el ensayo, /opt/avicola-ensayo/app).
"""
import os
import sys

sys.path.insert(0, os.environ.get("AVICOLA_APP", "/opt/avicola/app"))

import normalizador  # noqa: E402
import validador  # noqa: E402
from normalizador import a_decimal, a_entero, a_piezas  # noqa: E402

CAJA = 360


class _CxDeMentira:
    """Contesta la consulta del parámetro como lo haría app.configuracion."""

    def __init__(self, valor):
        self.valor = valor

    def execute(self, sql, params=None):
        assert "app.configuracion" in sql and params == ("lectura.marcas_nada",), (sql, params)
        return self

    def fetchone(self):
        return None if self.valor is None else {"v": self.valor}


def test_hoja_del_14_casetas_1_y_5_dan_su_huevo_bueno():
    assert a_piezas("41", "=", CAJA) == 14_760, "caseta 1: 41 cajas y «=» en sueltas"
    assert a_piezas("50", "=", CAJA) == 18_000, "caseta 5: 50 cajas y «=» en sueltas"


def test_el_validador_suma_igual_y_no_trae_su_propia_lista():
    assert validador._pz("41", "=", CAJA) == 14_760
    assert not hasattr(validador, "_RAYAS"), "el validador volvió a traer su propia lista"
    assert validador.RAYAS is normalizador.RAYAS, "el validador no usa la lista del normalizador"


def test_las_rayas_de_siempre_siguen_valiendo_nada():
    for marca in ["-", "--", "—", "–", "_"]:
        assert a_piezas("3", marca, CAJA) == 1_080, marca
        assert validador._pz("3", marca, CAJA) == 1_080, marca


def test_lo_ilegible_sigue_siendo_no_se_sabe():
    assert a_piezas("41", "?", CAJA) is None
    assert validador._pz("41", "?", CAJA) is None


def test_un_numero_suelto_con_igual_queda_vacio_como_antes():
    # existencia, alimento y envases: «=» ya daba vacío (no es número); ahora lo da la lista. No cambia nada.
    assert a_entero("=") is None
    assert a_decimal("=") is None


def test_el_parametro_manda():
    from normalizador import cargar_marcas_nada
    try:
        cargar_marcas_nada(_CxDeMentira("- _"))          # Control de Producción quita «=» en Configuración
        assert a_piezas("41", "=", CAJA) is None
        assert validador._pz("41", "=", CAJA) is None
        assert a_piezas("41", "_", CAJA) == 14_760
    finally:
        cargar_marcas_nada(_CxDeMentira(None))           # sin fila: la lista por omisión
    assert a_piezas("41", "=", CAJA) == 14_760


def test_el_parametro_vacio_no_deja_sin_rayas():
    from normalizador import cargar_marcas_nada
    try:
        cargar_marcas_nada(_CxDeMentira("   "))
        assert a_piezas("3", "-", CAJA) == 1_080
        assert a_piezas("41", "=", CAJA) == 14_760
    finally:
        cargar_marcas_nada(_CxDeMentira(None))
