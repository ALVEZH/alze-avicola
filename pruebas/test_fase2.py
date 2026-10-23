"""
Fase 2 — alertas por WhatsApp.

Lo que las hace útiles y no un estorbo: que **no se repitan** y que se puedan
**simular** antes de molestar a nadie. Ninguna prueba manda un mensaje real.
"""
import os
import sys
from datetime import date, datetime, timezone

import pytest

sys.path.insert(0, "/opt/avicola/app")
os.environ.setdefault("AVICOLA_DB_DSN", next(
    l.split("=", 1)[1].strip() for l in open("/opt/avicola/.env", encoding="utf-8")
    if l.startswith("AVICOLA_DB_DSN=")))

import alertas  # noqa: E402
from test_bloque_a import db, entrar, usuarios_de_prueba  # noqa: E402,F401


@pytest.fixture
def limpio():
    """Enciende una alerta, borra su historial, y lo deja todo como estaba."""
    with db() as cx:
        previo = cx.execute("SELECT activa, umbral FROM app.alerta "
                            "WHERE alerta_id='receptor_mudo'").fetchone()
        cx.execute("DELETE FROM app.alerta_enviada WHERE alerta_id='receptor_mudo'")
        cx.execute("UPDATE app.alerta SET activa=TRUE, umbral='0' "
                   "WHERE alerta_id='receptor_mudo'")
    yield
    with db() as cx:
        cx.execute("DELETE FROM app.alerta_enviada WHERE alerta_id='receptor_mudo'")
        cx.execute("UPDATE app.alerta SET activa=%s, umbral=%s "
                   "WHERE alerta_id='receptor_mudo'", previo)


# ================================================ nacen apagadas y calladas
def test_el_catalogo_de_alertas_esta_completo():
    with db() as cx:
        ids = {r[0] for r in cx.execute("SELECT alerta_id FROM app.alerta").fetchall()}
    assert {"unidad_sin_reportar", "mortalidad_alta", "consumo_fuera_de_rango",
            "receptor_mudo"} <= ids


def test_el_modo_simulacion_nace_encendido():
    """Sin esto, encender el sistema podría mandar mensajes a gente real."""
    with db() as cx:
        v = cx.execute("SELECT COALESCE(valor,valor_default) FROM app.configuracion "
                       "WHERE clave='alertas.solo_simular'").fetchone()[0]
    assert v == "true"


def test_la_tarea_de_alertas_nace_apagada():
    with db() as cx:
        assert cx.execute("SELECT activa FROM app.tarea WHERE tarea_id='revisar_alertas'"
                          ).fetchone()[0] is False


# =========================================================== no se repiten
def test_una_alerta_no_se_repite(limpio):
    """La regla que las hace útiles: repetida se ignora, e ignorada no sirve."""
    primera = alertas.revisar()
    assert primera["disparadas"] >= 1, "No disparó nada y debería"
    segunda = alertas.revisar()
    assert segunda["repetidas"] >= 1, "Se volvió a mandar la misma alerta"
    with db() as cx:
        n = cx.execute("SELECT count(*) FROM app.alerta_enviada "
                       "WHERE alerta_id='receptor_mudo'").fetchone()[0]
    assert n == 1, f"Se guardaron {n} avisos de la misma condición"


def test_si_la_condicion_cambia_si_vuelve_a_avisar(limpio):
    alertas.revisar()
    with db() as cx:
        cx.execute("UPDATE app.alerta_enviada SET huella='otra-condicion' "
                   "WHERE alerta_id='receptor_mudo'")
    r = alertas.revisar()
    assert r["simuladas"] + r["enviadas"] >= 1, "No avisó de una condición nueva"


# =============================================================== simulación
def test_en_simulacion_se_redacta_pero_no_se_manda(limpio, monkeypatch):
    def no_debe_llamarse(*a, **k):
        raise AssertionError("Se intentó mandar un mensaje estando en simulación")
    monkeypatch.setattr(alertas, "mandar", no_debe_llamarse)
    r = alertas.revisar()
    assert r["simuladas"] >= 1
    with db() as cx:
        f = cx.execute("""SELECT simulada, entregada, mensaje, respuesta
                          FROM app.alerta_enviada WHERE alerta_id='receptor_mudo'
                          ORDER BY momento DESC LIMIT 1""").fetchone()
    assert f[0] is True and f[1] is False
    assert len(f[2]) > 20, "El mensaje se debe redactar aunque no se mande"
    assert "simulaci" in (f[3] or "")


def test_sin_destinatario_no_se_manda_aunque_se_fuerce(limpio, monkeypatch):
    def no_debe_llamarse(*a, **k):
        raise AssertionError("Se intentó mandar sin destinatario")
    monkeypatch.setattr(alertas, "mandar", no_debe_llamarse)
    with db() as cx:
        previo = cx.execute("SELECT valor FROM app.configuracion "
                            "WHERE clave='alertas.destino'").fetchone()[0]
        cx.execute("UPDATE app.configuracion SET valor=NULL WHERE clave='alertas.destino'")
    try:
        r = alertas.revisar(forzar_envio=True)
        assert r["enviadas"] == 0
    finally:
        with db() as cx:
            cx.execute("UPDATE app.configuracion SET valor=%s WHERE clave='alertas.destino'",
                       (previo,))


# ============================================================== no molestar
def test_el_horario_de_silencio_se_respeta():
    """Una alerta a las 3 de la mañana no se atiende: molesta."""
    # La conexión propia del módulo: la de las pruebas devuelve tuplas.
    with alertas._cx() as cx:
        tz = alertas.ZoneInfo(alertas.config(cx, "sistema.zona_horaria",
                                             "America/Mexico_City"))
        noche = datetime(2026, 8, 14, 22, 30, tzinfo=tz).astimezone(timezone.utc)
        tarde = datetime(2026, 8, 14, 13, 0, tzinfo=tz).astimezone(timezone.utc)
        assert alertas.en_silencio(cx, noche) is True, "No respetó el silencio nocturno"
        assert alertas.en_silencio(cx, tarde) is False, "Silenció a media tarde"


# ==================================================================== reglas
def test_unidad_sin_reportar_detecta_las_que_faltan():
    alerta = {"alerta_id": "unidad_sin_reportar", "umbral": "00:00", "destino": None}
    with alertas._cx() as c:
        casos = alertas._unidad_sin_reportar(c, alerta, date(2026, 8, 5))
    assert casos, "Ese día no reportaron todas las unidades y debió avisar"
    assert "Sin reporte" in casos[0]["mensaje"]


def test_con_umbral_altisimo_la_mortalidad_no_dispara():
    with alertas._cx() as c:
        assert alertas._mortalidad_alta(c, {"umbral": "999"}, date(2026, 8, 8)) == []


def test_el_receptor_mudo_avisa_que_se_pierden_fotos():
    with alertas._cx() as c:
        casos = alertas._receptor_mudo(c, {"umbral": "0"}, date.today())
    assert casos
    texto = casos[0]["mensaje"]
    assert "se pierden" in texto or "nunca ha recibido" in texto


def test_el_consumo_se_compara_contra_su_propio_promedio():
    """No hay curva de estándar: cada parvada come distinto según edad y raza."""
    with alertas._cx() as c:
        casos = alertas._consumo_fuera_de_rango(c, {"umbral": "25"}, date(2026, 8, 8))
    for caso in casos:
        assert "su promedio" in caso["mensaje"]


def test_una_regla_que_truena_no_tumba_las_demas(limpio, monkeypatch):
    def truena(cx, alerta, hoy):
        raise RuntimeError("a propósito")
    monkeypatch.setitem(alertas.REGLAS, "receptor_mudo", truena)
    r = alertas.revisar()
    assert any("error" in d for d in r["detalle"]), "El error debe quedar anotado"


# ================================================================= pantalla
def test_la_pantalla_de_alertas_abre():
    c, _ = entrar("pr_oper")
    r = c.get("/alertas", follow_redirects=False)
    assert r.status_code == 200
    assert "no cuestan nada" in r.text
    assert "no se repite" in r.text


def test_consulta_ve_pero_no_enciende():
    c, _ = entrar("pr_cons")
    assert c.get("/alertas", follow_redirects=False).status_code == 200
    r = c.post("/alertas/receptor_mudo", data={"activa": "true"}, follow_redirects=False)
    assert r.status_code == 403


def test_el_operador_puede_encender_y_apagar(limpio):
    c, _ = entrar("pr_oper")
    r = c.post("/alertas/receptor_mudo",
               data={"activa": "false", "umbral": "48"}, follow_redirects=False)
    assert r.status_code == 303
    with db() as cx:
        f = cx.execute("SELECT activa, umbral FROM app.alerta "
                       "WHERE alerta_id='receptor_mudo'").fetchone()
    assert f[0] is False and f[1] == "48"


def test_encender_una_alerta_queda_en_auditoria(limpio):
    with db() as cx:
        antes = cx.execute("SELECT count(*) FROM app.auditoria "
                           "WHERE accion='alerta_editar'").fetchone()[0]
    c, _ = entrar("pr_oper")
    c.post("/alertas/receptor_mudo", data={"activa": "true", "umbral": "24"},
           follow_redirects=False)
    with db() as cx:
        despues = cx.execute("SELECT count(*) FROM app.auditoria "
                             "WHERE accion='alerta_editar'").fetchone()[0]
    assert despues > antes


def test_la_pantalla_dice_si_se_estan_mandando_de_verdad():
    c, _ = entrar("pr_oper")
    html = c.get("/alertas").text
    assert "Modo simulación encendido" in html or "se están mandando de verdad" in html
