"""
Bitácora que sólo crece, historia de cada número, cotejo a ciegas y relectura que no pisa correcciones
(plan de alertas, fase 3, 21-dic-2026).

SÓLO CONTRA EL ENSAYO: reabre, corrige y firma la hoja 26-12-14-S01, y agrega renglones a la bitácora. Si el DSN no es
una base «_ensayo», el módulo entero se salta.

    set -a; . $D/ensayo.env; . $D/tokens.env; set +a
    export AVICOLA_APP=/opt/avicola-ensayo/app AVICOLA_ENSAYO_BASE=http://127.0.0.1:8079
    /opt/avicola/venv/bin/python -m pytest -q -p no:cacheprovider pruebas/test_bitacora_y_ciego.py

Contra qué se desmiente: la cuenta de la aplicación (la misma del DSN) no puede cambiar ni borrar la bitácora — lo
dice PostgreSQL, no el código —; y en la hoja del 14 la caseta 3 de ROTO dice 248 en la foto. Las pruebas corren en
orden.
"""
import os
import subprocess
import sys
from urllib.parse import unquote

import pytest

DSN = os.environ.get("AVICOLA_DB_DSN", "")
if "_ensayo" not in DSN.rsplit("/", 1)[-1]:
    pytest.skip("test_bitacora_y_ciego sólo corre contra la base de ensayo", allow_module_level=True)

sys.path.insert(0, os.environ.get("AVICOLA_APP", "/opt/avicola-ensayo/app"))

import httpx  # noqa: E402
import psycopg  # noqa: E402
from psycopg import errors  # noqa: E402
from psycopg.rows import dict_row  # noqa: E402

BASE = os.environ.get("AVICOLA_ENSAYO_BASE", "http://127.0.0.1:8079")
TOK = {"oper": os.environ["OPER"], "cons": os.environ["CONS"], "root": os.environ["ROOT"]}
H, DIA, DIA2 = "26-12-14-S01", "2026-12-14", "2026-12-13"
AQUI = os.path.dirname(os.path.abspath(__file__))
VERIFICADOR = os.path.join(AQUI, "..", "herramientas", "verificar_bitacora.py")
ROTO3 = "produccion|3|roto1_restos"


def db():
    return psycopg.connect(DSN, autocommit=True, row_factory=dict_row)


def pide(perfil, metodo, ruta, data=None):
    with httpx.Client(base_url=BASE, cookies={"alze_sesion": TOK[perfil]}, timeout=60) as c:
        return c.request(metodo, ruta, data=data, follow_redirects=False)


def destino(r):
    return unquote(r.headers.get("location", ""))


def uid(usuario):
    with db() as cx:
        return cx.execute("SELECT usuario_id FROM app.usuario WHERE usuario=%s", (usuario,)).fetchone()["usuario_id"]


def oper_id():
    return uid("agente")          # la sesión OPER del ensayo es la de «agente» (sesiones.sh)


def candado(valor):
    with db() as cx:
        cx.execute("UPDATE app.configuracion SET valor=%s WHERE clave='cotejo.firma_exige_resolver'", (valor,))


def verificar():
    return subprocess.run([sys.executable, VERIFICADOR], capture_output=True, text=True,
                          env={**os.environ, "AVICOLA_DB_DSN": DSN}, timeout=300)


# ------------------------------------------------------------------ bitácora
@pytest.mark.parametrize("sql", ["UPDATE app.auditoria SET nota='cambiada' WHERE auditoria_id=(SELECT min(auditoria_id) "
                                 "FROM app.auditoria)",
                                 "DELETE FROM app.auditoria WHERE auditoria_id=(SELECT min(auditoria_id) FROM "
                                 "app.auditoria)",
                                 "TRUNCATE app.auditoria"])
def test_la_cuenta_de_la_aplicacion_no_cambia_ni_borra_la_bitacora(sql):
    with db() as cx, pytest.raises(errors.InsufficientPrivilege):
        cx.execute(sql)


def test_agregar_si_y_la_huella_no_se_puede_falsear():
    """Control positivo de la anterior: agregar sí se puede. Y la huella la pone la base, no quien inserta."""
    sys.path.insert(0, os.path.dirname(VERIFICADOR))
    import verificar_bitacora as vb
    with db() as cx:
        previa = cx.execute("SELECT huella FROM app.auditoria ORDER BY auditoria_id DESC LIMIT 1").fetchone()["huella"]
        r = cx.execute("""INSERT INTO app.auditoria (usuario_txt,accion,entidad,llave,nota,huella,huella_anterior)
                          VALUES ('prueba','prueba_cadena','prueba','x','renglón de prueba','falsa','falsa')
                          RETURNING auditoria_id""").fetchone()
        f = cx.execute(vb.CONSULTA.replace("ORDER BY auditoria_id", "WHERE auditoria_id=%s"),
                       (r["auditoria_id"],)).fetchone()
    fila = [f[k] for k in ("auditoria_id", "us", "usuario_txt", "accion", "entidad", "llave", "antes", "despues",
                           "ip", "nota")]
    assert f["huella"] != "falsa" and f["huella_anterior"] == previa
    assert f["huella"] == vb.huella(previa, fila), "la huella de la base y la del verificador deben ser la misma"


def test_borrar_un_usuario_no_toca_su_rastro():
    with db() as cx:
        cx.execute("DELETE FROM app.usuario WHERE usuario='pr_bitacora'")
        u = cx.execute("""INSERT INTO app.usuario (usuario,nombre,rol_id,clave_hash,activo)
                          VALUES ('pr_bitacora','Prueba bitácora','consulta','x',false) RETURNING usuario_id""").fetchone()
        a = cx.execute("""INSERT INTO app.auditoria (usuario_id,usuario_txt,accion,entidad,llave)
                          VALUES (%s,'pr_bitacora','prueba_borrado','prueba','y') RETURNING auditoria_id""",
                       (u["usuario_id"],)).fetchone()
        cx.execute("DELETE FROM app.usuario WHERE usuario_id=%s", (u["usuario_id"],))
        f = cx.execute("SELECT usuario_id, usuario_txt FROM app.auditoria WHERE auditoria_id=%s",
                       (a["auditoria_id"],)).fetchone()
    assert f["usuario_id"] is None and f["usuario_txt"] == "pr_bitacora"


def test_el_verificador_dice_cadena_integra():
    r = verificar()
    assert r.returncode == 0 and "cadena íntegra" in r.stdout, r.stdout + r.stderr


# ------------------------------------------------------------------ preparar la hoja: reabierta, sin marcas abiertas
def test_preparar_la_hoja_del_14_reabierta():
    with db() as cx:
        if cx.execute("SELECT estado FROM alze.reporte WHERE reporte_id=%s", (H,)).fetchone()["estado"] == "validado":
            r = pide("root", "POST", f"/validacion/{H}/reabrir",
                     {"motivo": "revision", "texto": "prueba de la fase 3 en el ensayo"})
            assert r.status_code == 303 and "Hoja reabierta" in destino(r), destino(r)
        # para probar el cotejo a ciegas sin que estorbe el candado: todas las marcas de la hoja, cerradas en la copia
        cx.execute("""UPDATE alze.validacion SET resuelta=TRUE, resuelta_en=now(), resuelta_por='prueba',
                      nota_resolucion='cerrada por la prueba de la fase 3' WHERE reporte_id=%s AND NOT resuelta""", (H,))
        cx.execute("UPDATE app.configuracion SET valor='3' WHERE clave='cotejo.muestra_ciega'")
    # la hoja trae casillas «?» que el candado cuenta (W30): para probar el cotejo a ciegas solo, se apaga en la
    # copia y se vuelve a prender al final (test_regresar_el_candado)
    candado("false")
    with db() as cx:
        assert cx.execute("SELECT estado FROM alze.reporte WHERE reporte_id=%s", (H,)).fetchone()["estado"] != "validado"


# ------------------------------------------------------------------ historia de un número
def test_consulta_no_hace_el_cotejo_a_ciegas():
    assert pide("cons", "GET", f"/validacion/{H}/ciego").status_code == 403
    assert pide("cons", "POST", f"/validacion/{H}/ciego", {"cotejo_id": "1"}).status_code == 403


def test_corregir_la_caseta_3_de_roto_y_verla_en_su_historia():
    with db() as cx:
        fila = cx.execute("SELECT fila, roto1_restos FROM alze.raw_produccion WHERE reporte_id=%s AND "
                          "etiqueta_caseta='3'", (H,)).fetchone()
    assert fila["roto1_restos"] == "248", fila
    r = pide("oper", "POST", f"/validacion/{H}/celdas",
             {f"c|produccion|{fila['fila']}|roto1_restos": "48", "motivo": "prueba: así no dice la foto"})
    assert r.status_code == 303 and "corregidas" in destino(r), destino(r)
    h = httpx.get(f"{BASE}/validacion/{H}/historia", params={"punto": f"produccion|{fila['fila']}|roto1_restos"},
                  cookies={"alze_sesion": TOK["cons"]}, timeout=60)
    assert h.status_code == 200, h.status_code
    t = h.text
    assert "Roto1 restos" in t and "<code>248</code>" in t and "<code>48</code>" in t, t[:600]
    assert "prueba: así no dice la foto" in t and "no guarda en qué parte de la foto" in t


def test_la_historia_de_una_casilla_que_no_existe_es_404():
    r = httpx.get(f"{BASE}/validacion/{H}/historia", params={"punto": "produccion|3|; DROP TABLE x"},
                  cookies={"alze_sesion": TOK["cons"]}, timeout=60)
    assert r.status_code == 404


def test_volver_a_leer_la_foto_no_pisa_lo_corregido():
    import interprete
    with db() as cx:
        otra = cx.execute("SELECT imagen_id FROM alze.imagen WHERE reporte_id IS DISTINCT FROM %s LIMIT 1",
                          (H,)).fetchone()["imagen_id"]
    r = interprete.guardar({"ok": True, "bloques": {}, "imagen_id": otra,
                            "encabezado": {"seccion": "S01", "fecha": DIA}})
    assert not r["ok"] and "corregidas a mano" in r["motivo"], r


# ------------------------------------------------------------------ cotejo a ciegas
def _muestra():
    with db() as cx:
        return cx.execute("""SELECT * FROM app.cotejo_ciego WHERE reporte_id=%s AND usuario_id=%s
                             AND resultado='pendiente' ORDER BY cotejo_id DESC LIMIT 1""", (H, oper_id())).fetchone()


def _guardado(x):
    import main
    b = main.BLOQUES[x["bloque"]]
    with db() as cx:
        return cx.execute(f"SELECT {x['campo']} v FROM {b['tabla']} WHERE reporte_id=%s AND fila=%s",
                          (H, x["fila"])).fetchone()["v"]


def test_firmar_sin_cotejo_a_ciegas_lleva_al_cotejo():
    r = pide("oper", "POST", f"/validacion/{H}/dictamen", {"resultado": "aprobado"})
    assert r.status_code == 303 and destino(r).startswith(f"/validacion/{H}/ciego"), destino(r)
    with db() as cx:
        assert cx.execute("SELECT estado FROM alze.reporte WHERE reporte_id=%s", (H,)).fetchone()["estado"] != "validado"


def test_la_pagina_del_cotejo_no_muestra_lo_guardado():
    r = pide("oper", "GET", f"/validacion/{H}/ciego")
    assert r.status_code == 200
    m = _muestra()
    assert m and len(m["casillas"]) == 3
    for i in range(3):
        assert f'name="r{i}"' in r.text and f'name="r{i}" value' not in r.text


def test_una_cifra_distinta_de_la_foto_detiene_la_firma():
    m = _muestra()
    x0 = m["casillas"][0]
    datos = {"cotejo_id": str(m["cotejo_id"])}
    for i, x in enumerate(m["casillas"]):
        datos[f"r{i}"] = _guardado(x) or ""
    datos["r0"] = "987654"                       # «lo que dice la foto» no es lo guardado
    r = pide("oper", "POST", f"/validacion/{H}/ciego", datos)
    assert r.status_code == 303 and "no coinciden" in destino(r), destino(r)
    with db() as cx:
        cc = cx.execute("""SELECT * FROM alze.validacion WHERE reporte_id=%s AND regla='CC' AND NOT resuelta
                           AND campo=%s""", (H, x0["campo"])).fetchall()
        assert len(cc) == 1 and cc[0]["valor_esperado"] == "987654", cc
        bit = cx.execute("""SELECT despues FROM app.auditoria WHERE accion='cotejo_ciego' AND llave=%s
                            ORDER BY auditoria_id DESC LIMIT 1""", (H,)).fetchone()["despues"]
    assert bit["resultado"] == "difiere" and bit["casillas"][0]["leido"] == "987654"
    # y la firma espera: una muestra que no coincidió no vale
    r = pide("oper", "POST", f"/validacion/{H}/dictamen", {"resultado": "aprobado"})
    assert destino(r).startswith(f"/validacion/{H}/ciego"), destino(r)
    with db() as cx:
        assert cx.execute("SELECT estado FROM alze.reporte WHERE reporte_id=%s", (H,)).fetchone()["estado"] != "validado"
    # y con el candado prendido, la casilla azul cuenta para lo que falta
    candado("true")
    try:
        r = pide("oper", "POST", f"/validacion/{H}/dictamen", {"resultado": "aprobado"})
        assert "No se firmó" in destino(r) and "lectura dudosa" in destino(r), destino(r)
    finally:
        candado("false")


def test_recalcular_no_borra_la_marca_del_cotejo_a_ciegas():
    import validador
    validador.validar([H])
    with db() as cx:
        n = cx.execute("SELECT count(*) n FROM alze.validacion WHERE reporte_id=%s AND regla='CC' AND NOT resuelta",
                       (H,)).fetchone()["n"]
    assert n == 1, "la marca del cotejo a ciegas se perdió al recalcular"


def test_revisada_la_casilla_y_cotejada_otra_vez_ya_firma():
    with db() as cx:
        cc = cx.execute("SELECT validacion_id FROM alze.validacion WHERE reporte_id=%s AND regla='CC' AND NOT resuelta",
                        (H,)).fetchone()
    r = pide("oper", "POST", f"/validacion/{H}/resolver",
             {"ids": str(cc["validacion_id"]), "causa": "revisada", "nota": ""})
    assert r.status_code == 303 and "No se" not in destino(r), destino(r)
    r = pide("oper", "POST", f"/validacion/{H}/dictamen", {"resultado": "aprobado"})
    assert destino(r).startswith(f"/validacion/{H}/ciego"), "una muestra que no coincidió no vale: va otra"
    pide("oper", "GET", f"/validacion/{H}/ciego")
    m = _muestra()
    datos = {"cotejo_id": str(m["cotejo_id"]), **{f"r{i}": _guardado(x) or "" for i, x in enumerate(m["casillas"])}}
    r = pide("oper", "POST", f"/validacion/{H}/ciego", datos)
    assert "coinciden con la foto" in destino(r), destino(r)
    r = pide("oper", "POST", f"/validacion/{H}/dictamen", {"resultado": "aprobado"})
    with db() as cx:
        assert cx.execute("SELECT estado FROM alze.reporte WHERE reporte_id=%s", (H,)).fetchone()["estado"] == \
            "validado", destino(r)


def test_cerrar_el_dia_pide_el_cotejo_a_ciegas_de_cada_hoja():
    candado("false")              # las hojas del 13 traen sus «?»: aquí se prueba sólo el cotejo a ciegas
    with db() as cx:
        hojas = [r["reporte_id"] for r in cx.execute(
            "SELECT reporte_id FROM alze.reporte WHERE fecha=%s AND estado<>'validado'", (DIA2,)).fetchall()]
        assert hojas
        cx.execute("UPDATE alze.reporte SET cotejado_en=now(), cotejado_por='prueba' WHERE reporte_id = ANY(%s)",
                   (hojas,))
        cx.execute("""UPDATE alze.validacion SET resuelta=TRUE, resuelta_en=now(), resuelta_por='prueba',
                      nota_resolucion='cerrada por la prueba de la fase 3' WHERE reporte_id = ANY(%s) AND NOT resuelta""",
                   (hojas,))
    r = pide("oper", "POST", f"/dia/{DIA2}/cerrar", {"nota": "prueba"})
    assert r.status_code == 303 and "falta tu cotejo a ciegas" in destino(r), destino(r)
    with db() as cx:
        assert not cx.execute("SELECT 1 FROM alze.reporte WHERE reporte_id = ANY(%s) AND estado='validado'",
                              (hojas,)).fetchone()


def test_regresar_el_candado():
    candado("true")


def test_la_cadena_sigue_integra_al_final():
    r = verificar()
    assert r.returncode == 0 and "cadena íntegra" in r.stdout, r.stdout + r.stderr
