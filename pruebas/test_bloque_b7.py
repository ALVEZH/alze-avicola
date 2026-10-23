"""
Pruebas de B7 — indicador de calidad de foto.

Es la evidencia para P-25. Lo que importa: que la medición técnica no
dependa del modelo (y por tanto no cueste), que una foto marcada a mano
como ilegible cuente con nombre y apellido, y que ninguna foto se rechace
por estos números — solo se marque.
"""
import io
import os
import sys

import pytest

sys.path.insert(0, "/opt/avicola/app")

from test_bloque_a import BASE, db, entrar, usuarios_de_prueba  # noqa: E402,F401
from test_bloque_b5 import ClienteFalso, REPORTE, limpiar_todo  # noqa: E402


def foto(texto="X", tam=(1600, 1200), ruido=True):
    """Una foto con contenido: si fuera lisa, la nitidez sería cero de verdad."""
    from PIL import Image, ImageDraw
    im = Image.new("RGB", tam, "white")
    d = ImageDraw.Draw(im)
    if ruido:
        for y in range(0, tam[1], 7):
            d.line([(0, y), (tam[0], y)], fill=(20, 20, 20), width=2)
        d.text((30, 30), texto * 30, fill="black")
    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=92)
    return buf.getvalue()


def cargar(datos):
    import hashlib
    huella = hashlib.sha256(datos).hexdigest()
    borrar(huella)
    c, _ = entrar("pr_oper")
    r = c.post("/imagenes/cargar",
               files={"archivos": ("reporte.jpg", io.BytesIO(datos), "image/jpeg")},
               follow_redirects=False)
    assert r.status_code == 303
    with db() as cx:
        return cx.execute("SELECT imagen_id FROM alze.imagen WHERE huella=%s",
                          (huella,)).fetchone()[0], huella


def borrar(huella):
    with db() as cx:
        f = cx.execute("SELECT ruta FROM alze.imagen WHERE huella=%s", (huella,)).fetchone()
        cx.execute("DELETE FROM alze.interpretacion WHERE imagen_id IN "
                   "(SELECT imagen_id FROM alze.imagen WHERE huella=%s)", (huella,))
        cx.execute("DELETE FROM alze.imagen WHERE huella=%s", (huella,))
    if f and os.path.isfile(f[0]):
        os.chmod(f[0], 0o600)
        os.remove(f[0])


# ================================================================ medición
def test_la_medicion_no_necesita_al_modelo():
    """Si medir costara una llamada, no se podría medir todo lo que entra."""
    import medicion
    ancho, alto, nitidez = medicion.medir_imagen(foto(tam=(1600, 1200)))
    assert (ancho, alto) == (1600, 1200)
    assert nitidez is not None and nitidez > 0


def test_una_foto_lisa_da_nitidez_casi_cero():
    import medicion
    _, _, nitidez = medicion.medir_imagen(foto(tam=(800, 600), ruido=False))
    assert nitidez is not None and nitidez < 3, "Una hoja en blanco no tiene bordes que medir"


def test_una_foto_con_trazo_da_mas_nitidez_que_una_lisa():
    import medicion
    _, _, lisa = medicion.medir_imagen(foto(tam=(800, 600), ruido=False))
    _, _, con_trazo = medicion.medir_imagen(foto(tam=(800, 600), ruido=True))
    assert con_trazo > lisa


def test_un_archivo_que_no_abre_devuelve_nulos_no_ceros():
    """Un cero diría «foto pésima»; el null dice «no se pudo medir». No es lo mismo."""
    import medicion
    assert medicion.medir_imagen(b"esto no es una imagen") == (None, None, None)


def test_la_foto_se_mide_al_recibirla():
    datos = foto("recibir")
    iid, huella = cargar(datos)
    try:
        with db() as cx:
            f = cx.execute("SELECT ancho, alto, nitidez FROM alze.imagen WHERE imagen_id=%s",
                           (iid,)).fetchone()
        assert f[0] == 1600 and f[1] == 1200
        assert f[2] is not None, "La foto entró sin medirse"
    finally:
        borrar(huella)


# ================================================================== vista
def test_la_vista_clasifica_una_foto_sin_leer():
    datos = foto("sin-leer")
    iid, huella = cargar(datos)
    try:
        with db() as cx:
            f = cx.execute("SELECT resultado, megapixeles, discrepancias "
                           "FROM alze.v_calidad_foto WHERE imagen_id=%s", (iid,)).fetchone()
        assert f[0] == "sin leer"
        assert abs(float(f[1]) - 1.92) < 0.02, "1600x1200 son 1.92 MP"
        assert f[2] == 0
    finally:
        borrar(huella)


def test_una_foto_leida_sin_discrepancias_sale_legible():
    import interprete
    datos = foto("legible")
    iid, huella = cargar(datos)
    try:
        interprete.guardar(interprete.interpretar(iid, cliente=ClienteFalso(), doble=True))
        with db() as cx:
            f = cx.execute("SELECT resultado, discrepancias, encargado, unidad_id "
                           "FROM alze.v_calidad_foto WHERE imagen_id=%s", (iid,)).fetchone()
        assert f[0] == "legible" and f[1] == 0
        assert f[2] == "J. Pérez", "El encargado sale del encabezado del papel"
        assert f[3] == "S03"
    finally:
        limpiar_todo(huella)


def test_una_foto_con_discrepancias_sale_con_dudas():
    import interprete
    datos = foto("dudosa")
    iid, huella = cargar(datos)
    try:
        interprete.guardar(interprete.interpretar(
            iid, cliente=ClienteFalso(variar={"produccion": ("blanco_cajas", "71")}), doble=True))
        with db() as cx:
            f = cx.execute("SELECT resultado, discrepancias FROM alze.v_calidad_foto "
                           "WHERE imagen_id=%s", (iid,)).fetchone()
        assert f[0] == "con dudas" and f[1] >= 1
    finally:
        limpiar_todo(huella)


# ========================================================= marcar a mano
def test_marcar_una_foto_como_ilegible():
    datos = foto("no-se-lee")
    iid, huella = cargar(datos)
    try:
        c, _ = entrar("pr_oper")
        r = c.post(f"/imagenes/{iid}/ilegible", data={"nota": "salió toda movida"},
                   follow_redirects=False)
        assert r.status_code == 303
        with db() as cx:
            f = cx.execute("SELECT estado, nota FROM alze.imagen WHERE imagen_id=%s",
                           (iid,)).fetchone()
            v = cx.execute("SELECT resultado FROM alze.v_calidad_foto WHERE imagen_id=%s",
                           (iid,)).fetchone()[0]
        assert f[0] == "ilegible" and f[1] == "salió toda movida"
        assert v == "ilegible"
    finally:
        borrar(huella)


def test_marcar_ilegible_queda_con_nombre_y_apellido():
    """Es un juicio de una persona, no de la máquina: tiene que quedar quién."""
    datos = foto("auditada")
    iid, huella = cargar(datos)
    try:
        with db() as cx:
            antes = cx.execute("SELECT count(*) FROM app.auditoria "
                               "WHERE accion='imagen_ilegible'").fetchone()[0]
        c, _ = entrar("pr_oper")
        c.post(f"/imagenes/{iid}/ilegible", follow_redirects=False)
        with db() as cx:
            f = cx.execute("""SELECT usuario_txt FROM app.auditoria
                              WHERE accion='imagen_ilegible' ORDER BY auditoria_id DESC
                              LIMIT 1""").fetchone()
            despues = cx.execute("SELECT count(*) FROM app.auditoria "
                                 "WHERE accion='imagen_ilegible'").fetchone()[0]
        assert despues == antes + 1 and f[0] == "pr_oper"
    finally:
        borrar(huella)


def test_no_se_puede_marcar_ilegible_una_foto_que_ya_dio_reporte():
    import interprete
    datos = foto("ya-procesada")
    iid, huella = cargar(datos)
    try:
        interprete.guardar(interprete.interpretar(iid, cliente=ClienteFalso(), doble=False))
        c, _ = entrar("pr_oper")
        c.post(f"/imagenes/{iid}/ilegible", follow_redirects=False)
        with db() as cx:
            estado = cx.execute("SELECT estado FROM alze.imagen WHERE imagen_id=%s",
                                (iid,)).fetchone()[0]
        assert estado == "procesada", "Una foto que ya produjo un reporte no se puede desdecir así"
    finally:
        limpiar_todo(huella)


def test_consulta_no_puede_marcar_ilegible():
    datos = foto("permiso")
    iid, huella = cargar(datos)
    try:
        c, _ = entrar("pr_cons")
        assert c.post(f"/imagenes/{iid}/ilegible", follow_redirects=False).status_code == 403
    finally:
        borrar(huella)


# =============================================================== pantalla
def test_la_pantalla_de_calidad_abre():
    c, _ = entrar("pr_cons")
    r = c.get("/calidad", follow_redirects=False)
    assert r.status_code == 200
    assert "Por encargado" in r.text and "Por unidad" in r.text


def test_la_pantalla_explica_que_no_rechaza_fotos():
    c, _ = entrar("pr_oper")
    html = c.get("/calidad").text
    assert "solo se marca" in html.lower()
    assert "no puede enseñar" in html, "Tiene que decir qué parte NO hace el sistema (P-25)"


def test_la_pantalla_separa_calidad_tecnica_de_calidad_de_lectura():
    c, _ = entrar("pr_oper")
    html = c.get("/calidad").text
    assert "calidad técnica" in html.lower() and "calidad de lectura" in html.lower()


def test_una_foto_marcada_ilegible_aparece_contra_quien_la_mando():
    datos = foto("contra-quien")
    iid, huella = cargar(datos)
    try:
        c, _ = entrar("pr_oper")
        c.post(f"/imagenes/{iid}/ilegible", follow_redirects=False)
        html = c.get("/calidad").text
        assert "pr_oper" in html or "(sin identificar)" in html
    finally:
        borrar(huella)


def test_medir_las_viejas_requiere_permiso():
    c, _ = entrar("pr_cons")
    assert c.post("/calidad/medir", follow_redirects=False).status_code == 403


def test_medir_las_viejas_no_truena_sin_pendientes():
    c, _ = entrar("pr_oper")
    r = c.post("/calidad/medir", follow_redirects=False)
    assert r.status_code == 303


def test_los_umbrales_son_configurables():
    with db() as cx:
        claves = {r[0] for r in cx.execute(
            "SELECT clave FROM app.configuracion WHERE grupo='Calidad de foto'").fetchall()}
    assert {"calidad.megapixeles_min", "calidad.nitidez_min", "calidad.dudas_max"} <= claves


def test_el_manual_documenta_la_calidad_de_foto():
    c, _ = entrar("pr_cons")
    html = c.get("/manual").text
    for frase in ("Calidad de foto", "no rechaza", "P-25"):
        assert frase in html, f"El manual no explica: {frase}"
