"""
Las diez reglas de «Patrones a revisar», con series armadas a mano (plan de alertas, fase 4, 21-dic-2026).

No toca la base ni el sitio: cada regla es una función pura. Por cada regla, un caso que debe sonar y uno parecido que
no debe sonar; así se sabe que suena por la razón que dice, no por cualquier cosa.

    python -m pytest -q -p no:cacheprovider pruebas/test_patrones_reglas.py

Contra qué se desmiente: las series de aquí, hechas a propósito (una caseta que pierde postura poco a poco, una
mortalidad inflada tres días, la misma cifra copiada). Que la regla grite con el dato falso es lo que la hace control
(skill de control interno, §6.5).
"""
import os
import sys
from datetime import date, timedelta

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.environ.get("AVICOLA_APP") or os.path.join(AQUI, "..", "app"))

import patrones as P  # noqa: E402

D0 = date(2026, 11, 1)
PALABRAS_PROHIBIDAS = ("fraude", "robo", "robó", "robar", "sospech", "culpa", "mentir", "miente")
TEXTOS = []          # cada texto que sonó, para revisar el vocabulario al final


def dia(n):
    return D0 + timedelta(days=n)


def sonaron(hechos, codigo):
    hs = [h for h in hechos if h["codigo"] == codigo]
    TEXTOS.extend(h["texto"] for h in hs)
    return hs


def postura(valores, caseta="1", unidad="S01", aves=1000):
    return [{"unidad_id": unidad, "caseta": caseta, "fecha": dia(i), "reporte_id": f"R{i}", "piezas": v,
             "aves": aves, "std_min": None} for i, v in enumerate(valores)]


# ------------------------------------------------------------------ P01 · signo fijo
def _dif(signos):
    return [{"unidad_id": "S02", "fecha": dia(i), "reporte_id": f"R{i}", "dif": s * (3 + i % 4)}
            for i, s in enumerate(signos)]


def test_p01_suena_con_ocho_diferencias_del_mismo_lado():
    hs = sonaron(P.p01_signo(_dif([-1] * 8), {"racha": 8}), "P01")
    assert len(hs) == 1 and hs[0]["valor"] == 8 and hs[0]["clave"].startswith("-|")
    assert "por debajo" in hs[0]["texto"]


def test_p01_callada_con_siete_o_con_signos_alternados():
    assert P.p01_signo(_dif([-1] * 7), {"racha": 8}) == []
    assert P.p01_signo(_dif([1, -1] * 8), {"racha": 8}) == []


# ------------------------------------------------------------------ P02 · postura debajo de su historia
def test_p02_suena_cuando_una_caseta_pierde_postura_poco_a_poco():
    base = [900, 905, 898, 902, 901, 899, 903, 900, 897, 904, 900, 902, 899, 901]
    sabotaje = [900 - 20 * k for k in range(1, 11)]            # 2 puntos menos cada día, diez días
    hs = sonaron(P.p02_postura(postura(base + sabotaje), {"dias": 5, "caida_puntos": 3, "ventana": 14}), "P02")
    assert len(hs) == 1
    h = hs[0]
    assert h["hasta"] == dia(len(base) + 9) and h["magnitud"] > 0
    assert "por debajo de su propia mediana" in h["texto"]


def test_p02_callada_con_caida_chica_o_con_pocos_dias():
    base = [900] * 14
    assert P.p02_postura(postura(base + [880] * 8), {"dias": 5, "caida_puntos": 3, "ventana": 14}) == []  # 2 pts
    assert P.p02_postura(postura(base + [850] * 4 + [900]), {"dias": 5, "caida_puntos": 3, "ventana": 14}) == []


def test_p02_sin_historia_no_juzga():
    assert P.p02_postura(postura([900, 900, 900, 500, 500, 500, 500, 500]),
                         {"dias": 5, "caida_puntos": 3, "ventana": 14}) == []


# ------------------------------------------------------------------ P03 · mortalidad arriba de su banda
def _mort(valores, caseta="2"):
    return [{"unidad_id": "S03", "caseta": caseta, "fecha": dia(i), "reporte_id": f"R{i}", "mortalidad": v}
            for i, v in enumerate(valores)]


PRM3 = {"ventana": 28, "k": 3, "minimo": 3, "dias": 3, "de_ultimos": 7}


def test_p03_suena_con_tres_dias_inflados_en_una_semana():
    base = [1, 2, 1, 0, 2, 1, 1, 2, 0, 1, 1, 2, 1, 1]
    hs = sonaron(P.p03_mortalidad(_mort(base + [12, 1, 14, 2, 15]), PRM3), "P03")
    assert len(hs) == 1 and hs[0]["valor"] == 15 and hs[0]["magnitud"] > 20


def test_p03_callada_con_un_dia_malo_suelto():
    base = [1, 2, 1, 0, 2, 1, 1, 2, 0, 1, 1, 2, 1, 1]
    assert P.p03_mortalidad(_mort(base + [14, 1, 2, 1, 1, 1, 1, 12, 1]), PRM3) == []


# ------------------------------------------------------------------ P04 · alimento por ave
def _alim(kgs):
    return [{"unidad_id": "S04", "caseta": "1", "fecha": dia(i), "reporte_id": f"R{i}", "consumo_kg": k,
             "aves": 1000} for i, k in enumerate(kgs)]


def test_p04_suena_con_tres_dias_de_alimento_inflado():
    hs = sonaron(P.p04_alimento(_alim([110] * 14 + [130, 131, 129]), {"ventana": 14, "pct": 15, "dias": 3}), "P04")
    assert len(hs) == 1 and round(hs[0]["referencia"]) == 110 and hs[0]["magnitud"] > 50


def test_p04_callada_con_dos_dias_o_con_subida_chica():
    assert P.p04_alimento(_alim([110] * 14 + [130, 131, 110]), {"ventana": 14, "pct": 15, "dias": 3}) == []
    assert P.p04_alimento(_alim([110] * 14 + [120] * 5), {"ventana": 14, "pct": 15, "dias": 3}) == []


# ------------------------------------------------------------------ P05 · correcciones de un solo lado
def _corr(lados):
    return [{"unidad_id": "S05", "por": "cuenta1", "fecha": dia(i), "reporte_id": f"R{i}", "lado": l}
            for i, l in enumerate(lados)]


def test_p05_suena_si_casi_todas_las_correcciones_van_al_mismo_lado():
    hs = sonaron(P.p05_correcciones(_corr([1] * 10), {"minimo": 10, "pct": 90}), "P05")
    assert len(hs) == 1 and hs[0]["valor"] == 100 and "menos huevo" in hs[0]["texto"]
    assert "cuenta1" not in hs[0]["texto"]         # el texto no nombra a nadie (skill de control, §7)


def test_p05_callada_si_se_reparten_o_son_pocas():
    assert P.p05_correcciones(_corr([1, -1] * 6), {"minimo": 10, "pct": 90}) == []
    assert P.p05_correcciones(_corr([1] * 9), {"minimo": 10, "pct": 90}) == []
    assert P.p05_correcciones(_corr([None] * 12), {"minimo": 10, "pct": 90}) == []


# ------------------------------------------------------------------ P06 · reaperturas
def test_p06_suena_con_dos_reaperturas_en_el_mes_y_no_con_una_vieja():
    hasta = dia(40)
    dos = [{"unidad_id": "S06", "fecha": dia(30), "reporte_id": "A"}, {"unidad_id": "S06", "fecha": dia(38),
                                                                       "reporte_id": "B"}]
    assert len(sonaron(P.p06_reaperturas(dos, {"minimo": 2, "dias": 30}, hasta), "P06")) == 1
    vieja = [{"unidad_id": "S06", "fecha": dia(1), "reporte_id": "A"}, dos[1]]
    assert P.p06_reaperturas(vieja, {"minimo": 2, "dias": 30}, hasta) == []


# ------------------------------------------------------------------ P07 · días sin hoja
def otras(fechas):
    """La sección en prueba y tres que sí mandaron todos los días: así su hueco es suyo, no del sistema."""
    return {"S08": fechas, **{f"S0{k}": {dia(i) for i in range(20)} for k in range(1, 4)}}


def test_p07_suena_con_tres_dias_seguidos_sin_hoja():
    fechas = {dia(i) for i in range(20)} - {dia(7), dia(8), dia(9)}
    hs = sonaron(P.p07_faltantes(otras(fechas), {"dias_seguidos": 3}, dia(0), dia(19)), "P07")
    assert len(hs) == 1 and hs[0]["desde"] == dia(7) and hs[0]["hasta"] == dia(9)


def test_p07_callada_con_dos_dias_y_no_cuenta_antes_de_la_primera_hoja():
    fechas = {dia(i) for i in range(5, 20)} - {dia(10), dia(11)}
    assert P.p07_faltantes(otras(fechas), {"dias_seguidos": 3}, dia(0), dia(19)) == []


def test_p07_no_cuenta_los_dias_en_que_falto_la_hoja_de_casi_todas():
    """El bot caído no es de la sección: si faltan más de la mitad de las secciones ese día, no cuenta."""
    todas = {f"S0{k}": {dia(i) for i in range(20)} - {dia(12), dia(13), dia(14)} for k in range(1, 5)}
    assert P.p07_faltantes(todas, {"dias_seguidos": 3, "caida_general_pct": 50}, dia(0), dia(19)) == []
    todas["S01"] -= {dia(11)}                                        # S01 además faltó la víspera: 1 día, no 4
    assert P.p07_faltantes(todas, {"dias_seguidos": 3, "caida_general_pct": 50}, dia(0), dia(19)) == []
    sola = {**{f"S0{k}": {dia(i) for i in range(20)} for k in range(2, 5)},
            "S01": {dia(i) for i in range(20)} - {dia(12), dia(13), dia(14)}}
    assert len(P.p07_faltantes(sola, {"dias_seguidos": 3, "caida_general_pct": 50}, dia(0), dia(19))) == 1


def test_p07_cuenta_el_hueco_que_llega_hasta_el_final():
    fechas = {dia(i) for i in range(16)}
    hs = P.p07_faltantes(otras(fechas), {"dias_seguidos": 3}, dia(0), dia(19))
    assert len(hs) == 1 and hs[0]["valor"] == 4


# ------------------------------------------------------------------ P08 · cifras redondas de más
def _restos(valores):
    return [{"unidad_id": "S09", "fecha": dia(i), "reporte_id": f"R{i}", "valor": str(v)}
            for i, v in enumerate(valores)]


def test_p08_suena_si_casi_todo_termina_en_cero_o_cinco():
    hs = sonaron(P.p08_redondeo(_restos([10, 25, 40, 55, 70, 85] * 5 + [3, 7]), {"minimo": 30, "pct": 40}), "P08")
    assert len(hs) == 1 and hs[0]["valor"] > 90
    assert "no que falte producto" in hs[0]["texto"]


def test_p08_callada_con_cifras_contadas_y_no_cuenta_lo_que_no_es_numero():
    assert P.p08_redondeo(_restos(list(range(1, 31))), {"minimo": 30, "pct": 40}) == []     # 6 de 30 = 20 %
    assert P.p08_redondeo(_restos(["?", "", "—"] * 20), {"minimo": 30, "pct": 40}) == []


# ------------------------------------------------------------------ P09 · la misma cifra
def test_p09_suena_con_la_misma_produccion_tres_dias():
    hs = sonaron(P.p09_repeticion(postura([900, 912, 912, 912, 905]), {"dias": 3}), "P09")
    assert len(hs) == 1 and hs[0]["valor"] == 912 and hs[0]["magnitud"] == 3


def test_p09_suena_con_la_misma_produccion_en_dos_casetas_el_mismo_dia():
    filas = postura([900, 911], caseta="1") + postura([877, 911], caseta="2")
    hs = sonaron(P.p09_repeticion(filas, {"dias": 3}), "P09")
    assert len(hs) == 1 and hs[0]["clave"].startswith("copia|")


def test_p09_callada_con_cifras_distintas_y_con_mortalidad_cero_repetida():
    filas = [dict(f, mortalidad=0) for f in postura([900, 901, 902, 903, 904])]
    assert P.p09_repeticion(filas, {"dias": 3}) == []


def test_p09_la_mortalidad_chica_repetida_no_suena_y_la_grande_si():
    chica = [dict(f, mortalidad=2) for f in postura([900, 901, 902, 903])]
    assert P.p09_repeticion(chica, {"dias": 3, "minimo_mortalidad": 5}) == []
    grande = [dict(f, mortalidad=12) for f in postura([900, 901, 902, 903])]
    hs = sonaron(P.p09_repeticion(grande, {"dias": 3, "minimo_mortalidad": 5}), "P09")
    assert len(hs) == 1 and hs[0]["clave"].startswith("mortalidad|") and hs[0]["magnitud"] == 4


def test_p09_hojas_separadas_por_dias_no_son_seguidas():
    filas = postura([912, 912, 912])
    for k, f in enumerate(filas):
        f["fecha"] = dia(5 * k)                                       # una hoja cada 5 días
    assert P.p09_repeticion(filas, {"dias": 3}) == []


# ------------------------------------------------------------------ P10 · marcas concentradas
def test_p10_suena_con_la_seccion_que_tiene_el_triple_de_marcas():
    marcas = {"S01": (10, 10), "S02": (12, 10), "S03": (11, 10), "S04": (40, 10)}
    hs = sonaron(P.p10_concentracion(marcas, {"veces": 2, "minimo_hojas": 10}), "P10")
    assert [h["unidad_id"] for h in hs] == ["S04"]


def test_p10_callada_con_pocas_secciones_o_pocas_hojas():
    assert P.p10_concentracion({"S01": (1, 10), "S04": (40, 10)}, {"veces": 2, "minimo_hojas": 10}) == []
    marcas = {"S01": (10, 10), "S02": (12, 10), "S03": (11, 10), "S04": (40, 5)}
    assert P.p10_concentracion(marcas, {"veces": 2, "minimo_hojas": 10}) == []


# ------------------------------------------------------------------ evaluar y resumen
def _datos():
    return {"filas": postura([900] * 14 + [850] * 6), "mortalidad": [], "diferencias": _dif([-1] * 8),
            "correcciones": [], "reaperturas": [], "hojas": {}, "restos": [], "marcas": {},
            "revisores": {"R3": "ana", "R15": "beto"}}


def test_evaluar_respeta_la_regla_apagada_y_anota_quien_reviso():
    reglas = {"P01": {"parametros": {"racha": 8}, "activa": False},
              "P02": {"parametros": {"dias": 5, "caida_puntos": 3, "ventana": 14}, "activa": True}}
    hs = P.evaluar(_datos(), reglas, dia(0), dia(19))
    assert {h["codigo"] for h in hs} == {"P02"}
    assert hs[0]["revisores"] == ["beto"]


def test_el_resumen_en_sombra_cuenta_por_seccion_y_por_dia():
    reglas = {"P01": {"parametros": {"racha": 8}}, "P02": {"parametros": {"dias": 5, "caida_puntos": 3,
                                                                          "ventana": 14}}}
    hs = P.evaluar(_datos(), reglas, dia(0), dia(19))
    r = P.resumen_sombra(hs, ["S01", "S02"], sorted(reglas), dia(0), dia(19))
    assert r["dias"] == 20 and r["total"] == 2
    assert r["por_seccion"]["S01|P02"] == {"avisos": 1, "por_dia": 0.05}
    assert r["por_seccion"]["S02|P01"]["avisos"] == 1 and r["por_seccion"]["S01|P01"]["avisos"] == 0


def test_ningun_texto_acusa_ni_nombra_a_nadie():
    """Corre al final: revisa cada texto que sonó arriba. Vocabulario fijo y neutro (skill de control, §7)."""
    assert len(TEXTOS) >= 10, "las pruebas de arriba debieron dejar textos"
    for t in TEXTOS:
        bajo = t.lower()
        assert not any(p in bajo for p in PALABRAS_PROHIBIDAS), t
