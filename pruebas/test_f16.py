"""
F16 — el video guía se consulta sin sesión en /video/ (28-nov-2026).

Victor: «un video guía de la aplicación, lo puedes poner en el mismo subdominio en una
carpeta, para que sea consultado, no es necesario estar logueado».

Lo que se prueba: que /video/ y el mp4 abran SIN sesión; que la carpeta sea parámetro y la
liga esté en el menú de Ayuda; y que nada más se haya abierto: las pantallas con datos siguen
mandando a /entrar.
"""
import httpx

from test_bloque_a import BASE, db


def test_el_video_abre_sin_sesion():
    r = httpx.get(f"{BASE}/video/", follow_redirects=False, timeout=20)
    assert r.status_code == 200, "El reproductor no abre sin sesión"
    assert "<video" in r.text and "guia-avicola.mp4" in r.text


def test_el_mp4_se_sirve_sin_sesion():
    r = httpx.head(f"{BASE}/video/guia-avicola.mp4", follow_redirects=False, timeout=20)
    assert r.status_code == 200
    assert r.headers.get("content-type", "").startswith("video/mp4")
    assert int(r.headers.get("content-length", "0")) > 1_000_000


def test_la_carpeta_es_parametro_y_la_liga_esta_en_ayuda():
    with db() as cx:
        v = cx.execute("SELECT COALESCE(valor,valor_default) FROM app.configuracion "
                       "WHERE clave='video.carpeta'").fetchone()
        m = cx.execute("SELECT grupo, ruta, activa FROM app.menu_entrada WHERE clave='video'").fetchone()
    assert v and v[0]
    assert m == ("Ayuda", "/video/", True)


def test_solo_el_video_es_publico():
    for ruta in ("/semana", "/reporte", "/alertas", "/calidad", "/configuracion", "/imagenes"):
        r = httpx.get(f"{BASE}{ruta}", follow_redirects=False, timeout=20)
        assert r.status_code == 303 and r.headers["location"] == "/entrar", f"{ruta} abrió sin sesión"
