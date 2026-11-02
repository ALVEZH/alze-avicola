"""
Reportes publicados (sql_f8, 2026-11-02).

Victor pidió subir a la plataforma el reporte por semana de octubre. Lo que se
prueba: que ver/descargar es de «reportes.ver» y subir/retirar de
«reportes.publicar» —probado intentando saltárselo con el perfil más
restringido—, que sólo entran los tipos permitidos, que el nombre que alguien
escribe no llega al disco y que retirar no borra el registro.
"""
import hashlib
import io
import os
import sys

import httpx

sys.path.insert(0, "/opt/avicola/app")

from test_bloque_a import BASE, db, entrar, usuarios_de_prueba  # noqa: E402,F401

CONTENIDO = b"PK\x03\x04 libro de prueba de reportes publicados " + os.urandom(16)


def limpiar(huella):
    with db() as cx:
        rutas = [r[0] for r in cx.execute(
            "SELECT ruta FROM app.reporte_publicado WHERE huella=%s", (huella,)).fetchall()]
        cx.execute("DELETE FROM app.reporte_publicado WHERE huella=%s", (huella,))
    for ruta in set(rutas):
        if os.path.isfile(ruta):
            os.chmod(ruta, 0o600)
            os.remove(ruta)


def publicar(c, nombre="prueba-semanal.xlsx", datos=CONTENIDO, titulo="Prueba semanal"):
    return c.post("/reportes/publicados", data={"titulo": titulo, "descripcion": "de prueba"},
                  files={"archivos": (nombre, io.BytesIO(datos), "application/octet-stream")},
                  follow_redirects=False)


def test_sin_sesion_no_se_ve_ni_se_descarga():
    r = httpx.get(f"{BASE}/reportes/publicados", follow_redirects=False, timeout=20)
    assert r.status_code == 303 and "/entrar" in r.headers["location"]
    r = httpx.get(f"{BASE}/reportes/publicados/1", follow_redirects=False, timeout=20)
    assert r.status_code == 303


def test_consulta_ve_pero_no_puede_publicar_ni_retirar():
    c, _ = entrar("pr_cons")
    r = c.get("/reportes/publicados", follow_redirects=False)
    assert r.status_code == 200 and "Publicar un archivo" not in r.text
    assert publicar(c).status_code == 403, "Consulta pudo publicar"
    assert c.post("/reportes/publicados/1/retirar", follow_redirects=False).status_code == 403


def test_operador_publica_y_consulta_descarga_el_mismo_archivo():
    huella = hashlib.sha256(CONTENIDO).hexdigest()
    limpiar(huella)
    try:
        c, _ = entrar("pr_oper")
        r = publicar(c)
        assert r.status_code == 303 and "1 archivo(s) publicados" in httpx.URL(
            r.headers["location"]).params["msg"]
        with db() as cx:
            aid, ruta = cx.execute("SELECT archivo_id, ruta FROM app.reporte_publicado "
                                   "WHERE huella=%s", (huella,)).fetchone()
        assert os.path.basename(ruta) == f"{huella}.xlsx", "En disco va por su huella"
        lector, _ = entrar("pr_cons")
        assert "Prueba semanal" in lector.get("/reportes/publicados").text
        d = lector.get(f"/reportes/publicados/{aid}", follow_redirects=False)
        assert d.status_code == 200 and d.content == CONTENIDO
        assert "prueba-semanal.xlsx" in d.headers.get("content-disposition", "")
    finally:
        limpiar(huella)


def test_un_tipo_no_permitido_se_rechaza():
    datos = b"MZ no soy un reporte" + os.urandom(8)
    huella = hashlib.sha256(datos).hexdigest()
    try:
        c, _ = entrar("pr_oper")
        r = publicar(c, nombre="virus.exe", datos=datos)
        msg = httpx.URL(r.headers["location"]).params["msg"]
        assert "0 archivo(s) publicados" in msg and "virus.exe" in msg
        with db() as cx:
            assert cx.execute("SELECT count(*) FROM app.reporte_publicado WHERE huella=%s",
                              (huella,)).fetchone()[0] == 0
    finally:
        limpiar(huella)


def test_el_nombre_que_se_escribe_no_llega_al_disco():
    datos = CONTENIDO + b"ruta"
    huella = hashlib.sha256(datos).hexdigest()
    limpiar(huella)
    try:
        c, _ = entrar("pr_oper")
        publicar(c, nombre="../../../etc/cron.d/reporte.xlsx", datos=datos)
        with db() as cx:
            nombre, ruta = cx.execute("SELECT nombre, ruta FROM app.reporte_publicado "
                                      "WHERE huella=%s", (huella,)).fetchone()
        assert nombre == "reporte.xlsx"
        assert ruta.startswith("/opt/avicola/datos/reportes/") and ".." not in ruta
    finally:
        limpiar(huella)


def test_retirar_lo_quita_de_la_lista_pero_no_borra_el_registro():
    datos = CONTENIDO + b"retirar"
    huella = hashlib.sha256(datos).hexdigest()
    limpiar(huella)
    try:
        c, _ = entrar("pr_oper")
        publicar(c, datos=datos, titulo="Para retirar")
        with db() as cx:
            aid = cx.execute("SELECT archivo_id FROM app.reporte_publicado WHERE huella=%s",
                             (huella,)).fetchone()[0]
        r = c.post(f"/reportes/publicados/{aid}/retirar", follow_redirects=False)
        assert r.status_code == 303
        assert "Para retirar" not in c.get("/reportes/publicados").text
        assert c.get(f"/reportes/publicados/{aid}", follow_redirects=False).status_code == 404
        with db() as cx:
            activo, quien = cx.execute("SELECT activo, retirado_por FROM app.reporte_publicado "
                                       "WHERE archivo_id=%s", (aid,)).fetchone()
        assert activo is False and quien == "pr_oper"
    finally:
        limpiar(huella)


def test_la_pantalla_esta_en_el_menu():
    c, _ = entrar("pr_cons")
    assert 'href="/reportes/publicados"' in c.get("/tablero").text
