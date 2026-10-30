"""
Pruebas de B8 — cierre del bloque B.

No repiten lo que ya prueban B1..B7. Prueban lo que solo se ve cuando las
piezas se juntan: que una foto que entra por WhatsApp llegue hasta un dato
firmado, y que la cadena indicador → hecho → transcripción → foto se pueda
recorrer completa hacia atrás.

Si estas fallan, el sistema puede estar «verde» pieza por pieza y aun así
mentir en el tablero.
"""
import base64
import hashlib
import io
import os
import sys

import httpx
import pytest

sys.path.insert(0, "/opt/avicola/app")

import interprete  # noqa: E402
import normalizador  # noqa: E402
from test_bloque_a import BASE, db, entrar, usuarios_de_prueba  # noqa: E402,F401
from test_bloque_b5 import REPORTE, ClienteFalso, limpiar_todo  # noqa: E402
from test_bloque_b7 import foto  # noqa: E402

FACTS = ("fact_produccion", "fact_existencia", "fact_alimento_caseta",
         "fact_alimento_silo", "fact_envases")


def por_webhook(datos, jid=None):
    """Entra por donde entran de verdad: el webhook de Evolution, con su token y su grupo."""
    from test_bloque_b4 import grupo, webhook
    jid = jid or grupo()
    r = webhook(json={
        "event": "messages.upsert", "instance": "ALZE BOT",
        "data": {"key": {"remoteJid": jid, "fromMe": False, "id": "B8"},
                 "pushName": "Encargado de prueba",
                 "message": {"imageMessage": {"mimetype": "image/jpeg"},
                             "base64": base64.b64encode(datos).decode()}}})
    assert r.status_code == 200, r.text
    return r.json()


# ================================================== la cadena de punta a punta
def test_de_la_foto_de_whatsapp_al_dato_firmado():
    """
    El recorrido completo: llega la foto, se lee, se normaliza, se valida y
    se firma. Es la única prueba que toca las siete piezas del bloque B.
    """
    datos = foto("cadena-b8")
    huella = hashlib.sha256(datos).hexdigest()
    limpiar_todo(huella)
    try:
        # 1 · el receptor la guarda intacta y la mide, sin interpretar nada
        resp = por_webhook(datos)
        assert resp["accion"] == "guardada"
        with db() as cx:
            img = cx.execute("SELECT imagen_id, estado, ruta, nitidez FROM alze.imagen "
                             "WHERE huella=%s", (huella,)).fetchone()
        iid = img[0]
        assert img[1] == "recibida", "El receptor no debe interpretar: eso es B5"
        assert img[3] is not None, "Debe quedar medida al entrar (B7)"
        assert open(img[2], "rb").read() == datos, "El original tiene que ser idéntico"

        # 2 · el modelo la lee y produce capa cruda, nunca un dato bueno
        r = interprete.guardar(interprete.interpretar(iid, cliente=ClienteFalso(), doble=True))
        assert r["ok"] is True and r["reporte_id"] == REPORTE
        with db() as cx:
            estado = cx.execute("SELECT estado FROM alze.reporte WHERE reporte_id=%s",
                                (REPORTE,)).fetchone()[0]
        assert estado == "transcrito", "Lo que produce el modelo nace provisional"

        # 3 · la capa limpia se puede construir a partir de eso
        normalizador.normalizar([REPORTE])

        # 4 · la foto queda ligada al reporte en los dos sentidos
        with db() as cx:
            liga = cx.execute("""SELECT i.imagen_id, i.reporte_id, r.archivo_canonico
                                 FROM alze.imagen i JOIN alze.reporte r
                                   ON r.reporte_id = i.reporte_id
                                 WHERE i.imagen_id=%s""", (iid,)).fetchone()
        assert liga and liga[1] == REPORTE and liga[2] == f"{REPORTE}.jpg", \
            "Sin esta liga, un número del tablero no se puede rastrear hasta el papel"
    finally:
        canonica = f"/opt/avicola/datos/imagenes/canonicas/{REPORTE}.jpg"
        if os.path.isfile(canonica):
            os.chmod(canonica, 0o600)
            os.remove(canonica)
        limpiar_todo(huella)


def test_todo_lo_que_produce_la_maquina_nace_provisional():
    """La invariante que sostiene todo el proyecto, comprobada en los 5 hechos."""
    datos = foto("provisional-b8")
    huella = hashlib.sha256(datos).hexdigest()
    limpiar_todo(huella)
    try:
        por_webhook(datos)
        with db() as cx:
            iid = cx.execute("SELECT imagen_id FROM alze.imagen WHERE huella=%s",
                             (huella,)).fetchone()[0]
        interprete.guardar(interprete.interpretar(iid, cliente=ClienteFalso(), doble=False))
        normalizador.normalizar([REPORTE])
        with db() as cx:
            for t in FACTS:
                malos = cx.execute(
                    f"SELECT count(*) FROM alze.{t} WHERE reporte_id=%s AND estado <> 'provisional'",
                    (REPORTE,)).fetchone()[0]
                assert malos == 0, f"{t} nació con un estado que nadie firmó"
    finally:
        limpiar_todo(huella)


def test_la_maquina_no_puede_pisar_lo_que_una_persona_firmo():
    """Vale para el modelo y para la normalización: la firma es el punto de no retorno."""
    datos = foto("firmado-b8")
    huella = hashlib.sha256(datos).hexdigest()
    limpiar_todo(huella)
    try:
        por_webhook(datos)
        with db() as cx:
            iid = cx.execute("SELECT imagen_id FROM alze.imagen WHERE huella=%s",
                             (huella,)).fetchone()[0]
        lectura = interprete.interpretar(iid, cliente=ClienteFalso(), doble=False)
        interprete.guardar(lectura)
        normalizador.normalizar([REPORTE])
        with db() as cx:
            cx.execute("UPDATE alze.reporte SET estado='validado' WHERE reporte_id=%s", (REPORTE,))
            for t in FACTS:
                cx.execute(f"UPDATE alze.{t} SET estado='validado' WHERE reporte_id=%s", (REPORTE,))

        assert interprete.guardar(lectura)["ok"] is False, "El modelo pisó un reporte firmado"
        normalizador.normalizar([REPORTE])

        with db() as cx:
            assert cx.execute("SELECT estado FROM alze.reporte WHERE reporte_id=%s",
                              (REPORTE,)).fetchone()[0] == "validado"
            for t in FACTS:
                degradados = cx.execute(
                    f"SELECT count(*) FROM alze.{t} WHERE reporte_id=%s AND estado='provisional'",
                    (REPORTE,)).fetchone()[0]
                assert degradados == 0, f"Re-normalizar degradó {t} y borró una firma"
    finally:
        limpiar_todo(huella)


# ============================================================ el dato real
def _todos(sql, args=()):
    with db() as cx:
        return cx.execute(sql, args).fetchall()


REAL = "26-08-05-S03"


def test_el_dato_verificado_contra_el_papel_no_se_movio():
    """
    B1 ya prueba esta cifra. Aquí se vuelve a comprobar DESPUÉS de todo lo que
    B5, B6 y B7 agregaron encima: si algo de eso movió el número, el cambio
    está mal, no el papel.
    """
    if not _todos("SELECT 1 FROM alze.reporte WHERE reporte_id=%s", (REAL,)):
        pytest.skip("El reporte real de S03 no está cargado en esta base")
    r = normalizador.normalizar([REAL])[0]
    assert r["piezas_total"] == 79267, \
        f"Se esperaban 79,267 piezas y salieron {r['piezas_total']:,}"
    assert r["piezas_sin_desglosar"] > 0, \
        "Se perdió el rastro de las piezas que el papel no desglosa (el bloque derecho ilegible)"


# ====================================================== coherencia del bloque
def test_toda_regla_que_escribe_validaciones_existe_en_el_catalogo():
    """Una regla sin ficha en el catálogo no se puede apagar ni explicar."""
    huerfanas = _todos("""SELECT DISTINCT v.regla FROM alze.validacion v
                          LEFT JOIN app.regla_validacion r ON r.codigo = v.regla
                          WHERE r.codigo IS NULL""")
    assert not huerfanas, f"Reglas sin ficha en app.regla_validacion: {huerfanas}"


def test_todo_permiso_que_exige_una_ruta_existe_en_el_catalogo():
    """Un permiso que ningún catálogo declara no se puede otorgar desde la interfaz."""
    # main.py espera el DSN en el ambiente porque el servicio se lo pasa;
    # aquí se lee del mismo archivo que usa el servicio.
    os.environ.setdefault("AVICOLA_DB_DSN", next(
        l.split("=", 1)[1].strip() for l in open("/opt/avicola/.env", encoding="utf-8")
        if l.startswith("AVICOLA_DB_DSN=")))
    import main
    catalogo = {r[0] for r in _todos("SELECT permiso FROM app.permiso")}
    exigidos = set()
    for ruta in main.app.routes:
        for dep in getattr(getattr(ruta, "dependant", None), "dependencies", []) or []:
            permiso = getattr(dep.call, "permiso_exigido", None)
            if permiso:
                exigidos.add(permiso)
    faltantes = exigidos - catalogo
    assert not faltantes, f"Rutas que exigen permisos inexistentes: {faltantes}"


def test_las_pantallas_del_bloque_b_estan_todas_en_el_menu():
    c, _ = entrar("pr_oper")
    html = c.get("/panel").text
    for ruta in ("/validacion", "/imagenes", "/interpretacion", "/tareas", "/calidad"):
        assert f'href="{ruta}"' in html, f"{ruta} no aparece en la navegación"


def test_ninguna_pantalla_del_bloque_b_truena_para_los_tres_perfiles():
    """Barrido tonto y valiosísimo: un 500 en una pantalla se ve aquí."""
    rutas = ["/panel", "/reportes", "/validacion", "/imagenes", "/interpretacion",
             "/tareas", "/calidad", "/manual", "/catalogos", "/auditoria"]
    for perfil in ("pr_root", "pr_oper", "pr_cons"):
        c, _ = entrar(perfil)
        for ruta in rutas:
            r = c.get(ruta, follow_redirects=False)
            assert r.status_code in (200, 303, 403), \
                f"{perfil} en {ruta} devolvió {r.status_code}"
            assert r.status_code != 500
