"""
«Patrones a revisar» de punta a punta en la copia de ensayo (plan de alertas, fase 4, 21-dic-2026).

SÓLO CONTRA EL ENSAYO: baja la postura de una parvada diez días, infla la mortalidad de otra tres días, mide, enciende
una sección y deja constancia. Al terminar regresa las cifras. Si el DSN no es una base «_ensayo», se salta entero.

    set -a; . $D/ensayo.env; . $D/tokens.env; set +a
    export AVICOLA_APP=/opt/avicola-ensayo/app AVICOLA_ENSAYO_BASE=http://127.0.0.1:8079
    /opt/avicola/venv/bin/python -m pytest -q -p no:cacheprovider pruebas/test_patrones_ensayo.py

Contra qué se desmiente: los datos reales copiados de producción. Antes del sabotaje la parvada elegida no tiene el
patrón; después de bajarle la postura sí; al regresar sus cifras, deja de estar vigente. Las pruebas corren en orden.
"""
import os
import re
import sys
from datetime import timedelta
from urllib.parse import unquote

import pytest

DSN = os.environ.get("AVICOLA_DB_DSN", "")
if "_ensayo" not in DSN.rsplit("/", 1)[-1]:
    pytest.skip("test_patrones_ensayo sólo corre contra la base de ensayo", allow_module_level=True)

sys.path.insert(0, os.environ.get("AVICOLA_APP", "/opt/avicola-ensayo/app"))

import httpx  # noqa: E402
import psycopg  # noqa: E402
from psycopg.rows import dict_row  # noqa: E402

import patrones  # noqa: E402

BASE = os.environ.get("AVICOLA_ENSAYO_BASE", "http://127.0.0.1:8079")
TOK = {"oper": os.environ["OPER"], "cons": os.environ["CONS"], "root": os.environ["ROOT"]}
E = {}               # lo que una prueba deja a la siguiente


def db():
    return psycopg.connect(DSN, autocommit=True, row_factory=dict_row)


def pide(perfil, metodo, ruta, data=None):
    cookies = {"alze_sesion": TOK[perfil]} if perfil else {}
    with httpx.Client(base_url=BASE, cookies=cookies, timeout=120) as c:
        return c.request(metodo, ruta, data=data, follow_redirects=False)


def destino(r):
    return unquote(r.headers.get("location", ""))


def periodo():
    with db() as cx:
        hasta = cx.execute("SELECT max(fecha) f FROM alze.fact_produccion WHERE vigente").fetchone()["f"]
    return hasta - timedelta(days=55), hasta


def reglas():
    with db() as cx:
        return {r["codigo"]: r for r in cx.execute("SELECT * FROM app.patron_regla").fetchall()}


def medir():
    desde, hasta = periodo()
    with db() as cx:
        return patrones.medir(cx, por="prueba", desde=desde, hasta=hasta)


def vigentes(codigo, unidad, etiqueta):
    with db() as cx:
        return cx.execute("""SELECT * FROM app.patron_hallazgo WHERE codigo=%s AND unidad_id=%s AND vigente
                             AND split_part(clave, '|', 1)=%s ORDER BY hasta DESC""",
                          (codigo, unidad, etiqueta)).fetchall()


def abiertos():
    with db() as cx:
        return cx.execute("""SELECT count(*) n FROM app.patron_hallazgo h JOIN app.patron_seccion s
                             ON s.unidad_id=h.unidad_id AND s.codigo=h.codigo AND s.encendida
                             WHERE h.vigente AND h.revisado_en IS NULL""").fetchone()["n"]


def ultimas(tabla, campo, unidad, etiqueta, n):
    """Las últimas n hojas de una parvada en el periodo: parvada_id, fecha, valor y aves de ese día."""
    desde, hasta = periodo()
    with db() as cx:
        return cx.execute(f"""
            SELECT x.parvada_id, x.fecha, x.{campo} v, e.ex_inicial aves
              FROM alze.{tabla} x
              JOIN alze.parvada pa ON pa.parvada_id = x.parvada_id JOIN alze.dim_caseta c ON c.caseta_id = pa.caseta_id
              LEFT JOIN alze.fact_existencia e ON e.parvada_id = x.parvada_id AND e.fecha = x.fecha AND e.vigente
             WHERE x.vigente AND c.unidad_id=%s AND coalesce(nullif(pa.etiqueta_reporte,''), c.caseta)=%s
               AND x.fecha BETWEEN %s AND %s AND x.{campo} IS NOT NULL
             ORDER BY x.fecha DESC LIMIT %s""", (unidad, etiqueta, desde, hasta, n)).fetchall()[::-1]


def elegir(codigo, campo, minimo_filas):
    """Una parvada con historia suficiente y SIN el patrón en el periodo: así el aviso sólo puede venir del sabotaje."""
    desde, hasta = periodo()
    with db() as cx:
        datos = patrones.cargar(cx, desde, hasta)
    lista = datos["filas"] if codigo == "P02" else datos["mortalidad"]
    hechos = patrones.evaluar(datos, {codigo: reglas()[codigo]}, desde, hasta)
    con_patron = {(h["unidad_id"], h["clave"].split("|")[0]) for h in hechos}
    cuenta = {}
    for f in lista:
        if f.get(campo) is not None and f["fecha"] >= hasta - timedelta(days=minimo_filas + 6):
            cuenta[(f["unidad_id"], f["caseta"])] = cuenta.get((f["unidad_id"], f["caseta"]), 0) + 1
    usadas = {E.get("p02"), E.get("p03")}
    for k in sorted(cuenta):
        if cuenta[k] >= minimo_filas and k not in con_patron and k not in usadas:
            return k
    pytest.fail(f"no hay parvada sin {codigo} con {minimo_filas} hojas recientes para sabotear")


# ------------------------------------------------------------------ quién entra
RUTAS = [("GET", "/patrones"), ("POST", "/patrones/medir"), ("POST", "/patrones/configurar"),
         ("POST", "/patrones/1/constancia")]


@pytest.mark.parametrize("perfil", ["oper", "cons"])
@pytest.mark.parametrize("metodo,ruta", RUTAS)
def test_quien_coteja_no_entra_ni_escribiendo_la_direccion(perfil, metodo, ruta):
    r = pide(perfil, metodo, ruta, data={"constancia": "sin_hallazgos"} if metodo == "POST" else None)
    assert r.status_code == 403, f"{perfil} {metodo} {ruta} → {r.status_code}"


def test_sin_sesion_lo_manda_a_entrar():
    r = pide(None, "GET", "/patrones")
    assert r.status_code == 303 and destino(r).endswith("/entrar")


def test_el_menu_de_quien_coteja_no_lo_ofrece_y_el_de_root_si():
    _, hasta = periodo()
    r = pide("oper", "GET", f"/dia/{hasta.isoformat()}")
    assert r.status_code == 200 and "Patrones a revisar" not in r.text and 'class="numerito"' not in r.text
    r = pide("root", "GET", "/patrones")
    assert r.status_code == 200 and "Patrones a revisar" in r.text


def test_todo_nace_apagado():
    with db() as cx:
        n = cx.execute("SELECT count(*) n FROM app.patron_seccion WHERE encendida").fetchone()["n"]
    assert n == 0
    assert 'class="numerito"' not in pide("root", "GET", "/patrones").text


# ------------------------------------------------------------------ la serie falsa grita
def test_bajar_la_postura_poco_a_poco_lo_detecta():
    un, cas = elegir("P02", "piezas", 24)
    E["p02"] = (un, cas)
    assert vigentes("P02", un, cas) == [] or all(h["hasta"] < periodo()[1] - timedelta(days=9)
                                                 for h in vigentes("P02", un, cas))
    filas = ultimas("fact_produccion", "piezas_total", un, cas, 10)
    assert len(filas) == 10 and all(f["aves"] for f in filas)
    E["p02_orig"] = filas
    with db() as cx:
        for k, f in enumerate(filas, start=1):          # 2 puntos de postura menos cada día, diez días
            cx.execute("UPDATE alze.fact_produccion SET piezas_total=%s WHERE parvada_id=%s AND fecha=%s AND vigente",
                       (max(0, f["v"] - round(f["aves"] * 0.02 * k)), f["parvada_id"], f["fecha"]))
    medir()
    hs = vigentes("P02", un, cas)
    assert hs and hs[0]["hasta"] == filas[-1]["fecha"], f"la postura saboteada de {un} {cas} no sonó"
    assert hs[0]["magnitud"] > 0 and filas[-1]["fecha"].isoformat() in [s[0] for s in hs[0]["serie"]]
    E["h02"] = hs[0]["hallazgo_id"]


def test_inflar_la_mortalidad_tres_dias_lo_detecta():
    un, cas = elegir("P03", "mortalidad", 20)
    E["p03"] = (un, cas)
    filas = ultimas("fact_existencia", "mortalidad", un, cas, 5)
    assert len(filas) == 5
    E["p03_orig"] = filas
    tope = max(f["v"] for f in ultimas("fact_existencia", "mortalidad", un, cas, 60))
    with db() as cx:
        for f in (filas[0], filas[2], filas[4]):        # tres días de una semana, muy por encima de su máximo
            cx.execute("UPDATE alze.fact_existencia SET mortalidad=%s WHERE parvada_id=%s AND fecha=%s AND vigente",
                       (f["v"] + max(40, 2 * tope), f["parvada_id"], f["fecha"]))
    medir()
    hs = vigentes("P03", un, cas)
    assert hs and hs[0]["hasta"] == filas[4]["fecha"], f"la mortalidad inflada de {un} {cas} no sonó"


# ------------------------------------------------------------------ medir, encender, constancia
def test_medir_desde_la_pantalla_deja_constancia_en_la_bitacora():
    with db() as cx:
        antes = cx.execute("SELECT (SELECT count(*) FROM app.patron_medicion) m, (SELECT count(*) FROM app.auditoria "
                           "WHERE accion='patrones_medir') a").fetchone()
    r = pide("root", "POST", "/patrones/medir")
    assert r.status_code == 303 and "Medido del" in destino(r), destino(r)
    with db() as cx:
        despues = cx.execute("SELECT (SELECT count(*) FROM app.patron_medicion) m, (SELECT count(*) FROM "
                             "app.auditoria WHERE accion='patrones_medir') a").fetchone()
    assert despues["m"] == antes["m"] + 1 and despues["a"] == antes["a"] + 1


def test_el_umbral_invalido_no_guarda_nada():
    prm = reglas()["P02"]["parametros"]
    r = pide("root", "POST", "/patrones/configurar", data={"p|P02|dias": "-3"})
    assert r.status_code == 303 and "No se guardó nada" in destino(r)
    assert reglas()["P02"]["parametros"] == prm


def test_encender_la_seccion_pone_el_numero_en_el_menu_de_root():
    medir()                                     # la medición de la pantalla usa «hasta ayer»; aquí, el periodo fijo
    un, cas = E["p02"]
    r = pide("root", "POST", "/patrones/configurar", data={f"s|{un}|P02": "on"})
    assert r.status_code == 303 and "1 encendido" in destino(r), destino(r)
    n = abiertos()
    assert n >= 1
    t = pide("root", "GET", "/patrones").text
    m = re.search(r'class="numerito" title="(\d+) patr', t)
    assert m and int(m.group(1)) == n
    assert "por debajo de su propia mediana" in t and f"caseta {cas}" in t
    assert 'class="numerito"' not in pide("oper", "GET", f"/dia/{periodo()[1].isoformat()}").text
    with db() as cx:
        a = cx.execute("SELECT despues FROM app.auditoria WHERE accion='patrones_configurar' "
                       "ORDER BY auditoria_id DESC LIMIT 1").fetchone()
    assert f"{un}|P02" in a["despues"]["encendidas"]


def test_constancia_con_hallazgo_exige_nota():
    r = pide("root", "POST", f"/patrones/{E['h02']}/constancia", data={"constancia": "hallazgo", "nota": " "})
    assert r.status_code == 303 and "escribe qué se encontró" in destino(r)
    with db() as cx:
        assert cx.execute("SELECT revisado_en FROM app.patron_hallazgo WHERE hallazgo_id=%s",
                          (E["h02"],)).fetchone()["revisado_en"] is None


def test_constancia_sin_hallazgos_baja_el_numero_y_queda_en_la_bitacora():
    n = abiertos()
    r = pide("root", "POST", f"/patrones/{E['h02']}/constancia",
             data={"constancia": "sin_hallazgos", "nota": "Conteo en sitio el 22-dic coincide con la hoja."})
    assert r.status_code == 303 and "Constancia guardada" in destino(r)
    assert abiertos() == n - 1
    with db() as cx:
        h = cx.execute("SELECT * FROM app.patron_hallazgo WHERE hallazgo_id=%s", (E["h02"],)).fetchone()
        a = cx.execute("SELECT count(*) n FROM app.auditoria WHERE accion='patron_constancia' AND llave=%s",
                       (str(E["h02"]),)).fetchone()["n"]
    assert h["revisado_por"] == "victor" and h["constancia"] == "sin_hallazgos" and h["hasta_revisado"] == h["hasta"]
    assert a == 1


def test_lo_revisado_no_vuelve_si_no_crece_y_vuelve_si_crece():
    medir()
    with db() as cx:
        assert cx.execute("SELECT revisado_en FROM app.patron_hallazgo WHERE hallazgo_id=%s",
                          (E["h02"],)).fetchone()["revisado_en"] is not None
        # como si la constancia se hubiera dado cuando la racha era un día más corta
        cx.execute("UPDATE app.patron_hallazgo SET hasta_revisado = hasta - 1 WHERE hallazgo_id=%s", (E["h02"],))
    medir()
    with db() as cx:
        assert cx.execute("SELECT revisado_en FROM app.patron_hallazgo WHERE hallazgo_id=%s",
                          (E["h02"],)).fetchone()["revisado_en"] is None


def test_al_regresar_las_cifras_el_patron_deja_de_estar_vigente():
    with db() as cx:
        for f in E.get("p02_orig", []):
            cx.execute("UPDATE alze.fact_produccion SET piezas_total=%s WHERE parvada_id=%s AND fecha=%s AND vigente",
                       (f["v"], f["parvada_id"], f["fecha"]))
        for f in E.get("p03_orig", []):
            cx.execute("UPDATE alze.fact_existencia SET mortalidad=%s WHERE parvada_id=%s AND fecha=%s AND vigente",
                       (f["v"], f["parvada_id"], f["fecha"]))
    medir()
    un, cas = E["p02"]
    assert all(h["hasta"] < E["p02_orig"][0]["fecha"] for h in vigentes("P02", un, cas))
    pide("root", "POST", "/patrones/configurar", data={})        # todo apagado otra vez
    assert abiertos() == 0
