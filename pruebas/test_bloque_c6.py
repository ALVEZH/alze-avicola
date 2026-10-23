"""
Pruebas de C6 — laboratorio.

Un lugar para probar es útil solo si probar no puede ensuciar. Lo que más se
prueba aquí es que **los pasos en seco no escriban nada**, que una lectura
simulada no se pueda guardar, y que deshacer no pueda tocar una firma.
"""
import hashlib
import io
import os
import sys

import pytest

sys.path.insert(0, "/opt/avicola/app")
os.environ.setdefault("AVICOLA_DB_DSN", next(
    l.split("=", 1)[1].strip() for l in open("/opt/avicola/.env", encoding="utf-8")
    if l.startswith("AVICOLA_DB_DSN=")))

import interprete  # noqa: E402
from test_bloque_a import BASE, db, entrar, usuarios_de_prueba  # noqa: E402,F401
from test_bloque_b5 import REPORTE, limpiar_todo  # noqa: E402
from test_bloque_b7 import foto  # noqa: E402


@pytest.fixture
def imagen():
    """Una foto metida por el laboratorio, borrada al terminar."""
    datos = foto("laboratorio")
    huella = hashlib.sha256(datos).hexdigest()
    limpiar_todo(huella)
    c, _ = entrar("pr_root")
    r = c.post("/laboratorio/simular-llegada",
               files={"archivo": ("reporte.jpg", io.BytesIO(datos), "image/jpeg")},
               follow_redirects=False)
    assert r.status_code == 303, r.text
    with db() as cx:
        iid = cx.execute("SELECT imagen_id FROM alze.imagen WHERE huella=%s",
                         (huella,)).fetchone()[0]
    yield iid, c
    with db() as cx:
        cx.execute("DELETE FROM app.laboratorio WHERE imagen_id=%s", (iid,))
    limpiar_todo(huella)


def ensayos(iid, paso=None):
    with db() as cx:
        if paso:
            return cx.execute("""SELECT paso,en_seco,simulado,resumen FROM app.laboratorio
                                 WHERE imagen_id=%s AND paso=%s ORDER BY corrida_en DESC""",
                              (iid, paso)).fetchall()
        return cx.execute("""SELECT paso,en_seco,simulado,resumen FROM app.laboratorio
                             WHERE imagen_id=%s ORDER BY corrida_en DESC""", (iid,)).fetchall()


# ================================================================ permisos
def test_solo_root_entra_al_laboratorio():
    c, _ = entrar("pr_root")
    assert c.get("/laboratorio", follow_redirects=False).status_code == 200
    for perfil in ("pr_oper", "pr_cons"):
        c, _ = entrar(perfil)
        assert c.get("/laboratorio", follow_redirects=False).status_code == 403, \
            f"{perfil} entró al laboratorio"


def test_el_permiso_es_solo_de_root():
    with db() as cx:
        roles = {r[0] for r in cx.execute(
            "SELECT rol_id FROM app.rol_permiso WHERE permiso='sistema.laboratorio'").fetchall()}
    assert roles == {"root"}, f"El laboratorio quedó en {roles}"


def test_el_laboratorio_no_sale_en_el_menu_de_los_demas():
    c, _ = entrar("pr_oper")
    assert 'href="/laboratorio"' not in c.get("/tablero").text
    c, _ = entrar("pr_root")
    assert 'href="/laboratorio"' in c.get("/tablero").text


def test_operador_no_puede_correr_ningun_paso(imagen):
    iid, _ = imagen
    c, _ = entrar("pr_oper")
    for ruta in ("preparar", "leer", "guardar", "normalizar", "deshacer"):
        assert c.post(f"/laboratorio/{iid}/{ruta}", follow_redirects=False).status_code == 403


# ============================================== dónde viven las cosas
def test_el_laboratorio_dice_donde_viven_las_fotos():
    """Victor esperaba encontrarlas en Windows; están en la VM. Hay que decirlo."""
    c, _ = entrar("pr_root")
    html = c.get("/laboratorio").text
    assert "No están en el servidor de Windows" in html
    assert "/opt/avicola/datos/imagenes/originales" in html


def test_el_laboratorio_dice_a_donde_apuntar_evolution():
    c, _ = entrar("pr_root")
    html = c.get("/laboratorio").text
    assert "/webhook/evolution" in html
    assert "MESSAGES_UPSERT" in html


# ====================================================== meter una foto
def test_meter_una_foto_la_guarda_y_la_mide(imagen):
    iid, _ = imagen
    with db() as cx:
        f = cx.execute("SELECT ruta, nitidez, ancho, estado FROM alze.imagen WHERE imagen_id=%s",
                       (iid,)).fetchone()
    assert f[0].startswith("/opt/avicola/datos/imagenes/originales")
    assert f[1] is not None and f[2] is not None, "Entró sin medirse"
    assert f[3] == "recibida"
    assert ensayos(iid, "simular_llegada")


def test_la_misma_foto_dos_veces_no_se_duplica(imagen):
    iid, c = imagen
    datos = foto("laboratorio")
    r = c.post("/laboratorio/simular-llegada",
               files={"archivo": ("otra.jpg", io.BytesIO(datos), "image/jpeg")},
               follow_redirects=False)
    from urllib.parse import unquote
    assert "ya estaba" in unquote(r.headers["location"])
    with db() as cx:
        n = cx.execute("SELECT count(*) FROM alze.imagen WHERE huella=%s",
                       (hashlib.sha256(datos).hexdigest(),)).fetchone()[0]
    assert n == 1


# ================================================== los pasos en seco
def test_preparar_no_llama_al_modelo_ni_escribe(imagen):
    iid, c = imagen
    with db() as cx:
        antes = cx.execute("SELECT count(*) FROM alze.reporte").fetchone()[0]
    r = c.post(f"/laboratorio/{iid}/preparar", follow_redirects=False)
    assert r.status_code == 303
    with db() as cx:
        despues = cx.execute("SELECT count(*) FROM alze.reporte").fetchone()[0]
        costo = cx.execute("""SELECT costo_usd, en_seco FROM app.laboratorio
                              WHERE imagen_id=%s AND paso='preparar'""", (iid,)).fetchone()
    assert despues == antes, "Preparar creó un reporte"
    assert costo[0] is None, "Preparar no debe costar nada"
    assert costo[1] is True


def test_leer_en_modo_demostracion_no_escribe_nada(imagen):
    iid, c = imagen
    with db() as cx:
        antes = cx.execute("SELECT count(*) FROM alze.raw_produccion").fetchone()[0]
    r = c.post(f"/laboratorio/{iid}/leer",
               data={"modo": "demostracion", "bloque": "todos", "doble": "no"},
               follow_redirects=False)
    assert r.status_code == 303
    from urllib.parse import unquote
    assert "seco" in unquote(r.headers["location"])
    with db() as cx:
        despues = cx.execute("SELECT count(*) FROM alze.raw_produccion").fetchone()[0]
        estado = cx.execute("SELECT estado, reporte_id FROM alze.imagen WHERE imagen_id=%s",
                            (iid,)).fetchone()
    assert despues == antes, "Leer escribió en la capa cruda, y corre en seco"
    assert estado[0] == "recibida" and estado[1] is None
    e = ensayos(iid, "leer")
    assert e and e[0][1] is True and e[0][2] is True, "Debe quedar marcado como seco y simulado"


def test_se_puede_leer_un_solo_bloque(imagen):
    """Probar un bloque cuesta una fracción de la hoja completa."""
    iid, c = imagen
    c.post(f"/laboratorio/{iid}/leer",
           data={"modo": "demostracion", "bloque": "existencia", "doble": "no"},
           follow_redirects=False)
    with db() as cx:
        salida = cx.execute("""SELECT salida FROM app.laboratorio WHERE imagen_id=%s
                               AND paso='leer_bloque' ORDER BY corrida_en DESC LIMIT 1""",
                            (iid,)).fetchone()
    assert salida, "No quedó registro de la lectura por bloque"
    assert list(salida[0]["bloques"].keys()) == ["existencia"]
    assert salida[0]["parcial"] is True


def test_una_lectura_simulada_no_se_puede_guardar(imagen):
    """Meter datos inventados en la base sería peor que no poder probar."""
    iid, c = imagen
    c.post(f"/laboratorio/{iid}/leer",
           data={"modo": "demostracion", "bloque": "todos", "doble": "no"},
           follow_redirects=False)
    r = c.post(f"/laboratorio/{iid}/guardar", follow_redirects=False)
    from urllib.parse import unquote
    assert "inventados" in unquote(r.headers["location"])
    with db() as cx:
        assert cx.execute("SELECT reporte_id FROM alze.imagen WHERE imagen_id=%s",
                          (iid,)).fetchone()[0] is None


def test_una_lectura_parcial_tampoco_se_guarda():
    """Media hoja guardada se vería como una hoja completa con huecos."""
    r = {"ok": True, "parcial": True, "imagen_id": 1, "bloques": {"existencia": []},
         "encabezado": {"seccion": "S03", "fecha": "2026-08-05"}}
    g = interprete.guardar(r)
    assert g["ok"] is False and "parcial" in g["motivo"].lower()


def test_sin_haber_leido_no_hay_nada_que_guardar(imagen):
    iid, c = imagen
    r = c.post(f"/laboratorio/{iid}/guardar", follow_redirects=False)
    from urllib.parse import unquote
    assert "leer" in unquote(r.headers["location"]).lower()


# ================================================= el paso que sí escribe
def test_guardar_una_lectura_real_si_crea_el_reporte(imagen):
    """Se usa el cliente falso de B5, que no está marcado como simulado."""
    from test_bloque_b5 import ClienteFalso
    iid, c = imagen
    r = interprete.interpretar(iid, cliente=ClienteFalso(), doble=False)
    with db() as cx:
        cx.execute("""INSERT INTO app.laboratorio (imagen_id,paso,usuario_txt,en_seco,simulado,salida)
                      VALUES (%s,'leer','pr_root',TRUE,FALSE,%s)""",
                   (iid, __import__("json").dumps(r, default=str)))
    resp = c.post(f"/laboratorio/{iid}/guardar", follow_redirects=False)
    assert resp.status_code == 303
    with db() as cx:
        rep = cx.execute("SELECT reporte_id, estado FROM alze.reporte WHERE reporte_id=%s",
                         (REPORTE,)).fetchone()
    assert rep and rep[1] == "transcrito", "Lo que guarda el laboratorio nace provisional"
    e = ensayos(iid, "guardar")
    assert e and e[0][1] is False, "Guardar sí escribe, y debe quedar anotado como tal"


def test_deshacer_borra_lo_del_ensayo_y_deja_lista_la_foto(imagen):
    from test_bloque_b5 import ClienteFalso
    iid, c = imagen
    interprete.guardar(interprete.interpretar(iid, cliente=ClienteFalso(), doble=False))
    r = c.post(f"/laboratorio/{iid}/deshacer", follow_redirects=False)
    assert r.status_code == 303
    with db() as cx:
        assert cx.execute("SELECT count(*) FROM alze.reporte WHERE reporte_id=%s",
                          (REPORTE,)).fetchone()[0] == 0
        assert cx.execute("SELECT count(*) FROM alze.raw_produccion WHERE reporte_id=%s",
                          (REPORTE,)).fetchone()[0] == 0
        f = cx.execute("SELECT estado, reporte_id FROM alze.imagen WHERE imagen_id=%s",
                       (iid,)).fetchone()
    assert f[0] == "recibida" and f[1] is None, "La foto no quedó lista para repetir"


def test_deshacer_no_puede_tocar_una_firma(imagen):
    """Probar no puede deshacer lo que Control de Producción ya firmó."""
    from test_bloque_b5 import ClienteFalso
    iid, c = imagen
    interprete.guardar(interprete.interpretar(iid, cliente=ClienteFalso(), doble=False))
    with db() as cx:
        cx.execute("UPDATE alze.reporte SET estado='validado' WHERE reporte_id=%s", (REPORTE,))
    r = c.post(f"/laboratorio/{iid}/deshacer", follow_redirects=False)
    from urllib.parse import unquote
    assert "firmado" in unquote(r.headers["location"])
    with db() as cx:
        assert cx.execute("SELECT count(*) FROM alze.reporte WHERE reporte_id=%s",
                          (REPORTE,)).fetchone()[0] == 1


def test_normalizar_desde_el_laboratorio(imagen):
    from test_bloque_b5 import ClienteFalso
    iid, c = imagen
    interprete.guardar(interprete.interpretar(iid, cliente=ClienteFalso(), doble=False))
    r = c.post(f"/laboratorio/{iid}/normalizar", follow_redirects=False)
    assert r.status_code == 303
    e = ensayos(iid, "normalizar")
    assert e and e[0][1] is False


# =============================================================== pantalla
def test_la_pantalla_paso_a_paso_ensena_la_salida_cruda(imagen):
    iid, c = imagen
    c.post(f"/laboratorio/{iid}/leer",
           data={"modo": "demostracion", "bloque": "todos", "doble": "no"},
           follow_redirects=False)
    html = c.get(f"/laboratorio/{iid}").text
    assert "Lo que devolvió el modelo, tal cual" in html
    assert "bloques" in html, "No se ve el JSON que devolvió el modelo"


def test_la_pantalla_distingue_lo_que_escribe_de_lo_que_no(imagen):
    iid, c = imagen
    html = c.get(f"/laboratorio/{iid}").text
    assert "en seco" in html
    assert "no escribe nada" in html
    assert "sí escribe" in html.lower() or "sí escribe" in html


def test_una_imagen_inexistente_da_404():
    c, _ = entrar("pr_root")
    assert c.get("/laboratorio/99999999", follow_redirects=False).status_code == 404


def test_cada_paso_queda_en_auditoria(imagen):
    iid, c = imagen
    with db() as cx:
        antes = cx.execute("SELECT count(*) FROM app.auditoria "
                           "WHERE accion LIKE 'laboratorio_%'").fetchone()[0]
    c.post(f"/laboratorio/{iid}/leer",
           data={"modo": "demostracion", "bloque": "todos", "doble": "no"},
           follow_redirects=False)
    with db() as cx:
        despues = cx.execute("SELECT count(*) FROM app.auditoria "
                             "WHERE accion LIKE 'laboratorio_%'").fetchone()[0]
    assert despues > antes
