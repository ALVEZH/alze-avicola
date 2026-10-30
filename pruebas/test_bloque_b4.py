"""
Pruebas de B4 — receptor de imágenes.
Lo que importa de verdad: que la misma foto reenviada no se procese dos
veces, que el original quede intacto, y que una falla del webhook nunca
pierda la imagen sin dejar rastro.
"""
import base64
import hashlib
import io
import os
import sys

import httpx
import pytest

sys.path.insert(0, "/opt/avicola/app")

from test_bloque_a import BASE, db, entrar, usuarios_de_prueba  # noqa: E402,F401

# JPEG mínimo válido (empieza con la firma FF D8 FF)
JPEG = bytes.fromhex("ffd8ffe000104a46494600010100000100010000ffdb004300"
                     "0806060706050806070709090808") + b"\x00" * 200 + b"\xff\xd9"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 120


def foto(sufijo=b""):
    """Una imagen distinta por prueba, para no chocar con la deduplicación."""
    return JPEG + sufijo


def limpiar(huella):
    with db() as cx:
        f = cx.execute("SELECT ruta FROM alze.imagen WHERE huella=%s", (huella,)).fetchone()
        cx.execute("DELETE FROM alze.imagen WHERE huella=%s", (huella,))
    if f and os.path.isfile(f[0]):
        os.chmod(f[0], 0o600); os.remove(f[0])


def huella_de(datos):
    return hashlib.sha256(datos).hexdigest()


def _config(clave):
    with db() as cx:
        r = cx.execute("SELECT valor FROM app.configuracion WHERE clave=%s", (clave,)).fetchone()
    return r[0] if r else None


def webhook(**kw):
    """
    Al receptor como lo llama Evolution: con su token, si hay uno configurado.
    Sin esto, en cuanto el webhook se configuró de verdad (30-oct-2026) todas
    estas pruebas empezaron a recibir 401 y a probar nada.
    """
    token = _config("evolution.webhook_token")
    if token:
        kw.setdefault("headers", {})["x-alze-token"] = token
    return httpx.post(f"{BASE}/webhook/evolution", timeout=30, **kw)


def grupo():
    """El grupo del que se aceptan fotos; con el filtro puesto, uno inventado se ignora."""
    return _config("evolution.grupo_jid") or "123@g.us"


def payload(datos, jid=None, mid="MSG1"):
    return {"event": "messages.upsert", "instance": "ALZE BOT",
            "data": {"key": {"remoteJid": jid or grupo(), "fromMe": False, "id": mid},
                     "pushName": "Encargado S03",
                     "message": {"imageMessage": {"mimetype": "image/jpeg"},
                                 "base64": base64.b64encode(datos).decode()}}}


# ============================================================== el webhook
def test_el_webhook_guarda_la_imagen():
    datos = foto(b"webhook-1")
    limpiar(huella_de(datos))
    try:
        r = webhook(json=payload(datos))
        assert r.status_code == 200, r.text
        assert r.json()["accion"] == "guardada"
        with db() as cx:
            f = cx.execute("""SELECT origen, remitente, grupo_jid, estado, bytes
                              FROM alze.imagen WHERE huella=%s""", (huella_de(datos),)).fetchone()
        assert f[0] == "webhook" and f[1] == "Encargado S03"
        assert f[3] == "recibida", "Debe quedar pendiente de identificar, no procesada"
        assert f[4] == len(datos)
    finally:
        limpiar(huella_de(datos))


def test_la_misma_foto_reenviada_no_se_duplica():
    """El caso real: 9 de las 65 fotos de la carpeta eran copias exactas."""
    datos = foto(b"duplicada")
    limpiar(huella_de(datos))
    try:
        r1 = webhook(json=payload(datos, mid="A"))
        r2 = webhook(json=payload(datos, mid="B"))
        assert r1.json()["accion"] == "guardada"
        assert r2.json()["accion"] == "duplicada"
        with db() as cx:
            n = cx.execute("SELECT count(*) FROM alze.imagen WHERE huella=%s",
                           (huella_de(datos),)).fetchone()[0]
        assert n == 1
    finally:
        limpiar(huella_de(datos))


def test_el_original_queda_de_solo_lectura():
    datos = foto(b"inmutable")
    limpiar(huella_de(datos))
    try:
        webhook(json=payload(datos))
        with db() as cx:
            ruta = cx.execute("SELECT ruta FROM alze.imagen WHERE huella=%s",
                              (huella_de(datos),)).fetchone()[0]
        assert os.path.isfile(ruta)
        assert open(ruta, "rb").read() == datos, "El archivo guardado no es idéntico al recibido"
        assert not (os.stat(ruta).st_mode & 0o200), "El original quedó escribible"
    finally:
        limpiar(huella_de(datos))


def test_ignora_lo_que_no_es_del_grupo():
    datos = foto(b"privado")
    limpiar(huella_de(datos))
    try:
        r = webhook(json=payload(datos, jid="5215512345678@s.whatsapp.net"))
        assert r.json()["accion"] == "ignorado"
        with db() as cx:
            n = cx.execute("SELECT count(*) FROM alze.imagen WHERE huella=%s",
                           (huella_de(datos),)).fetchone()[0]
        assert n == 0
    finally:
        limpiar(huella_de(datos))


def test_ignora_mensajes_sin_imagen():
    r = webhook(json={
        "event": "messages.upsert",
        "data": {"key": {"remoteJid": grupo(), "id": "X"},
                 "message": {"conversation": "buenas tardes"}}})
    assert r.json()["accion"] == "ignorado"


def test_ignora_otros_eventos():
    r = webhook(json={"event": "connection.update", "data": {}})
    assert r.json()["accion"] == "ignorado"


def test_un_cuerpo_ilegible_no_tumba_el_receptor():
    r = webhook(content=b"esto no es json", headers={"content-type": "application/json"})
    assert r.status_code == 400
    assert httpx.get(f"{BASE}/salud", timeout=20).json()["ok"] is True


def test_una_imagen_falsa_se_rechaza_con_aviso():
    """Un archivo que no es imagen no debe guardarse en silencio."""
    r = webhook(json=payload(b"no soy una imagen" * 60))
    assert r.status_code == 202
    assert "imagen" in r.json()["motivo"].lower()


def test_el_webhook_deja_rastro_en_auditoria():
    datos = foto(b"auditado")
    limpiar(huella_de(datos))
    try:
        with db() as cx:
            antes = cx.execute("SELECT count(*) FROM app.auditoria "
                               "WHERE entidad='webhook'").fetchone()[0]
        webhook(json=payload(datos))
        with db() as cx:
            despues = cx.execute("SELECT count(*) FROM app.auditoria "
                                 "WHERE entidad='webhook'").fetchone()[0]
        assert despues > antes
    finally:
        limpiar(huella_de(datos))


def test_actualiza_el_ultimo_contacto():
    webhook(json={"event": "connection.update", "data": {}})
    with db() as cx:
        v = cx.execute("SELECT valor FROM app.configuracion "
                       "WHERE clave='evolution.ultimo_contacto'").fetchone()[0]
    assert v, "No se registró el último contacto con Evolution"


# ==================================================================== token
def test_con_token_configurado_se_exige():
    # Se regresa el token que había. Antes se dejaba en NULL y, con el webhook
    # ya configurado, correr la suite le quitaba el candado al receptor real
    # (pasó el 30-oct-2026).
    previo = _config("evolution.webhook_token")
    with db() as cx:
        cx.execute("""UPDATE app.configuracion SET valor='secreto-de-prueba'
                      WHERE clave='evolution.webhook_token'""")
    try:
        datos = foto(b"con-token")
        limpiar(huella_de(datos))
        r = httpx.post(f"{BASE}/webhook/evolution", json=payload(datos), timeout=30)
        assert r.status_code == 401
        r2 = httpx.post(f"{BASE}/webhook/evolution", json=payload(datos),
                        headers={"x-alze-token": "secreto-de-prueba"}, timeout=30)
        assert r2.status_code == 200
        limpiar(huella_de(datos))
    finally:
        with db() as cx:
            cx.execute("UPDATE app.configuracion SET valor=%s "
                       "WHERE clave='evolution.webhook_token'", (previo,))


# ============================================================ carga manual
def test_carga_manual_como_respaldo():
    datos = foto(b"manual-1")
    limpiar(huella_de(datos))
    try:
        c, _ = entrar("pr_oper")
        r = c.post("/imagenes/cargar",
                   files={"archivos": ("reporte.jpg", io.BytesIO(datos), "image/jpeg")},
                   follow_redirects=False)
        assert r.status_code == 303
        with db() as cx:
            f = cx.execute("SELECT origen, recibida_por FROM alze.imagen WHERE huella=%s",
                           (huella_de(datos),)).fetchone()
        assert f[0] == "manual" and f[1] == "pr_oper"
    finally:
        limpiar(huella_de(datos))


def test_la_carga_manual_tambien_deduplica():
    datos = foto(b"manual-dup")
    limpiar(huella_de(datos))
    try:
        c, _ = entrar("pr_oper")
        for _ in range(2):
            c.post("/imagenes/cargar",
                   files={"archivos": ("r.jpg", io.BytesIO(datos), "image/jpeg")},
                   follow_redirects=False)
        with db() as cx:
            n = cx.execute("SELECT count(*) FROM alze.imagen WHERE huella=%s",
                           (huella_de(datos),)).fetchone()[0]
        assert n == 1
    finally:
        limpiar(huella_de(datos))


def test_consulta_no_puede_cargar():
    c, _ = entrar("pr_cons")
    r = c.post("/imagenes/cargar",
               files={"archivos": ("r.jpg", io.BytesIO(foto(b"x")), "image/jpeg")},
               follow_redirects=False)
    assert r.status_code == 403


def test_png_tambien_se_acepta():
    limpiar(huella_de(PNG))
    try:
        c, _ = entrar("pr_oper")
        c.post("/imagenes/cargar", files={"archivos": ("r.png", io.BytesIO(PNG), "image/png")},
               follow_redirects=False)
        with db() as cx:
            n = cx.execute("SELECT count(*) FROM alze.imagen WHERE huella=%s",
                           (huella_de(PNG),)).fetchone()[0]
        assert n == 1
    finally:
        limpiar(huella_de(PNG))


# ================================================================= pantalla
def test_la_pantalla_de_imagenes_abre():
    c, _ = entrar("pr_oper")
    r = c.get("/imagenes", follow_redirects=False)
    assert r.status_code == 200
    assert "webhook/evolution" in r.text, "Debe decir a dónde apuntar Evolution"


def test_avisa_cuando_no_hay_grupo_configurado():
    c, _ = entrar("pr_oper")
    html = c.get("/imagenes").text
    assert "grupo" in html.lower()


def test_descartar_una_imagen():
    datos = foto(b"descartable")
    limpiar(huella_de(datos))
    try:
        c, _ = entrar("pr_oper")
        c.post("/imagenes/cargar", files={"archivos": ("r.jpg", io.BytesIO(datos), "image/jpeg")},
               follow_redirects=False)
        with db() as cx:
            iid = cx.execute("SELECT imagen_id FROM alze.imagen WHERE huella=%s",
                             (huella_de(datos),)).fetchone()[0]
        c.post(f"/imagenes/{iid}/descartar", data={"nota": "borrosa"}, follow_redirects=False)
        with db() as cx:
            estado = cx.execute("SELECT estado FROM alze.imagen WHERE imagen_id=%s",
                                (iid,)).fetchone()[0]
        assert estado == "descartada"
    finally:
        limpiar(huella_de(datos))


def test_servir_una_imagen_inexistente_da_404():
    c, _ = entrar("pr_oper")
    assert c.get("/imagenes/99999999/archivo", follow_redirects=False).status_code == 404
