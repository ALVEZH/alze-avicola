"""
Lo que vigila al cotejo no lo lee ni lo maneja quien coteja (plan de alertas, fase 6, 21-dic-2026).

Nace de la prueba como usuario del 21-dic: escribiendo la dirección a mano, Consulta y Operador leían el resumen de
Dirección (con cada patrón: sección, caseta, cifra y fechas), y Operador corría la medición de patrones desde Tareas
aunque la pantalla de patrones se la negaba. La pantalla de patrones promete «sólo la ve Dirección»: un control vale en
todas las rutas o no vale.

SÓLO CONTRA EL ENSAYO: escribe un envío de prueba en la historia y lo borra al terminar. Si el DSN no es una base
«_ensayo», se salta entero.

    set -a; . $D/ensayo.env; . $D/tokens.env; set +a
    export AVICOLA_APP=/opt/avicola-ensayo/app AVICOLA_ENSAYO_BASE=http://127.0.0.1:8079
    /opt/avicola/venv/bin/python -m pytest -q -p no:cacheprovider pruebas/test_vigilancia_ensayo.py

Contra qué se desmiente, anterior y ajeno a esta corrección: el texto de la pantalla de patrones («Esta pantalla sólo
la ve Dirección») y los permisos de cada perfil en app.rol_permiso, leídos aquí. Cada rechazo lleva su control
positivo: el perfil que sí puede, o la ruta vecina que el mismo perfil sí puede usar.
"""
import os
import uuid

import pytest

DSN = os.environ.get("AVICOLA_DB_DSN", "")
if "_ensayo" not in DSN.rsplit("/", 1)[-1]:
    pytest.skip("test_vigilancia_ensayo sólo corre contra la base de ensayo", allow_module_level=True)

import httpx  # noqa: E402
import psycopg  # noqa: E402
from psycopg.rows import dict_row  # noqa: E402

BASE = os.environ.get("AVICOLA_ENSAYO_BASE", "http://127.0.0.1:8079")
TOK = {"oper": os.environ["OPER"], "cons": os.environ["CONS"], "root": os.environ["ROOT"]}
VIGILAN = ("medir_patrones", "verificar_bitacora")


def db():
    return psycopg.connect(DSN, autocommit=True, row_factory=dict_row)


def pide(perfil, metodo, ruta, data=None):
    cookies = {"alze_sesion": TOK[perfil]} if perfil else {}
    with httpx.Client(base_url=BASE, cookies=cookies, timeout=180) as c:
        return c.request(metodo, ruta, data=data, follow_redirects=False)


def fila(tabla, llave, valor):
    with db() as cx:
        return cx.execute(f"SELECT * FROM app.{tabla} WHERE {llave}=%s", (valor,)).fetchone()


def permisos(rol):
    with db() as cx:
        return {r["permiso"] for r in cx.execute("SELECT permiso FROM app.rol_permiso WHERE rol_id=%s", (rol,))}


def test_los_perfiles_son_los_que_dice_la_base():
    """Si esto cambia, las pruebas de abajo dejan de probar lo que dicen: Operador y Consulta sin patrones.ver."""
    assert "patrones.ver" not in permisos("operador") and "patrones.ver" not in permisos("consulta")
    assert "alertas.editar" in permisos("operador") and "sistema.ejecutar" in permisos("operador")
    assert {"patrones.ver", "patrones.configurar"} <= permisos("root")
    assert "sólo la ve Dirección" in pide("root", "GET", "/patrones").text


def test_el_permiso_de_cada_una_vive_en_la_base():
    assert fila("alerta", "alerta_id", "resumen_direccion")["permiso"] == "patrones.ver"
    assert fila("alerta", "alerta_id", "resumen_cotejo")["permiso"] is None
    for t in VIGILAN:
        assert fila("tarea", "tarea_id", t)["permiso"] == "patrones.configurar", t


@pytest.mark.parametrize("perfil", ["cons", "oper"])
def test_la_vista_previa_de_direccion_no_se_abre_a_mano(perfil):
    r = pide(perfil, "GET", "/alertas?vista=resumen_direccion")
    assert r.status_code == 403, r.status_code
    assert "Así saldría" not in r.text and "patrones a revisar" in r.text
    # control positivo: el mismo perfil sí ve la vista previa de lo suyo
    r = pide(perfil, "GET", "/alertas?vista=resumen_cotejo")
    assert r.status_code == 200 and "Así saldría «Hojas por firmar" in r.text


def test_direccion_si_la_ve():
    r = pide("root", "GET", "/alertas?vista=resumen_direccion")
    assert r.status_code == 200 and "Así saldría «" in r.text


@pytest.fixture
def envio_de_direccion():
    marca = "PRUEBA-DIRECCION-" + uuid.uuid4().hex[:8]
    with db() as cx:
        cx.execute("""INSERT INTO app.alerta_enviada (alerta_id, huella, destino, mensaje, simulada)
                      VALUES ('resumen_direccion', %s, 'prueba', %s, true)""",
                   (marca, f"S02 · caseta 6 · {marca}"))
    yield marca
    with db() as cx:
        cx.execute("DELETE FROM app.alerta_enviada WHERE huella=%s", (marca,))


def test_la_historia_no_le_manda_el_texto_a_quien_no_lo_lee(envio_de_direccion):
    for perfil in ("cons", "oper"):
        r = pide(perfil, "GET", "/alertas")
        assert r.status_code == 200
        assert envio_de_direccion not in r.text, f"{perfil} recibe el texto del resumen de Dirección"
        assert "Resumen para Dirección:" in r.text
    assert envio_de_direccion in pide("root", "GET", "/alertas").text


def test_operador_no_configura_ni_redacta_el_resumen_de_direccion():
    antes = fila("alerta", "alerta_id", "resumen_direccion")
    r = pide("oper", "POST", "/alertas/resumen_direccion",
             data={"activa": "true", "hora": "07:00", "destinos": "5210000000000"})
    assert r.status_code == 403, r.status_code
    assert pide("oper", "POST", "/alertas/resumen_direccion/redactar", data={"fecha": ""}).status_code == 403
    despues = fila("alerta", "alerta_id", "resumen_direccion")
    assert {k: despues[k] for k in ("activa", "hora", "destinos")} == {k: antes[k] for k in ("activa", "hora", "destinos")}
    # control positivo: Operador sí redacta el resumen de quien coteja
    r = pide("oper", "POST", "/alertas/resumen_cotejo/redactar", data={"fecha": ""})
    assert r.status_code == 303 and "vista=resumen_cotejo" in r.headers["location"]
    # y la pantalla no le ofrece el formulario del de Dirección
    assert 'action="/alertas/resumen_direccion"' not in pide("oper", "GET", "/alertas").text
    assert 'action="/alertas/resumen_direccion"' in pide("root", "GET", "/alertas").text


@pytest.mark.parametrize("tarea", VIGILAN)
def test_operador_no_corre_ni_cambia_las_tareas_que_vigilan(tarea):
    antes = fila("tarea", "tarea_id", tarea)
    with db() as cx:
        corridas = cx.execute("SELECT count(*) n FROM app.tarea_corrida WHERE tarea_id=%s", (tarea,)).fetchone()["n"]
    assert pide("oper", "POST", f"/tareas/{tarea}/ejecutar").status_code == 403
    r = pide("oper", "POST", f"/tareas/{tarea}", data={"activa": "false", "modo": "horas", "horas": "05:00"})
    assert r.status_code == 403
    despues = fila("tarea", "tarea_id", tarea)
    with db() as cx:
        assert cx.execute("SELECT count(*) n FROM app.tarea_corrida WHERE tarea_id=%s", (tarea,)).fetchone()["n"] == corridas
    assert {k: despues[k] for k in ("activa", "modo", "horas")} == {k: antes[k] for k in ("activa", "modo", "horas")}


def test_operador_sigue_manejando_las_demas_tareas():
    t = fila("tarea", "tarea_id", "revisar_alertas")
    r = pide("oper", "POST", "/tareas/revisar_alertas",
             data={"activa": "true" if t["activa"] else "false", "modo": t["modo"], "horas": t["horas"] or "06:00",
                   "intervalo_min": str(t["intervalo_min"] or 60)})
    assert r.status_code == 303, r.status_code


def test_la_pantalla_de_tareas_dice_por_que_no_ofrece_el_boton():
    o, r = pide("oper", "GET", "/tareas").text, pide("root", "GET", "/tareas").text
    for t in VIGILAN:
        assert f'action="/tareas/{t}/ejecutar"' not in o and f'action="/tareas/{t}/ejecutar"' in r
    assert "Esta tarea vigila el cotejo" in o
    assert 'action="/tareas/revisar_alertas/ejecutar"' in o
