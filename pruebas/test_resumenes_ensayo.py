"""
Resúmenes de la mañana por WhatsApp (plan de alertas, fase 5, 22-dic-2026) de punta a punta en la copia de ensayo.

SÓLO CONTRA EL ENSAYO: enciende alertas, cambia destinatarios y el modo simulación, y al terminar deja todo apagado.
Evolution apunta a un puerto muerto (preparar_ensayo.sh) y donde se prueba «sale» se sustituye `mandar`: aquí no sale
ningún WhatsApp. Si el DSN no es una base «_ensayo», se salta entero.

    set -a; . $D/ensayo.env; . $D/tokens.env; set +a
    export AVICOLA_APP=/opt/avicola-ensayo/app AVICOLA_ENSAYO_BASE=http://127.0.0.1:8079
    /opt/avicola/venv/bin/python -m pytest -q -p no:cacheprovider pruebas/test_resumenes_ensayo.py

Contra qué se desmiente, anterior y ajeno a lo que se construyó:
  * «Hojas por firmar» contra la bandeja que ya existía (/validacion), en pantalla: las mismas hojas pendientes, los
    mismos puntos por resolver y las mismas «de otras fechas».
  * Las secciones sin hoja de ayer, contra alze.reporte consultado aquí.
  * La huella del resumen para Dirección, contra el último renglón de app.auditoria.
  * La vista previa, contra lo que el envío guarda y manda de verdad.
"""
import os
import re
import sys
from datetime import timedelta
from urllib.parse import unquote

import pytest

DSN = os.environ.get("AVICOLA_DB_DSN", "")
if "_ensayo" not in DSN.rsplit("/", 1)[-1]:
    pytest.skip("test_resumenes_ensayo sólo corre contra la base de ensayo", allow_module_level=True)

sys.path.insert(0, os.environ.get("AVICOLA_APP", "/opt/avicola-ensayo/app"))

import httpx  # noqa: E402
import psycopg  # noqa: E402
from psycopg.rows import dict_row  # noqa: E402

import alertas  # noqa: E402
import planificador  # noqa: E402

BASE = os.environ.get("AVICOLA_ENSAYO_BASE", "http://127.0.0.1:8079")
TOK = {"oper": os.environ["OPER"], "cons": os.environ["CONS"], "root": os.environ["ROOT"]}
NUEVAS = ("resumen_cotejo", "resumen_direccion")
NUMERO = "5212220000001"        # de prueba: nadie lo tiene; aquí nunca se llama a Evolution


def db():
    return psycopg.connect(DSN, autocommit=True, row_factory=dict_row)


def pide(perfil, metodo, ruta, data=None):
    cookies = {"alze_sesion": TOK[perfil]} if perfil else {}
    with httpx.Client(base_url=BASE, cookies=cookies, timeout=180) as c:
        return c.request(metodo, ruta, data=data, follow_redirects=False)


def hoy():
    with alertas._cx() as cx:
        return alertas._ahora(cx).date()


def alerta(alerta_id):
    with db() as cx:
        return cx.execute("SELECT * FROM app.alerta WHERE alerta_id=%s", (alerta_id,)).fetchone()


def ajusta(alerta_id, **campos):
    with db() as cx:
        for k, v in campos.items():
            cx.execute(f"UPDATE app.alerta SET {k}=%s WHERE alerta_id=%s", (v, alerta_id))


def config(clave, valor):
    with db() as cx:
        cx.execute("UPDATE app.configuracion SET valor=%s WHERE clave=%s", (valor, clave))


def caso(alerta_id):
    with alertas._cx() as cx:
        a = cx.execute("SELECT * FROM app.alerta WHERE alerta_id=%s", (alerta_id,)).fetchone()
        return alertas.REGLAS[alerta_id](cx, a, hoy())


@pytest.fixture
def limpio():
    """Deja las dos alertas nuevas apagadas, sin destinatario, sin historial y en simulación, antes y después."""
    def reset():
        with db() as cx:
            cx.execute("DELETE FROM app.alerta_enviada WHERE alerta_id = ANY(%s)", (list(NUEVAS),))
            cx.execute("UPDATE app.alerta SET activa=FALSE, destino=NULL, destinos=NULL, hora='08:00', "
                       "dias='L,M,X,J,V,S,D', plantilla=NULL WHERE alerta_id = ANY(%s)", (list(NUEVAS),))
            cx.execute("UPDATE app.alerta SET activa=FALSE WHERE alerta_id <> ALL(%s)", (list(NUEVAS),))
            cx.execute("UPDATE app.configuracion SET valor='true' WHERE clave='alertas.solo_simular'")
            cx.execute("UPDATE app.configuracion SET valor=NULL WHERE clave='alertas.destino'")
            cx.execute("UPDATE app.configuracion SET valor='' WHERE clave='alertas.grupos_permitidos'")
            cx.execute("UPDATE app.patron_seccion SET encendida=FALSE")
    reset()
    yield
    reset()


# =================================================================== cómo nacen
def test_las_dos_alertas_nacen_apagadas_sin_destinatario_y_a_las_ocho():
    for a in map(alerta, NUEVAS):
        assert a and a["activa"] is False and not (a["destinos"] or a["destino"]) and a["hora"] == "08:00", a
    with db() as cx:
        t = {r["tarea_id"]: r for r in cx.execute("SELECT * FROM app.tarea").fetchall()}
        assert t["medir_patrones"]["activa"] and t["medir_patrones"]["horas"] == "05:30"
        assert t["verificar_bitacora"]["activa"] and t["verificar_bitacora"]["horas"] == "05:00"
        assert t["revisar_alertas"]["activa"] is False, "encender el envío es decisión de Victor"
        assert cx.execute("SELECT count(*) n FROM app.alerta WHERE '111, 222' IN (destino, destinos)").fetchone()["n"] == 0
        assert cx.execute("SELECT coalesce(valor,valor_default) v FROM app.configuracion "
                          "WHERE clave='alertas.grupos_permitidos'").fetchone()["v"] == ""


# =============================================================== para quien coteja
def test_hojas_por_firmar_dice_lo_mismo_que_la_bandeja(limpio):
    """Contra la bandeja en pantalla, con el mismo rango: hojas pendientes, puntos por resolver y otras fechas."""
    h = hoy()
    desde, hasta = h - timedelta(days=7), h - timedelta(days=1)
    casos = caso("resumen_cotejo")
    assert len(casos) == 1, "con el ensayo copiado de producción hay hojas pendientes: debió decir algo"
    m, d = casos[0]["mensaje"], casos[0]["datos"]
    html = pide("root", "GET", f"/validacion?desde={desde}&hasta={hasta}").text
    pend = int(re.search(r"sólo lo que falta</b> \((\d+) de", html).group(1))
    puntos = int(re.search(r"Puntos por resolver</div><div class=\"n\">(\d+)", html).group(1))
    otras = re.search(r"<b>(\d+) hoja\(s\) de otras fechas siguen pendientes</b>", html)
    assert d["n"] == pend and f"*{pend} hoja(s)* esperan firma" in m, (d["n"], pend)
    assert sum(int(x) for x in re.findall(r"faltan (\d+):", m)) == puntos, (m, puntos)
    assert (f"Además, {otras.group(1)} hoja(s) de otras fechas" in m) if otras else ("otras fechas" not in m)
    assert f"/validacion?desde={desde}&hasta={hasta}" in m and m.count("https://avicola.uaalze.com") == 1


def test_hojas_por_firmar_nombra_las_secciones_cuya_hoja_de_ayer_no_llega(limpio):
    ayer = hoy() - timedelta(days=1)
    with db() as cx:
        secciones = [r["unidad_id"] for r in cx.execute(
            "SELECT unidad_id FROM alze.dim_unidad WHERE activa AND tipo='produccion' "
            "ORDER BY length(unidad_id), unidad_id").fetchall()]
        con = {r["unidad_id"] for r in cx.execute(
            "SELECT DISTINCT unidad_id FROM alze.reporte WHERE fecha=%s AND estado<>'rechazado'", (ayer,)).fetchall()}
    sin = [s for s in secciones if s not in con]
    m = caso("resumen_cotejo")[0]["mensaje"]
    if sin:
        assert f"todavía no llega: *{', '.join(sin)}* ({len(sin)} de {len(secciones)})" in m
    else:
        assert f"Ya llegó la hoja de ayer ({ayer:%d/%m}) de las {len(secciones)} secciones" in m


# =================================================================== para Dirección
def test_el_resumen_para_direccion_lleva_la_ultima_huella_de_la_bitacora(limpio):
    with db() as cx:
        ult = cx.execute("SELECT auditoria_id, huella FROM app.auditoria ORDER BY auditoria_id DESC LIMIT 1").fetchone()
    m = caso("resumen_direccion")[0]["mensaje"]
    assert "*Bitácora:* íntegra" in m and f"hasta el #{ult['auditoria_id']}" in m, m
    assert f"Última huella: {ult['huella']}" in m
    assert "todavía no hay ninguna sección encendida" in m, "con todo apagado debe decir que están en sombra"


def test_si_la_bitacora_no_cuadra_el_resumen_lo_dice(limpio, monkeypatch):
    import bitacora
    monkeypatch.setattr(bitacora, "verificar", lambda cx: {
        "integra": False, "renglones": 10, "ultimo": 77, "huella": "abc",
        "mensaje": "ROTA en el renglón #77: su contenido no corresponde a su huella (se cambió después)"})
    m = caso("resumen_direccion")[0]["mensaje"]
    assert "⚠️ *Bitácora:* ROTA en el renglón #77" in m and "Última huella sana: abc" in m


def test_al_encender_una_seccion_su_patron_nuevo_llega_sin_nombres(limpio):
    with db() as cx:
        h = cx.execute("""SELECT h.*, r.corto FROM app.patron_hallazgo h JOIN app.patron_regla r USING (codigo)
                          WHERE h.vigente AND h.revisado_en IS NULL ORDER BY h.hallazgo_id LIMIT 1""").fetchone()
        assert h, "el ensayo trae la medición de producción: debe haber patrones vigentes"
        previa = h["primera_vez"]
        cx.execute("UPDATE app.patron_hallazgo SET primera_vez=now() WHERE hallazgo_id=%s", (h["hallazgo_id"],))
        cx.execute("""INSERT INTO app.patron_seccion (unidad_id, codigo, encendida) VALUES (%s,%s,TRUE)
                      ON CONFLICT (unidad_id, codigo) DO UPDATE SET encendida=TRUE""", (h["unidad_id"], h["codigo"]))
        personas = [r["x"] for r in cx.execute(
            "SELECT DISTINCT x FROM (SELECT usuario x FROM app.usuario UNION SELECT nombre FROM app.usuario "
            "UNION SELECT nombre FROM app.persona) t "
            "WHERE length(x) > 3").fetchall()]
    try:
        m = caso("resumen_direccion")[0]["mensaje"]
        assert f"*{h['unidad_id']} · {h['corto']}*: {h['texto']}" in m and "*Patrones nuevos:" in m, m
        assert "/patrones" in m
        nombrados = [p for p in personas if re.search(rf"\b{re.escape(p)}\b", m, re.I)]
        assert not nombrados, f"el resumen nombra a {len(nombrados)} persona(s)"
    finally:
        with db() as cx:
            cx.execute("UPDATE app.patron_hallazgo SET primera_vez=%s WHERE hallazgo_id=%s",
                       (previa, h["hallazgo_id"]))


# ======================================= la vista previa y el envío deciden con lo mismo
def test_en_simulacion_la_vista_previa_dice_que_no_sale_y_el_envio_anota_lo_mismo(limpio, monkeypatch):
    def no_debe_llamarse(*a, **k):
        raise AssertionError("en simulación se intentó mandar")
    monkeypatch.setattr(alertas, "mandar", no_debe_llamarse)
    ajusta("resumen_cotejo", activa=True, hora=None, destinos=NUMERO)
    v = alertas.vista_previa("resumen_cotejo", hoy())
    assert [d["accion"] for d in v["decisiones"]] == ["anotar"] and v["decisiones"][0]["motivo"] == "modo simulación"
    r = alertas.revisar(hoy())
    assert r["simuladas"] == 1 and r["enviadas"] == 0
    with db() as cx:
        f = cx.execute("SELECT * FROM app.alerta_enviada WHERE alerta_id='resumen_cotejo'").fetchone()
    assert f["simulada"] and f["mensaje"] == v["mensajes"][0] and "modo simulación" in f["respuesta"]
    assert alertas.vista_previa("resumen_cotejo", hoy())["decisiones"][0]["accion"] == "repetida"
    assert alertas.revisar(hoy())["repetidas"] == 1


def test_de_verdad_la_vista_previa_y_el_envio_van_al_mismo_numero_con_el_mismo_texto(limpio, monkeypatch):
    llamadas = []
    monkeypatch.setattr(alertas, "mandar", lambda cx, d, m: (llamadas.append((d, m)) or (True, "201: prueba")))
    monkeypatch.setattr(alertas, "en_silencio", lambda cx, ahora=None: False)
    config("alertas.solo_simular", "false")
    ajusta("resumen_direccion", activa=True, hora=None, destinos=NUMERO)
    v = alertas.vista_previa("resumen_direccion", hoy())
    d = v["decisiones"][0]
    assert d["accion"] == "mandar" and d["mandar_a"] == [NUMERO]
    r = alertas.revisar(hoy())
    assert r["enviadas"] == 1 and llamadas == [(NUMERO, d["mensaje"])]
    assert alertas.vista_previa("resumen_direccion", hoy())["decisiones"][0]["motivo"] == "ya se avisó"
    assert alertas.revisar(hoy())["repetidas"] == 1 and len(llamadas) == 1


def test_al_apagar_la_simulacion_lo_que_solo_se_anoto_si_sale(limpio, monkeypatch):
    llamadas = []
    monkeypatch.setattr(alertas, "mandar", lambda cx, d, m: (llamadas.append(d) or (True, "201: prueba")))
    monkeypatch.setattr(alertas, "en_silencio", lambda cx, ahora=None: False)
    ajusta("resumen_cotejo", activa=True, hora=None, destinos=NUMERO)
    assert alertas.revisar(hoy())["simuladas"] == 1 and llamadas == []
    config("alertas.solo_simular", "false")
    r = alertas.revisar(hoy())
    assert r["enviadas"] == 1 and llamadas == [NUMERO], "lo anotado en simulación se tomó como ya avisado"


def test_con_destino_vacio_no_sale_nada_aunque_se_fuerce(limpio, monkeypatch):
    def no_debe_llamarse(*a, **k):
        raise AssertionError("sin destinatario se intentó mandar")
    monkeypatch.setattr(alertas, "mandar", no_debe_llamarse)
    monkeypatch.setattr(alertas, "en_silencio", lambda cx, ahora=None: False)
    ajusta("resumen_cotejo", activa=True, hora=None)
    r = alertas.revisar(hoy(), forzar_envio=True)
    assert r["enviadas"] == 0 and r["simuladas"] == 1
    with db() as cx:
        f = cx.execute("SELECT respuesta FROM app.alerta_enviada WHERE alerta_id='resumen_cotejo'").fetchone()
    assert "sin destinatario" in f["respuesta"]


def test_en_horario_de_silencio_espera_y_no_se_anota(limpio, monkeypatch):
    monkeypatch.setattr(alertas, "en_silencio", lambda cx, ahora=None: True)
    monkeypatch.setattr(alertas, "mandar", lambda *a, **k: (_ for _ in ()).throw(AssertionError("mandó en silencio")))
    config("alertas.solo_simular", "false")
    ajusta("resumen_cotejo", activa=True, hora=None, destinos=NUMERO)
    r = alertas.revisar(hoy())
    assert r["en_silencio"] == 1 and r["enviadas"] == 0 and r["simuladas"] == 0
    with db() as cx:
        assert cx.execute("SELECT count(*) n FROM app.alerta_enviada WHERE alerta_id='resumen_cotejo'"
                          ).fetchone()["n"] == 0


def test_un_aviso_que_no_se_entrega_se_reintenta_hasta_el_tope(limpio, monkeypatch):
    monkeypatch.setattr(alertas, "mandar", lambda cx, d, m: (False, "500: el bot no contestó"))
    monkeypatch.setattr(alertas, "en_silencio", lambda cx, ahora=None: False)
    config("alertas.solo_simular", "false")
    ajusta("resumen_direccion", activa=True, hora=None, destinos=NUMERO)
    fallas = [alertas.revisar(hoy())["fallidas"] for _ in range(4)]
    assert fallas == [1, 1, 1, 0], fallas
    d = alertas.vista_previa("resumen_direccion", hoy())["decisiones"][0]
    assert d["accion"] == "agotada" and "falló 3 veces" in d["motivo"]


# ======================================================== a quién nunca: el grupo de las granjas
def test_el_grupo_de_las_granjas_no_se_guarda_ni_recibe(limpio, monkeypatch):
    with db() as cx:
        grupo = cx.execute("SELECT coalesce(valor,valor_default) v FROM app.configuracion "
                           "WHERE clave='evolution.grupo_jid'").fetchone()["v"]
    assert grupo and grupo.endswith("@g.us")
    for malo in (grupo, "120363000000000000@g.us", "111", "52 222 abc"):
        r = pide("root", "POST", "/alertas/resumen_cotejo",
                 data={"activa": "false", "hora": "08:00", "destinos": f"{NUMERO}, {malo}"})
        assert r.status_code == 303 and "No se guardó" in unquote(r.headers["location"]), malo
        assert not alerta("resumen_cotejo")["destinos"], f"se guardó {malo}"
    # Ni aunque alguien lo ponga en «Grupos permitidos»; y si lo escribe directo en la base, al mandar se salta igual.
    config("alertas.grupos_permitidos", grupo)
    r = pide("root", "POST", "/alertas/resumen_cotejo", data={"activa": "false", "hora": "08:00", "destinos": grupo})
    assert "grupo de las granjas" in unquote(r.headers["location"]) and not alerta("resumen_cotejo")["destinos"]
    llamadas = []
    monkeypatch.setattr(alertas, "mandar", lambda cx, d, m: (llamadas.append(d) or (True, "201")))
    monkeypatch.setattr(alertas, "en_silencio", lambda cx, ahora=None: False)
    ajusta("resumen_cotejo", activa=True, hora=None, destinos=grupo)
    r = alertas.revisar(hoy(), forzar_envio=True)
    assert llamadas == [] and r["simuladas"] == 1
    with db() as cx:
        f = cx.execute("SELECT respuesta FROM app.alerta_enviada WHERE alerta_id='resumen_cotejo'").fetchone()
    assert "sin destinatario válido" in f["respuesta"] and "grupo de las granjas" in f["respuesta"]


def test_un_numero_valido_se_guarda_y_avisa_si_la_tarea_esta_apagada(limpio):
    r = pide("root", "POST", "/alertas/resumen_cotejo",
             data={"activa": "true", "hora": "08:00", "umbral": "7", "destinos": NUMERO})
    msg = unquote(r.headers["location"])
    assert r.status_code == 303 and "encendida" in msg and "Revisar alertas» está apagada" in msg
    assert alerta("resumen_cotejo")["destinos"] == NUMERO


# ============================================================== pantalla y permisos
def test_la_pantalla_dice_si_saldria_y_los_marcadores(limpio):
    ajusta("resumen_cotejo", destinos=NUMERO)
    r = pide("root", "GET", f"/alertas?vista=resumen_cotejo&fecha={hoy()}")
    assert r.status_code == 200
    assert "Así saldría «Hojas por firmar" in r.text and "Esta alerta está apagada" in r.text
    assert "no sale</span> modo simulación" in r.text
    assert "<code>{liga}</code>" in r.text and "<code>{huella}</code>" in r.text
    assert "Hojas por firmar ·" in r.text


def test_el_boton_evaluar_ahora_contesta_y_consulta_no_puede(limpio):
    r = pide("root", "POST", "/alertas/revisar")
    assert r.status_code == 303 and "evaluadas" in unquote(r.headers["location"]), r.status_code
    assert pide("cons", "POST", "/alertas/revisar").status_code == 403
    assert pide("cons", "POST", "/alertas/resumen_direccion", data={"activa": "true"}).status_code == 403
    assert pide(None, "GET", "/alertas").status_code == 303


# ===================================================================== tareas nocturnas
def test_la_tarea_nocturna_mide_los_patrones(limpio):
    with db() as cx:
        antes = cx.execute("SELECT count(*) n FROM app.patron_medicion").fetchone()["n"]
    r = planificador.ejecutar_tarea("medir_patrones", "prueba")
    assert r["estado"] == "ok", r
    with db() as cx:
        m = cx.execute("SELECT * FROM app.patron_medicion ORDER BY medicion_id DESC LIMIT 1").fetchone()
        assert cx.execute("SELECT count(*) n FROM app.patron_medicion").fetchone()["n"] == antes + 1
        c = cx.execute("SELECT * FROM app.tarea_corrida WHERE tarea_id='medir_patrones' "
                       "ORDER BY corrida_id DESC LIMIT 1").fetchone()
    assert m["por"] == "tarea nocturna" and m["hasta"] == hoy() - timedelta(days=1)
    assert c["estado"] == "ok" and "patrón(es) en sombra" in c["mensaje"]


def test_la_tarea_nocturna_verifica_la_bitacora(limpio):
    r = planificador.ejecutar_tarea("verificar_bitacora", "prueba")
    assert r["estado"] == "ok", r
    with db() as cx:
        c = cx.execute("SELECT * FROM app.tarea_corrida WHERE tarea_id='verificar_bitacora' "
                       "ORDER BY corrida_id DESC LIMIT 1").fetchone()
    assert "cadena íntegra" in c["mensaje"]


def test_la_pantalla_de_tareas_las_ensena(limpio):
    r = pide("root", "GET", "/tareas")
    assert r.status_code == 200 and "Medir patrones" in r.text and "Verificar la bitácora" in r.text
