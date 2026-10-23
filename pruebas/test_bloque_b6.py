"""
Pruebas de B6 — tarea programada.

Lo que de verdad importa: que el horario se pueda cambiar sin tocar el
servidor, que una tarea no se encime consigo misma, y que una corrida
omitida deje rastro. Un horario silencioso es peor que no tener horario.
"""
import sys
import time
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

sys.path.insert(0, "/opt/avicola/app")

import planificador  # noqa: E402
from test_bloque_a import BASE, db, entrar, usuarios_de_prueba  # noqa: E402,F401

MX = ZoneInfo("America/Mexico_City")
TAREA = "interpretar_imagenes"


GUARDADAS = ("activa", "modo", "horas", "intervalo_min", "ultima_corrida",
             "ultimo_estado", "proxima_corrida", "actualizado_por")


@pytest.fixture
def tarea_limpia():
    """Guarda el estado de la tarea real y lo devuelve al terminar."""
    with db() as cx:
        antes = cx.execute(f"SELECT {','.join(GUARDADAS)} FROM app.tarea WHERE tarea_id=%s",
                           (TAREA,)).fetchone()
    yield antes
    with db() as cx:
        cx.execute(f"UPDATE app.tarea SET {','.join(c + '=%s' for c in GUARDADAS)} "
                   "WHERE tarea_id=%s", (*antes, TAREA))


def fila(activa=True, modo="horas", horas="07:00,13:00,19:00", intervalo=None, ultima=None):
    return {"tarea_id": "x", "activa": activa, "modo": modo, "horas": horas,
            "intervalo_min": intervalo, "ultima_corrida": ultima}


# ================================================================ horarios
def test_las_horas_se_leen_aunque_vengan_sucias():
    assert planificador.leer_horas(" 7:00 ,13:30; 19:00 ") == [(7, 0), (13, 30), (19, 0)]


def test_una_hora_imposible_se_ignora_en_vez_de_tumbar_todo():
    """Un dedazo en una hora no puede dejar el sistema sin horario."""
    assert planificador.leer_horas("07:00,25:00,13:00,abc,12:99") == [(7, 0), (13, 0)]


def test_sin_horas_validas_no_hay_proxima():
    assert planificador.proxima(fila(horas="mañanita"), MX) is None


def test_una_tarea_apagada_no_tiene_proxima():
    assert planificador.proxima(fila(activa=False), MX) is None


def test_la_proxima_es_la_siguiente_hora_del_dia():
    ahora = datetime(2026, 8, 13, 15, 0, tzinfo=MX)          # 3 de la tarde
    p = planificador.proxima(fila(), MX, desde=ahora).astimezone(MX)
    assert (p.hour, p.minute) == (19, 0) and p.date() == ahora.date()


def test_pasada_la_ultima_hora_la_proxima_es_mañana():
    ahora = datetime(2026, 8, 13, 21, 0, tzinfo=MX)
    p = planificador.proxima(fila(), MX, desde=ahora).astimezone(MX)
    assert (p.hour, p.minute) == (7, 0)
    assert p.date() == (ahora + timedelta(days=1)).date()


def test_el_horario_se_interpreta_en_hora_local_no_en_utc():
    """
    El servidor corre en UTC. Sin zona horaria, un horario de las 07:00
    correría de madrugada, cuando todavía no hay reportes que leer.
    """
    ahora = datetime(2026, 8, 13, 6, 0, tzinfo=MX)
    p = planificador.proxima(fila(horas="07:00"), MX, desde=ahora)
    assert p.astimezone(timezone.utc).hour != 7, "Se guardó como si UTC fuera hora local"
    assert p.astimezone(MX).hour == 7


def test_toca_correr_cuando_paso_la_hora_y_no_ha_corrido():
    ahora = datetime(2026, 8, 13, 13, 5, tzinfo=MX).astimezone(timezone.utc)
    assert planificador.toca(fila(ultima=None), MX, ahora=ahora) is True


def test_no_vuelve_a_correr_lo_que_ya_corrio_a_esa_hora():
    ahora = datetime(2026, 8, 13, 13, 5, tzinfo=MX).astimezone(timezone.utc)
    ultima = datetime(2026, 8, 13, 13, 1, tzinfo=MX).astimezone(timezone.utc)
    assert planificador.toca(fila(ultima=ultima), MX, ahora=ahora) is False


def test_una_corrida_que_se_perdio_se_recupera_en_el_siguiente_latido():
    """Si el servicio estuvo caído 20 minutos, no se espera al día siguiente."""
    ahora = datetime(2026, 8, 13, 13, 25, tzinfo=MX).astimezone(timezone.utc)
    ultima = datetime(2026, 8, 13, 7, 2, tzinfo=MX).astimezone(timezone.utc)
    assert planificador.toca(fila(ultima=ultima), MX, ahora=ahora) is True


def test_una_tarea_apagada_no_toca_nunca():
    ahora = datetime(2026, 8, 13, 13, 5, tzinfo=MX).astimezone(timezone.utc)
    assert planificador.toca(fila(activa=False), MX, ahora=ahora) is False


def test_el_modo_intervalo_respeta_los_minutos():
    ahora = datetime.now(timezone.utc)
    f = fila(modo="intervalo", horas=None, intervalo=30, ultima=ahora - timedelta(minutes=10))
    assert planificador.toca(f, MX, ahora=ahora) is False
    f["ultima_corrida"] = ahora - timedelta(minutes=31)
    assert planificador.toca(f, MX, ahora=ahora) is True


def test_intervalo_sin_haber_corrido_nunca_corre_de_inmediato():
    f = fila(modo="intervalo", horas=None, intervalo=30, ultima=None)
    assert planificador.toca(f, MX) is True


# ============================================================== ejecución
def test_una_tarea_inexistente_no_truena():
    r = planificador.ejecutar_tarea("no_existe_esta_tarea")
    assert r["ok"] is False and "no existe" in r["motivo"]


def test_correr_a_mano_deja_renglon_en_la_bitacora(tarea_limpia):
    with db() as cx:
        antes = cx.execute("SELECT count(*) FROM app.tarea_corrida WHERE tarea_id=%s",
                           (TAREA,)).fetchone()[0]
    r = planificador.ejecutar_tarea(TAREA, "prueba")
    with db() as cx:
        f = cx.execute("""SELECT estado, disparada_por, segundos, mensaje FROM app.tarea_corrida
                          WHERE tarea_id=%s ORDER BY inicio DESC LIMIT 1""", (TAREA,)).fetchone()
        despues = cx.execute("SELECT count(*) FROM app.tarea_corrida WHERE tarea_id=%s",
                             (TAREA,)).fetchone()[0]
    assert despues == antes + 1
    assert f[0] in ("ok", "error") and f[1] == "prueba"
    assert f[2] is not None, "Toda corrida registra cuánto duró"
    assert r["corrida_id"]


def test_sin_credencial_la_corrida_termina_bien_y_lo_dice(tarea_limpia):
    """Sin credencial no es un error: es una corrida que no tenía nada que hacer."""
    with db() as cx:
        previo = cx.execute("SELECT valor FROM app.configuracion "
                            "WHERE clave='modelo.api_key'").fetchone()[0]
        cx.execute("UPDATE app.configuracion SET valor=NULL WHERE clave='modelo.api_key'")
    import os
    ambiente = os.environ.pop("ANTHROPIC_API_KEY", None)
    try:
        import interprete
        monkeypatch = pytest.MonkeyPatch()
        monkeypatch.setattr(interprete, "sesion_del_cliente", lambda: False)
        try:
            r = planificador.ejecutar_tarea(TAREA, "prueba-sin-llave")
        finally:
            monkeypatch.undo()
        assert r["estado"] == "ok", "Quedarse sin credencial no es un error de la tarea"
        assert "credencial" in (r["mensaje"] or "").lower() \
            or "suscripci" in (r["mensaje"] or "").lower()
        assert "ninguna se perdió" in (r["mensaje"] or "")
    finally:
        if ambiente:
            os.environ["ANTHROPIC_API_KEY"] = ambiente
        with db() as cx:
            cx.execute("UPDATE app.configuracion SET valor=%s WHERE clave='modelo.api_key'",
                       (previo,))


def test_la_corrida_actualiza_la_tarea(tarea_limpia):
    planificador.ejecutar_tarea(TAREA, "prueba")
    with db() as cx:
        f = cx.execute("SELECT ultima_corrida, ultimo_estado FROM app.tarea WHERE tarea_id=%s",
                       (TAREA,)).fetchone()
    assert f[0] is not None and f[1] in ("ok", "error")


def test_una_tarea_no_se_encima_consigo_misma(tarea_limpia):
    """
    El candado es de PostgreSQL, no del proceso: también protege cuando el
    horario está corriendo y alguien dispara a mano desde el sitio.
    """
    import psycopg
    dsn = next(l.split("=", 1)[1].strip() for l in open("/opt/avicola/.env", encoding="utf-8")
               if l.startswith("AVICOLA_DB_DSN="))
    otro = psycopg.connect(dsn, autocommit=True)
    try:
        tomado = otro.execute("SELECT pg_try_advisory_lock(%s)",
                              (planificador._llave(TAREA),)).fetchone()[0]
        assert tomado, "No se pudo simular una corrida en curso"
        r = planificador.ejecutar_tarea(TAREA, "prueba-encimada")
        assert r["ok"] is False and r.get("omitida") is True
        with db() as cx:
            f = cx.execute("""SELECT estado, disparada_por, mensaje FROM app.tarea_corrida
                              WHERE tarea_id=%s ORDER BY inicio DESC LIMIT 1""",
                           (TAREA,)).fetchone()
        assert f[0] == "omitida", "Una corrida omitida también deja rastro"
        assert f[1] == "prueba-encimada" and "encimarse" in f[2]
    finally:
        otro.execute("SELECT pg_advisory_unlock(%s)", (planificador._llave(TAREA),))
        otro.close()


def test_el_candado_se_suelta_al_terminar(tarea_limpia):
    planificador.ejecutar_tarea(TAREA, "prueba")
    r = planificador.ejecutar_tarea(TAREA, "prueba")
    assert r.get("omitida") is not True, "El candado quedó atorado tras la corrida anterior"


def test_una_vuelta_del_ciclo_no_truena():
    planificador.ciclo(una_vuelta=True)
    with db() as cx:
        p = cx.execute("SELECT proxima_corrida, activa FROM app.tarea WHERE tarea_id=%s",
                       (TAREA,)).fetchone()
    assert (p[0] is not None) == bool(p[1]), \
        "Una tarea encendida debe tener próxima; una apagada, ninguna"


# ================================================================ pantalla
def test_la_pantalla_de_tareas_abre():
    c, _ = entrar("pr_oper")
    r = c.get("/tareas", follow_redirects=False)
    assert r.status_code == 200
    assert "America/Mexico_City" in r.text, "Hay que decir en qué zona se leen las horas"
    assert "omitida" in r.text.lower()


def test_consulta_ve_pero_no_cambia_el_horario():
    c, _ = entrar("pr_cons")
    assert c.get("/tareas", follow_redirects=False).status_code == 200
    r = c.post(f"/tareas/{TAREA}", data={"modo": "horas", "horas": "08:00"},
               follow_redirects=False)
    assert r.status_code == 403


def test_consulta_no_puede_correr_una_tarea():
    c, _ = entrar("pr_cons")
    assert c.post(f"/tareas/{TAREA}/ejecutar", follow_redirects=False).status_code == 403


def test_el_operador_cambia_el_horario_desde_la_aplicacion(tarea_limpia):
    """Es el punto de todo B6: el horario no se cambia por SSH."""
    c, _ = entrar("pr_oper")
    r = c.post(f"/tareas/{TAREA}", data={"activa": "true", "modo": "horas",
                                         "horas": " 6:30, 18:00 "}, follow_redirects=False)
    assert r.status_code == 303
    with db() as cx:
        f = cx.execute("SELECT horas, activa, proxima_corrida, actualizado_por "
                       "FROM app.tarea WHERE tarea_id=%s", (TAREA,)).fetchone()
    assert f[0] == "06:30,18:00", "Las horas se normalizan al guardarlas"
    assert f[1] is True
    assert f[2] is not None, "Al cambiar el horario se recalcula la próxima corrida"
    assert f[3] == "pr_oper"


def test_un_horario_ilegible_se_rechaza_con_mensaje(tarea_limpia):
    from urllib.parse import unquote
    c, _ = entrar("pr_oper")
    r = c.post(f"/tareas/{TAREA}", data={"activa": "true", "modo": "horas",
                                         "horas": "cuando amanezca"}, follow_redirects=False)
    assert r.status_code == 303
    assert "no se entendió" in unquote(r.headers["location"]).lower()
    with db() as cx:
        assert cx.execute("SELECT horas FROM app.tarea WHERE tarea_id=%s",
                          (TAREA,)).fetchone()[0] != "cuando amanezca"


def test_un_intervalo_absurdo_se_rechaza(tarea_limpia):
    from urllib.parse import unquote
    c, _ = entrar("pr_oper")
    r = c.post(f"/tareas/{TAREA}", data={"activa": "true", "modo": "intervalo",
                                         "intervalo_min": "0"}, follow_redirects=False)
    assert "1 minuto" in unquote(r.headers["location"])


def test_apagar_la_tarea_borra_la_proxima_corrida(tarea_limpia):
    c, _ = entrar("pr_oper")
    c.post(f"/tareas/{TAREA}", data={"activa": "false", "modo": "horas", "horas": "07:00"},
           follow_redirects=False)
    with db() as cx:
        f = cx.execute("SELECT activa, proxima_corrida FROM app.tarea WHERE tarea_id=%s",
                       (TAREA,)).fetchone()
    assert f[0] is False and f[1] is None, "Una tarea apagada no puede anunciar próxima corrida"


def test_el_cambio_de_horario_queda_en_auditoria(tarea_limpia):
    c, _ = entrar("pr_oper")
    with db() as cx:
        antes = cx.execute("SELECT count(*) FROM app.auditoria "
                           "WHERE accion='tarea_editar'").fetchone()[0]
    c.post(f"/tareas/{TAREA}", data={"activa": "true", "modo": "horas", "horas": "09:00"},
           follow_redirects=False)
    with db() as cx:
        despues = cx.execute("SELECT count(*) FROM app.auditoria "
                             "WHERE accion='tarea_editar'").fetchone()[0]
    assert despues > antes


def test_la_tarea_nace_apagada():
    """Gasta dinero cada vez que corre: encenderla debe ser una decisión."""
    with db() as cx:
        d = cx.execute("SELECT descripcion FROM app.tarea WHERE tarea_id=%s", (TAREA,)).fetchone()[0]
    assert "gasta dinero" in d.lower()


def test_la_pantalla_de_interpretacion_lee_la_bitacora():
    """El planificador corre en otro proceso: el estado no puede vivir en memoria."""
    planificador.ejecutar_tarea(TAREA, "prueba-pantalla")
    c, _ = entrar("pr_oper")
    html = c.get("/interpretacion").text
    assert "prueba-pantalla" in html, "La pantalla no ve las corridas del planificador"


def test_el_manual_documenta_el_horario():
    c, _ = entrar("pr_cons")
    html = c.get("/manual").text
    for frase in ("El horario vive en la aplicación", "prioridad baja", "omitida"):
        assert frase in html, f"El manual no explica: {frase}"


def test_toca_no_depende_del_reloj_del_sistema():
    """
    Bug real: el corte de 12 horas usaba datetime.now() en vez del `ahora`
    recibido, así que la misma pregunta daba respuestas distintas según el día
    en que se hiciera. Se descubrió cuando cambió la fecha a media sesión.
    """
    from datetime import datetime as dt
    for anio in (2020, 2026, 2030):
        ahora = dt(anio, 8, 13, 13, 5, tzinfo=MX).astimezone(timezone.utc)
        assert planificador.toca(fila(ultima=None), MX, ahora=ahora) is True,             f"En {anio} dio distinto: la función está mirando el reloj real"
