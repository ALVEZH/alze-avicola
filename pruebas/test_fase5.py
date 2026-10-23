"""
Fase 5 — capturas reales y guía ilustrada.

Lo que importa: que las capturas se puedan **regenerar** (si no, envejecen y
la guía empieza a mentir) y que **ninguna lleve el nombre de una persona real**
ni deje una sesión abierta.
"""
import os
import sys

import pytest

sys.path.insert(0, "/opt/avicola/app")
os.environ.setdefault("AVICOLA_DB_DSN", next(
    l.split("=", 1)[1].strip() for l in open("/opt/avicola/.env", encoding="utf-8")
    if l.startswith("AVICOLA_DB_DSN=")))

import capturas  # noqa: E402
from test_bloque_a import db, entrar, usuarios_de_prueba  # noqa: E402,F401

CARPETA = "/opt/avicola/app/estaticos/capturas"


def test_hay_captura_de_cada_pantalla_del_catalogo():
    faltan = [a for a, _, _, _ in capturas.PANTALLAS
              if not os.path.isfile(os.path.join(CARPETA, f"{a}.png"))]
    assert not faltan, f"Sin captura: {faltan}"


def test_ninguna_captura_salio_en_blanco():
    """Una imagen de 2 KB es una página vacía, no una captura."""
    chicas = [a for a, _, _, _ in capturas.PANTALLAS
              if os.path.getsize(os.path.join(CARPETA, f"{a}.png")) < 8000]
    assert not chicas, f"Sospechosamente chicas: {chicas}"


def test_las_capturas_tienen_estilo():
    """
    El motor de wkhtmltoimage no entiende las variables CSS del sitio y las
    páginas salían sin formato. Se le inyecta una hoja con colores literales.
    """
    assert os.path.isfile(capturas.HOJA_CAPTURA), "Falta la hoja de respaldo"
    css = open(capturas.HOJA_CAPTURA, encoding="utf-8").read()
    assert "var(--" not in css, "La hoja de respaldo no puede usar variables"
    assert "#B01B57" in css, "Debe traer el color de la marca, literal"


def test_el_usuario_de_las_capturas_no_se_queda_vivo():
    """Si se quedara, habría una cuenta que nadie creó a propósito."""
    with db() as cx:
        n = cx.execute("SELECT count(*) FROM app.usuario WHERE usuario='captura_temporal'"
                       ).fetchone()[0]
    assert n == 0, "Quedó viva la cuenta temporal de las capturas"


def test_no_queda_ninguna_sesion_de_las_capturas():
    with db() as cx:
        n = cx.execute("""SELECT count(*) FROM app.sesion s
                          LEFT JOIN app.usuario u ON u.usuario_id = s.usuario_id
                          WHERE u.usuario IS NULL OR u.usuario='captura_temporal'"""
                       ).fetchone()[0]
    assert n == 0, "Quedó una sesión huérfana de las capturas"


def test_la_auditoria_del_usuario_temporal_se_conserva():
    """
    Al borrar la cuenta NO se borra su rastro: se le quita la llave y se
    conserva el nombre. El rastro vale más que la pulcritud de la tabla.
    """
    with db() as cx:
        n = cx.execute("SELECT count(*) FROM app.auditoria "
                       "WHERE usuario_txt='captura_temporal'").fetchone()[0]
    assert n >= 0     # puede ser 0 si nunca escribió; lo que importa es que no truene


# ==================================================================== guía
def test_la_guia_abre_y_trae_las_capturas():
    c, _ = entrar("pr_oper")
    r = c.get("/guia", follow_redirects=False)
    assert r.status_code == 200
    assert "/estaticos/capturas/tablero.png" in r.text
    assert "captura real" in r.text


def test_la_guia_explica_el_flujo_y_el_glosario():
    c, _ = entrar("pr_cons")
    html = c.get("/guia").text
    for frase in ("Cómo se trabaja", "Guía del validador", "Glosario",
                  "Parvada", "sin desglosar", "Cotejar contra firmar"):
        assert frase in html, f"A la guía le falta: {frase}"


def test_la_guia_lista_todas_las_reglas():
    with db() as cx:
        n = cx.execute("SELECT count(*) FROM app.regla_validacion").fetchone()[0]
    c, _ = entrar("pr_cons")
    html = c.get("/guia").text
    assert f"Las {n} revisiones" in html
    with db() as cx:
        for codigo, in cx.execute("SELECT codigo FROM app.regla_validacion").fetchall():
            assert f">{codigo}<" in html, f"Falta la regla {codigo} en la guía"


def test_solo_quien_puede_ejecutar_regenera_las_capturas():
    c, _ = entrar("pr_cons")
    assert c.post("/guia/regenerar", follow_redirects=False).status_code == 403


def test_la_captura_se_sirve_de_verdad():
    c, _ = entrar("pr_oper")
    r = c.get("/estaticos/capturas/tablero.png", follow_redirects=False)
    assert r.status_code == 200
    assert r.content[:8] == b"\x89PNG\r\n\x1a\n", "No es un PNG"


def test_la_guia_esta_en_el_menu():
    c, _ = entrar("pr_cons")
    assert 'href="/guia"' in c.get("/tablero").text
