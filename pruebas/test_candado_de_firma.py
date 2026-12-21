"""
El candado de la firma, la hoja firmada congelada y la reapertura con rastro (plan de alertas, fase 2, 21-dic-2026).

SÓLO CONTRA EL ENSAYO. Estas pruebas firman, reabren y corrigen la hoja 26-12-14-S01: si el DSN no es una base
«_ensayo», el módulo entero se salta. (La suite de este proyecto habla con producción; ésta no puede.)

    set -a; . $D/ensayo.env; . $D/tokens.env; set +a
    export AVICOLA_APP=/opt/avicola-ensayo/app AVICOLA_ENSAYO_BASE=http://127.0.0.1:8079
    /opt/avicola/venv/bin/python -m pytest -q -p no:cacheprovider pruebas/test_candado_de_firma.py

Contra qué se desmiente: la hoja 26-12-14-S01 tal como está en producción — firmada el 15-dic por Marco con 5 «?»,
0 correcciones y el consumo de las casetas 4 y 5 en 0 kg (W30); y W44, donde volver a normalizarla le cambió el bueno
de la caseta 1 de vacío a 14,760. Las pruebas corren en orden: la hoja empieza firmada y termina firmada.
"""
import os
import sys
from urllib.parse import unquote

import pytest

DSN = os.environ.get("AVICOLA_DB_DSN", "")
if "_ensayo" not in DSN.rsplit("/", 1)[-1]:
    pytest.skip("test_candado_de_firma sólo corre contra la base de ensayo (firma y reabre una hoja)",
                allow_module_level=True)

sys.path.insert(0, os.environ.get("AVICOLA_APP", "/opt/avicola-ensayo/app"))

import httpx  # noqa: E402
import psycopg  # noqa: E402
from psycopg.rows import dict_row  # noqa: E402

import main  # noqa: E402
import normalizador  # noqa: E402
import validador  # noqa: E402

BASE = os.environ.get("AVICOLA_ENSAYO_BASE", "http://127.0.0.1:8079")
TOK = {"oper": os.environ["OPER"], "cons": os.environ["CONS"], "root": os.environ["ROOT"]}
H, DIA = "26-12-14-S01", "2026-12-14"


def db():
    return psycopg.connect(DSN, autocommit=True, row_factory=dict_row)


def post(perfil, ruta, data=None):
    with httpx.Client(base_url=BASE, cookies={"alze_sesion": TOK[perfil]}, timeout=60) as c:
        return c.post(ruta, data=data or {}, follow_redirects=False)


def destino(r):
    return unquote(r.headers.get("location", ""))


def estado():
    with db() as cx:
        return cx.execute("SELECT estado FROM alze.reporte WHERE reporte_id=%s", (H,)).fetchone()["estado"]


def firmas():
    with db() as cx:
        return cx.execute("SELECT count(*) n FROM alze.validacion_control WHERE reporte_id=%s", (H,)).fetchone()["n"]


def abiertas():
    with db() as cx:
        return cx.execute("SELECT count(*) n FROM alze.validacion WHERE reporte_id=%s AND NOT resuelta",
                          (H,)).fetchone()["n"]


def ilegibles():
    """Las casillas «?» de consumo de la hoja: (fila, etiqueta)."""
    with db() as cx:
        return [(r["fila"], r["etiqueta_caseta"]) for r in cx.execute(
            "SELECT fila, etiqueta_caseta FROM alze.raw_alimento WHERE reporte_id=%s AND consumo='?' ORDER BY fila",
            (H,)).fetchall()]


def r5_de(etiqueta, campo="consumo", bloque="alimento"):
    with db() as cx:
        filas = cx.execute("""SELECT validacion_id, fila_etiqueta FROM alze.validacion WHERE reporte_id=%s
                              AND regla='R5' AND NOT resuelta AND bloque=%s AND campo=%s""",
                           (H, bloque, campo)).fetchall()
    return [f["validacion_id"] for f in filas
            if main._etiqueta_normal(f["fila_etiqueta"]) == main._etiqueta_normal(etiqueta)]


def clase_de(punto):
    """La clase con que la pantalla pinta esa casilla (m-lectura, m-papel...), o None si ya no está marcada."""
    import re
    with httpx.Client(base_url=BASE, cookies={"alze_sesion": TOK["oper"]}, timeout=60) as c:
        html = c.get(f"/validacion/{H}").text
    m = re.search(r'class="duda (m-\w+)" data-punto="' + re.escape(punto) + '"', html)
    return m.group(1) if m else None


def hechos():
    with db() as cx:
        p = cx.execute("""SELECT parvada_id, bueno_piezas, piezas_total FROM alze.fact_produccion
                          WHERE reporte_id=%s AND vigente ORDER BY parvada_id""", (H,)).fetchall()
        a = cx.execute("""SELECT caseta_id, consumo_kg FROM alze.fact_alimento_caseta
                          WHERE reporte_id=%s AND vigente ORDER BY caseta_id""", (H,)).fetchall()
    return p, a


# ------------------------------------------------------------------------------------- la hoja firmada no cambia sola
def test_la_hoja_empieza_firmada():
    assert estado() == "validado", "El ensayo tiene que partir de la copia de producción, con la hoja firmada"


def test_normalizar_no_toca_la_hoja_firmada():
    antes = hechos()
    r = normalizador.normalizar([H])[0]
    assert r.get("omitido"), f"Se volvió a normalizar una hoja firmada: {r}"
    assert hechos() == antes, "Las cifras de la hoja firmada cambiaron al normalizar (W44)"
    v = validador.validar([H])[0]
    assert v.get("omitido"), "Se volvieron a validar las marcas de una hoja firmada"


# ------------------------------------------------------------------------------------------------------- reabrir
def test_consulta_y_operador_no_pueden_reabrir():
    datos = {"motivo": "otro", "texto": "prueba de permisos del ensayo"}
    assert post("cons", f"/validacion/{H}/reabrir", datos).status_code == 403
    assert post("oper", f"/validacion/{H}/reabrir", datos).status_code == 403
    assert estado() == "validado"


def test_quien_firmo_no_puede_reabrir():
    with db() as cx:
        vid = cx.execute("""INSERT INTO alze.validacion_control (reporte_id,resultado,validado_por,usuario_id,
                            observaciones) VALUES (%s,'aprobado','prueba-f22',
                            (SELECT usuario_id FROM app.usuario WHERE usuario='victor'),'prueba-f22')
                            RETURNING validacion_control_id""", (H,)).fetchone()["validacion_control_id"]
    try:
        r = post("root", f"/validacion/{H}/reabrir", {"motivo": "otro", "texto": "la reabre quien firmó"})
        assert "alguien distinto" in destino(r), destino(r)
        assert estado() == "validado"
    finally:
        with db() as cx:
            cx.execute("DELETE FROM alze.validacion_control WHERE validacion_control_id=%s", (vid,))


def test_reabrir_sin_motivo_o_sin_texto_se_rechaza():
    assert "elige el motivo" in destino(post("root", f"/validacion/{H}/reabrir", {"texto": "x" * 20}))
    assert "escribe qué pasó" in destino(post("root", f"/validacion/{H}/reabrir", {"motivo": "otro", "texto": "x"}))
    assert estado() == "validado"


def test_reabrir_guarda_las_cifras_firmadas_y_regresa_la_hoja_a_cotejo():
    texto = "Ensayo f22: el bueno de las casetas 1 y 5 quedó vacío por el igual"
    r = post("root", f"/validacion/{H}/reabrir", {"motivo": "error_visto_despues", "texto": texto})
    assert "Hoja reabierta" in destino(r), destino(r)
    with db() as cx:
        rep = cx.execute("SELECT estado, cotejado_en FROM alze.reporte WHERE reporte_id=%s", (H,)).fetchone()
        a = cx.execute("""SELECT antes, despues, nota, usuario_txt FROM app.auditoria
                          WHERE accion='reporte_reabrir' AND llave=%s ORDER BY auditoria_id DESC LIMIT 1""",
                       (H,)).fetchone()
    assert rep["estado"] == "transcrito" and rep["cotejado_en"] is None
    assert a and a["usuario_txt"] == "victor" and texto in a["nota"]
    assert a["antes"]["cifras"]["produccion"], "La bitácora no guardó las cifras firmadas"
    assert len(a["antes"]["huella_al_reabrir"]) == 64
    # las que cerró sola la firma vieja («Cerrada al firmar el reporte») vuelven a quedar abiertas; quedan listadas
    with db() as cx:
        legado = cx.execute("""SELECT count(*) n FROM alze.validacion WHERE reporte_id=%s AND resuelta
                               AND nota_resolucion='Cerrada al firmar el reporte'""", (H,)).fetchone()["n"]
    assert legado == 0, f"{legado} marcas siguen cerradas por la firma automática"
    assert isinstance(a["antes"]["marcas_cerradas_al_firmar"], list)


def test_el_consumo_ilegible_queda_vacio_no_en_cero():
    """W30: el 15-dic se firmó con las casetas 4 y 5 en 0 kg porque el «?» se sumaba como 0."""
    casetas = set()
    with db() as cx:
        for _, etiqueta in ilegibles():
            base = normalizador.etiqueta_caseta(etiqueta).split(".")[0]
            c = cx.execute("SELECT caseta_id FROM alze.dim_caseta WHERE unidad_id='S01' AND caseta=%s",
                           (base,)).fetchone()
            if c:
                casetas.add(c["caseta_id"])
        assert casetas, "La hoja ya no tiene consumos «?»: esta prueba perdió su caso"
        kg = {r["caseta_id"]: r["consumo_kg"] for r in cx.execute(
            "SELECT caseta_id, consumo_kg FROM alze.fact_alimento_caseta WHERE reporte_id=%s AND vigente "
            "AND caseta_id = ANY(%s)", (H, list(casetas))).fetchall()}
    assert kg and all(v is None for v in kg.values()), f"Consumo con «?» guardado como número: {kg}"


# ------------------------------------------------------------------------------------- el candado, en el servidor
def test_sin_permiso_el_post_a_mano_se_rechaza():
    assert post("cons", f"/validacion/{H}/dictamen", {"resultado": "aprobado"}).status_code == 403
    assert post("cons", f"/validacion/{H}/resolver", {"causa": "granja", "ids": "1"}).status_code == 403
    assert post("cons", f"/validacion/{H}/celdas", {"c|alimento|1|consumo": "1"}).status_code == 403


def test_firmar_con_marcas_abiertas_se_rechaza():
    antes = firmas()
    r = post("oper", f"/validacion/{H}/dictamen", {"resultado": "aprobado"})
    assert "No se firmó" in destino(r) and "faltan" in destino(r), destino(r)
    assert estado() != "validado" and firmas() == antes


def test_cerrar_el_dia_con_marcas_se_rechaza():
    with db() as cx:
        sin = [r["reporte_id"] for r in cx.execute(
            "SELECT reporte_id FROM alze.reporte WHERE fecha=%s AND cotejado_en IS NULL", (DIA,)).fetchall()]
        cx.execute("UPDATE alze.reporte SET cotejado_en=now(), cotejado_por='prueba-f22' WHERE reporte_id=ANY(%s)",
                   (sin,))
        validados = cx.execute("SELECT count(*) n FROM alze.reporte WHERE fecha=%s AND estado='validado'",
                               (DIA,)).fetchone()["n"]
    try:
        r = post("oper", f"/dia/{DIA}/cerrar", {})
        assert "No se firmó" in destino(r) and "S01" in destino(r), destino(r)
        with db() as cx:
            assert cx.execute("SELECT count(*) n FROM alze.reporte WHERE fecha=%s AND estado='validado'",
                              (DIA,)).fetchone()["n"] == validados
    finally:
        with db() as cx:
            cx.execute("UPDATE alze.reporte SET cotejado_en=NULL, cotejado_por=NULL WHERE reporte_id=ANY(%s)",
                       (sin,))


# ------------------------------------------------------------------------------------------- cerrar con su causa
def test_el_servidor_revisa_la_causa():
    fila, _ = ilegibles()[0]
    punto = f"alimento|{fila}|consumo"
    assert "«?»" in destino(post("oper", f"/validacion/{H}/resolver", {"ilegible": punto, "causa": "revisada"}))
    assert "pide escribir" in destino(post("oper", f"/validacion/{H}/resolver",
                                           {"ilegible": punto, "causa": "no_se_sabe"}))
    assert "no existe" in destino(post("oper", f"/validacion/{H}/resolver",
                                       {"ilegible": punto, "causa": "inventada", "nota": "x" * 9}))


def test_cerrar_una_ilegible_con_su_causa_baja_lo_que_falta():
    faltan_antes, _ = main._faltan_hoja(H)
    fila, etiqueta = ilegibles()[0]
    ids = r5_de(etiqueta)
    r = post("oper", f"/validacion/{H}/resolver", {"ilegible": f"alimento|{fila}|consumo", "causa": "no_se_sabe",
                                                   "ids": ",".join(map(str, ids)),
                                                   "nota": "la foto está cortada en esa casilla"})
    assert "Cerrada con" in destino(r), destino(r)
    queda = clase_de(f"alimento|{fila}|consumo")
    assert queda != "m-lectura", "La casilla sigue azul después de cerrarla"
    # si la casilla traía también una marca ámbar, ahora manda ésa y el punto sigue contando
    assert main._faltan_hoja(H)[0] == faltan_antes - (0 if queda in ("m-papel",) else 1)
    with db() as cx:
        q = cx.execute("""SELECT causa, resuelta_por FROM alze.validacion WHERE reporte_id=%s AND regla='?'
                          AND resuelta AND campo='consumo'""", (H,)).fetchall()
    assert q and q[-1]["causa"] == "no_se_sabe" and q[-1]["resuelta_por"] == "agente"
    assert not r5_de(etiqueta), "La R5 de la misma casilla quedó abierta: es el mismo punto"


def test_corregir_una_casilla_azul_la_cierra_sola():
    con_r5 = [(f, e) for f, e in ilegibles() if r5_de(e)]
    if not con_r5:
        pytest.skip("No quedó otra casilla «?» de consumo con su R5 abierta")
    fila, etiqueta = con_r5[0]
    ids = r5_de(etiqueta)
    r = post("oper", f"/validacion/{H}/celdas", {f"c|alimento|{fila}|consumo": "1234",
                                                 "motivo": "ensayo f22: lo que dice la foto"})
    assert "corregidas" in destino(r), destino(r)
    with db() as cx:
        v = cx.execute("SELECT resuelta, causa, valor_antes, valor_despues FROM alze.validacion "
                       "WHERE validacion_id=%s", (ids[0],)).fetchone()
    assert v["resuelta"] and v["causa"] == "maquina", v
    assert v["valor_antes"] == "?" and v["valor_despues"] == "1234", v


def test_recalcular_no_reabre_una_marca_cerrada():
    origenes = main._origenes()
    with db() as cx:
        cand = [v for v in cx.execute("""SELECT * FROM alze.validacion WHERE reporte_id=%s AND NOT resuelta
                                         AND nivel IN ('warn','error') ORDER BY validacion_id""", (H,)).fetchall()
                if origenes.get(v["regla"]) == "papel"]
    if not cand:
        pytest.skip("La hoja no tiene una marca ámbar abierta")
    v = cand[0]
    r = post("oper", f"/validacion/{H}/resolver", {"ids": str(v["validacion_id"]), "causa": "granja"})
    assert "Cerrada con" in destino(r), destino(r)
    validador.validar([H])
    with db() as cx:
        mismas = cx.execute("""SELECT resuelta FROM alze.validacion WHERE reporte_id=%s AND regla=%s
              AND bloque IS NOT DISTINCT FROM %s AND fila_etiqueta IS NOT DISTINCT FROM %s
              AND campo IS NOT DISTINCT FROM %s AND valor_esperado IS NOT DISTINCT FROM %s
              AND valor_hallado IS NOT DISTINCT FROM %s""",
                            (H, v["regla"], v["bloque"], v["fila_etiqueta"], v["campo"], v["valor_esperado"],
                             v["valor_hallado"])).fetchall()
    assert [m["resuelta"] for m in mismas] == [True], f"El recálculo la volvió a abrir: {mismas}"


def test_con_el_candado_apagado_firma_y_ya_no_cierra_nada_sola():
    """Control positivo del candado: lo que rechazaba era el candado, y firmar ya no cierra las marcas."""
    faltan, _ = main._faltan_hoja(H)
    assert faltan > 0, "Para esta prueba la hoja tiene que tener algo abierto"
    abiertas_antes = abiertas()
    with db() as cx:
        cx.execute("UPDATE app.configuracion SET valor='false' WHERE clave='cotejo.firma_exige_resolver'")
        # desde la fase 3 la firma pide además el cotejo a ciegas: aquí se prueba sólo el candado (muestra en 0;
        # el cotejo a ciegas tiene su propia prueba, test_bitacora_y_ciego.py)
        ciego = cx.execute("SELECT valor FROM app.configuracion WHERE clave='cotejo.muestra_ciega'").fetchone()
        cx.execute("UPDATE app.configuracion SET valor='0' WHERE clave='cotejo.muestra_ciega'")
    try:
        r = post("oper", f"/validacion/{H}/dictamen", {"resultado": "aprobado", "observaciones": "ensayo f22"})
        assert "Dictamen registrado" in destino(r), destino(r)
    finally:
        with db() as cx:
            cx.execute("UPDATE app.configuracion SET valor='true' WHERE clave='cotejo.firma_exige_resolver'")
            if ciego:
                cx.execute("UPDATE app.configuracion SET valor=%s WHERE clave='cotejo.muestra_ciega'", (ciego["valor"],))
    assert estado() == "validado"
    assert abiertas() == abiertas_antes, "Firmar cerró marcas solo («Cerrada al firmar el reporte»)"
    with db() as cx:
        f = cx.execute("""SELECT huella_cifras, huella_foto, cifras, sin_resolver FROM alze.validacion_control
                          WHERE reporte_id=%s ORDER BY validacion_control_id DESC LIMIT 1""", (H,)).fetchone()
    assert len(f["huella_cifras"]) == 64 and f["cifras"]["alimento"] and f["sin_resolver"] == faltan
