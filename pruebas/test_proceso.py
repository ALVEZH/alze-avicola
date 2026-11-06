"""
Prueba de proceso — un día completo, de la foto a la firma.

Esta es la que faltaba. Las demás prueban piezas; esta recorre el camino
**por la interfaz**, como lo haría una persona: entra la foto, se interpreta,
se coteja, se cierra el día, y el dato aparece firmado en el tablero, en el
reporte y en el Excel.

Si un día el sistema queda «verde pieza por pieza» pero el recorrido se rompe
en alguna costura, esta prueba es la que se entera.

No consume plan: la lectura del modelo se hace con el cliente falso de B5.
"""
import base64
import hashlib
import io
import os
import sys
from datetime import date

import httpx
import openpyxl
import pytest

sys.path.insert(0, "/opt/avicola/app")
os.environ.setdefault("AVICOLA_DB_DSN", next(
    l.split("=", 1)[1].strip() for l in open("/opt/avicola/.env", encoding="utf-8")
    if l.startswith("AVICOLA_DB_DSN=")))

import interprete  # noqa: E402
import normalizador  # noqa: E402
from test_bloque_a import BASE, db, entrar, usuarios_de_prueba  # noqa: E402,F401
from test_bloque_b5 import REPORTE, ClienteFalso, limpiar_todo  # noqa: E402
from test_bloque_b7 import foto  # noqa: E402

DIA = date(2026, 1, 2)      # la fecha que trae el cliente falso
FACTS = ("fact_produccion", "fact_existencia", "fact_alimento_caseta",
         "fact_alimento_silo", "fact_envases")


@pytest.fixture
def dia_en_blanco():
    """Deja el día de prueba sin rastro, antes y después."""
    def limpiar():
        canonica = f"/opt/avicola/datos/imagenes/canonicas/{REPORTE}.jpg"
        if os.path.isfile(canonica):
            os.chmod(canonica, 0o600)
            os.remove(canonica)
        with db() as cx:
            cx.execute("DELETE FROM alze.cierre_dia WHERE fecha=%s", (DIA,))
            cx.execute("DELETE FROM alze.validacion_control WHERE reporte_id=%s", (REPORTE,))
        limpiar_todo()
    limpiar()
    yield
    limpiar()


def test_un_dia_completo_de_la_foto_a_la_firma(dia_en_blanco):
    """
    El recorrido entero, por donde lo haría una persona. Cada paso comprueba
    que el sistema quedó como debe antes de pasar al siguiente.
    """
    datos = foto("proceso-completo")
    huella = hashlib.sha256(datos).hexdigest()
    limpiar_todo(huella)
    canonica = f"/opt/avicola/datos/imagenes/canonicas/{REPORTE}.jpg"

    try:
        # ---- 1 · llega la foto por el webhook, como del grupo real ----
        from test_bloque_b4 import grupo, webhook
        r = webhook(json={
            "event": "messages.upsert", "instance": "ALZE BOT",
            "data": {"key": {"remoteJid": grupo(), "fromMe": False, "id": "PROC1"},
                     "pushName": "Encargado de la prueba",
                     "message": {"imageMessage": {"mimetype": "image/jpeg"},
                                 "base64": base64.b64encode(datos).decode()}}})
        assert r.json()["accion"] == "guardada", "El receptor no aceptó la foto"

        with db() as cx:
            iid, estado, ruta = cx.execute(
                "SELECT imagen_id, estado, ruta FROM alze.imagen WHERE huella=%s",
                (huella,)).fetchone()
        assert estado == "recibida", "El receptor no debe interpretar"
        assert open(ruta, "rb").read() == datos, "El original no quedó idéntico"

        # ---- 2 · el modelo la lee y produce un reporte provisional ----
        lectura = interprete.interpretar(iid, cliente=ClienteFalso(), doble=True)
        assert interprete.guardar(lectura)["ok"] is True
        normalizador.normalizar([REPORTE])

        with db() as cx:
            estado_rep = cx.execute("SELECT estado FROM alze.reporte WHERE reporte_id=%s",
                                    (REPORTE,)).fetchone()[0]
        assert estado_rep == "transcrito", "Lo que produce la máquina nace provisional"

        # ---- 3 · aparece en el día a día, pendiente de cotejar ----
        c, _ = entrar("pr_oper")
        html = c.get(f"/dia/{DIA}").text
        assert REPORTE in html and "pendiente" in html

        # ---- 4 · una persona lo coteja ----
        r = c.post(f"/dia/{DIA}/ok/{REPORTE}",
                   data={"aun_con_errores": "1", "nota": "cotejado en la prueba de proceso"},
                   follow_redirects=False)
        assert r.status_code == 303
        with db() as cx:
            cotejado, estado_rep = cx.execute(
                "SELECT cotejado_en, estado FROM alze.reporte WHERE reporte_id=%s",
                (REPORTE,)).fetchone()
        assert cotejado is not None, "No quedó cotejado"
        assert estado_rep != "validado", "Cotejar NO puede firmar"

        # ---- 5 · se cierra el día y se firma ----
        with db() as cx:
            persona = cx.execute("SELECT persona_id FROM app.persona WHERE activa "
                                 "LIMIT 1").fetchone()
        assert persona, "Hace falta al menos una persona en el catálogo para firmar"
        r = c.post(f"/dia/{DIA}/cerrar",
                   data={"persona_id": persona[0], "nota": "prueba de proceso"},
                   follow_redirects=False)
        assert r.status_code == 303 and f"/reporte/dia/{DIA}" in r.headers["location"]

        with db() as cx:
            assert cx.execute("SELECT estado FROM alze.reporte WHERE reporte_id=%s",
                              (REPORTE,)).fetchone()[0] == "validado"
            for t in FACTS:
                sin_firmar = cx.execute(
                    f"SELECT count(*) FROM alze.{t} WHERE reporte_id=%s AND vigente "
                    "AND estado <> 'validado'", (REPORTE,)).fetchone()[0]
                assert sin_firmar == 0, f"{t} quedó sin firmar"
            firma = cx.execute("SELECT usuario_txt, persona_id FROM alze.cierre_dia "
                               "WHERE fecha=%s", (DIA,)).fetchone()
        assert firma[0] == "pr_oper" and firma[1] == persona[0], "Falta el doble rastro"

        # ---- 6 · el dato aparece firmado en las tres salidas ----
        tablero = c.get(f"/tablero?fecha={DIA}").text
        assert "S03" in tablero
        assert "provisionales" not in tablero.lower() or "0 de" in tablero

        reporte = c.get(f"/reporte/dia/{DIA}").text
        assert "Reporte provisional" not in reporte, "El reporte sigue diciendo provisional"
        assert REPORTE in reporte

        x = c.get(f"/exportar/produccion.xlsx?unidad=S03&desde={DIA}&hasta={DIA}",
                  follow_redirects=False)
        assert x.status_code == 200 and x.content[:2] == b"PK"
        wb = openpyxl.load_workbook(io.BytesIO(x.content))
        org = wb["Origen del dato"]
        estados = {org.cell(row=f, column=4).value for f in range(2, org.max_row + 1)}
        assert estados == {"firmado"}, f"El Excel no dice firmado: {estados}"

        # ---- 7 · y ya no se puede pisar ----
        assert interprete.guardar(lectura)["ok"] is False, "El modelo pisó lo firmado"
        normalizador.normalizar([REPORTE])
        with db() as cx:
            assert cx.execute("SELECT estado FROM alze.reporte WHERE reporte_id=%s",
                              (REPORTE,)).fetchone()[0] == "validado"

    finally:
        if os.path.isfile(canonica):
            os.chmod(canonica, 0o600)
            os.remove(canonica)
        with db() as cx:
            cx.execute("DELETE FROM alze.cierre_dia WHERE fecha=%s", (DIA,))
            cx.execute("DELETE FROM alze.validacion_control WHERE reporte_id=%s", (REPORTE,))
        limpiar_todo(huella)


def test_la_cadena_hacia_atras_esta_completa(dia_en_blanco):
    """
    Del número del tablero hasta la foto del papel, sin saltos: cada eslabón
    tiene que poder señalar al siguiente.
    """
    datos = foto("cadena-atras")
    huella = hashlib.sha256(datos).hexdigest()
    limpiar_todo(huella)
    canonica = f"/opt/avicola/datos/imagenes/canonicas/{REPORTE}.jpg"
    try:
        c, _ = entrar("pr_oper")
        c.post("/imagenes/cargar",
               files={"archivos": ("r.jpg", io.BytesIO(datos), "image/jpeg")},
               follow_redirects=False)
        with db() as cx:
            iid = cx.execute("SELECT imagen_id FROM alze.imagen WHERE huella=%s",
                             (huella,)).fetchone()[0]
        interprete.guardar(interprete.interpretar(iid, cliente=ClienteFalso(), doble=False))
        normalizador.normalizar([REPORTE])

        with db() as cx:
            # indicador -> hecho
            hecho = cx.execute("""SELECT reporte_id FROM alze.fact_produccion
                                  WHERE reporte_id=%s AND vigente LIMIT 1""",
                               (REPORTE,)).fetchone()
            assert hecho, "El indicador no tiene hecho detrás"
            # hecho -> transcripción
            cruda = cx.execute("SELECT count(*) FROM alze.raw_produccion WHERE reporte_id=%s",
                               (REPORTE,)).fetchone()[0]
            assert cruda > 0, "El hecho no tiene transcripción detrás"
            # transcripción -> foto
            img = cx.execute("""SELECT i.ruta FROM alze.imagen i
                                WHERE i.reporte_id=%s""", (REPORTE,)).fetchone()
            assert img and os.path.isfile(img[0]), "La transcripción no tiene foto detrás"
            assert open(img[0], "rb").read() == datos, "La foto ya no es la original"
    finally:
        if os.path.isfile(canonica):
            os.chmod(canonica, 0o600)
            os.remove(canonica)
        limpiar_todo(huella)


def test_ninguna_pantalla_del_sistema_devuelve_error():
    """Barrido final: las 20 pantallas contra los 3 perfiles."""
    rutas = ["/", "/semana", "/reporte", "/tablero", "/tablero/pivote", "/dia", "/reportes", "/validacion",
             "/imagenes", "/interpretacion", "/tareas", "/calidad", "/alertas",
             "/exportar", "/catalogos", "/configuracion", "/usuarios", "/personas",
             "/roles", "/auditoria", "/bitacora", "/panel", "/manual", "/guia",
             "/wiki", "/laboratorio", "/reportes/publicados"]
    fallos = []
    for perfil in ("pr_root", "pr_oper", "pr_cons"):
        c, _ = entrar(perfil)
        for ruta in rutas:
            r = c.get(ruta, follow_redirects=False)
            if r.status_code not in (200, 301, 303, 403):
                fallos.append(f"{perfil} {ruta} -> {r.status_code}")
    assert not fallos, "Pantallas rotas: " + "; ".join(fallos)


def test_la_documentacion_se_puede_leer_desde_el_sitio():
    c, _ = entrar("pr_cons")
    assert c.get("/wiki", follow_redirects=False).status_code == 200
    for doc in ("ARQUITECTURA", "MODELO-DATOS", "ENDPOINTS", "REGLAS",
                "CONFIGURACION", "PERMISOS", "DESPLIEGUE"):
        r = c.get(f"/wiki/{doc}", follow_redirects=False)
        assert r.status_code == 200, f"{doc} no se puede leer"
        assert len(r.text) > 2000, f"{doc} salió casi vacío"


def test_el_catalogo_de_rutas_no_tiene_permisos_inventados():
    """Un permiso que ningún catálogo declara no se puede otorgar desde la interfaz."""
    import main
    with db() as cx:
        catalogo = {r[0] for r in cx.execute("SELECT permiso FROM app.permiso").fetchall()}
    exigidos = set()
    for ruta in main.app.routes:
        for dep in getattr(getattr(ruta, "dependant", None), "dependencies", []) or []:
            p = getattr(dep.call, "permiso_exigido", None)
            if p:
                exigidos.add(p)
    assert exigidos - catalogo == set(), f"Permisos inexistentes: {exigidos - catalogo}"
    assert len(exigidos) >= 15, "Sospechosamente pocas rutas protegidas"
