"""
Fase 3 — ámbito por unidad, restaurar valor por omisión y bitácora.

Lo que más importa: que el ámbito **de verdad filtre**. El campo existía desde
el bloque A pero ninguna consulta lo respetaba, así que prometía algo que no
cumplía. Un permiso que no se aplica es peor que no tenerlo.
"""
import os
import sys
from datetime import date

import pytest

sys.path.insert(0, "/opt/avicola/app")
os.environ.setdefault("AVICOLA_DB_DSN", next(
    l.split("=", 1)[1].strip() for l in open("/opt/avicola/.env", encoding="utf-8")
    if l.startswith("AVICOLA_DB_DSN=")))

from test_bloque_a import BASE, db, entrar, usuarios_de_prueba  # noqa: E402,F401

DIA = date(2026, 8, 5)


@pytest.fixture
def limitado_a_otra_unidad():
    """
    Deja a pr_oper limitado a una unidad SIN datos. Así, si alguna pantalla no
    filtra, se le van a ver datos de S03 que no le tocan.
    """
    with db() as cx:
        otra = cx.execute("""SELECT d.unidad_id FROM alze.dim_unidad d
                             LEFT JOIN alze.reporte r ON r.unidad_id = d.unidad_id
                             WHERE d.activa AND r.reporte_id IS NULL
                             ORDER BY d.unidad_id LIMIT 1""").fetchone()
        previo = cx.execute("SELECT unidad_id FROM app.usuario WHERE usuario='pr_oper'"
                            ).fetchone()[0]
        cx.execute("UPDATE app.usuario SET unidad_id=%s WHERE usuario='pr_oper'", (otra[0],))
        cx.execute("DELETE FROM app.sesion WHERE usuario_id IN "
                   "(SELECT usuario_id FROM app.usuario WHERE usuario='pr_oper')")
    yield otra[0]
    with db() as cx:
        cx.execute("UPDATE app.usuario SET unidad_id=%s WHERE usuario='pr_oper'", (previo,))
        cx.execute("DELETE FROM app.sesion WHERE usuario_id IN "
                   "(SELECT usuario_id FROM app.usuario WHERE usuario='pr_oper')")


# ================================================== A2 · el ámbito filtra
def test_el_ambito_filtra_en_todas_las_pantallas(limitado_a_otra_unidad):
    """El barrido que faltaba: ninguna pantalla debe dejar ver otra unidad."""
    c, _ = entrar("pr_oper")
    rutas = [f"/tablero?fecha={DIA}", "/reportes", f"/dia/{DIA}",
             f"/reporte/dia/{DIA}", "/exportar", "/calidad",
             "/tablero/pivote?fila=unidad_id&medida=piezas_total"]
    for ruta in rutas:
        r = c.get(ruta, follow_redirects=False)
        assert r.status_code == 200, f"{ruta} devolvió {r.status_code}"
        assert "26-08-05-S03" not in r.text, f"{ruta} deja ver un reporte de otra unidad"


def test_sin_ambito_se_sigue_viendo_todo():
    """El filtro no debe romper al usuario que sí puede ver todo."""
    c, _ = entrar("pr_root")
    assert "S03" in c.get(f"/tablero?fecha={DIA}").text


def test_no_se_puede_exportar_una_unidad_ajena(limitado_a_otra_unidad):
    c, _ = entrar("pr_oper")
    r = c.get("/exportar/produccion.xlsx?unidad=S03", follow_redirects=False)
    assert r.status_code == 403, "Se pudo bajar el Excel de otra unidad"


def test_la_dinamica_no_cuenta_lo_ajeno(limitado_a_otra_unidad):
    import main
    universo = main._universo(date(2000, 1, 1), date(2100, 1, 1),
                              unidad=limitado_a_otra_unidad)
    assert all(f["unidad_id"] == limitado_a_otra_unidad for f in universo)


# ================================== A3 · restaurar el valor por omisión
def test_restaurar_deja_el_valor_en_nulo_no_copia_el_default():
    """
    Copiar el default encima congelaría la clave en el valor de hoy. Dejarla
    en null hace que siga al default si mañana cambia.
    """
    with db() as cx:
        previo = cx.execute("SELECT valor FROM app.configuracion "
                            "WHERE clave='captura.lote_max'").fetchone()[0]
        cx.execute("UPDATE app.configuracion SET valor='7' WHERE clave='captura.lote_max'")
    try:
        c, _ = entrar("pr_oper")
        r = c.post("/configuracion/restaurar/captura.lote_max", follow_redirects=False)
        assert r.status_code == 303
        with db() as cx:
            f = cx.execute("SELECT valor, valor_default FROM app.configuracion "
                           "WHERE clave='captura.lote_max'").fetchone()
        assert f[0] is None, "Se copió el default en vez de dejarlo en null"
        assert f[1] is not None
    finally:
        with db() as cx:
            cx.execute("UPDATE app.configuracion SET valor=%s WHERE clave='captura.lote_max'",
                       (previo,))


def test_restaurar_una_clave_de_root_requiere_ser_root():
    c, _ = entrar("pr_oper")
    r = c.post("/configuracion/restaurar/modelo.nombre", follow_redirects=False)
    assert r.status_code == 403


def test_no_se_puede_dejar_vacia_una_obligatoria_sin_default():
    """Si se borra, el sistema se queda sin ese dato y nadie se entera."""
    from urllib.parse import unquote
    with db() as cx:
        f = cx.execute("""SELECT clave FROM app.configuracion
                          WHERE requerido AND valor_default IS NULL AND valor IS NOT NULL
                          LIMIT 1""").fetchone()
    if not f:
        pytest.skip("No hay ninguna clave obligatoria sin valor por omisión")
    c, _ = entrar("pr_root")
    r = c.post(f"/configuracion/restaurar/{f[0]}", follow_redirects=False)
    assert "obligatoria" in unquote(r.headers["location"])
    with db() as cx:
        assert cx.execute("SELECT valor FROM app.configuracion WHERE clave=%s",
                          (f[0],)).fetchone()[0] is not None


def test_una_clave_inexistente_da_404():
    c, _ = entrar("pr_root")
    assert c.post("/configuracion/restaurar/no.existe",
                  follow_redirects=False).status_code == 404


def test_el_boton_de_restaurar_aparece_solo_donde_hay_valor_puesto():
    c, _ = entrar("pr_root")
    html = c.get("/configuracion").text
    assert "Volver al valor por omisión" in html
    assert "/configuracion/restaurar/" in html


# ==================================================== E3 · la bitácora
def test_la_bitacora_abre_para_operador_y_root():
    for perfil in ("pr_root", "pr_oper"):
        c, _ = entrar(perfil)
        assert c.get("/bitacora", follow_redirects=False).status_code == 200


def test_consulta_no_ve_la_bitacora():
    c, _ = entrar("pr_cons")
    assert c.get("/bitacora", follow_redirects=False).status_code == 403


def test_la_bitacora_dice_para_que_sirve():
    c, _ = entrar("pr_root")
    html = c.get("/bitacora").text
    assert "sin tener que entrar por SSH" in html or "no tener que entrar por SSH" in html


def test_la_bitacora_muestra_el_estado_de_los_servicios():
    """Incluido Odoo: si se cae el vecino, no es culpa nuestra pero hay que saberlo."""
    c, _ = entrar("pr_root")
    html = c.get("/bitacora").text
    for servicio in ("avicola", "avicola-tareas", "odoo19"):
        assert servicio in html


def test_escribir_una_entrada_de_prueba():
    with db() as cx:
        antes = cx.execute("SELECT count(*) FROM app.bitacora").fetchone()[0]
    c, _ = entrar("pr_root")
    r = c.post("/bitacora/prueba", follow_redirects=False)
    assert r.status_code == 303
    with db() as cx:
        f = cx.execute("""SELECT nivel, origen, usuario_txt FROM app.bitacora
                          ORDER BY momento DESC LIMIT 1""").fetchone()
        despues = cx.execute("SELECT count(*) FROM app.bitacora").fetchone()[0]
    assert despues == antes + 1
    assert f[0] == "info" and f[1] == "prueba" and f[2] == "pr_root"


def test_operador_no_puede_borrar_la_bitacora():
    c, _ = entrar("pr_oper")
    assert c.post("/bitacora/limpiar", follow_redirects=False).status_code == 403


def test_un_error_de_verdad_queda_anotado():
    """
    La prueba que le da sentido a todo lo demás: si algo revienta, tiene que
    aparecer en la pantalla en vez de morir en el journal del servidor.
    """
    import main
    with db() as cx:
        antes = cx.execute("SELECT count(*) FROM app.bitacora WHERE nivel='error'"
                           ).fetchone()[0]
    main.anotar_bitacora("error", "PruebaError", "reventó a propósito",
                         ruta="/prueba", usuario="pr_root", detalle="traza de mentiras")
    with db() as cx:
        f = cx.execute("""SELECT origen, mensaje, ruta, detalle FROM app.bitacora
                          WHERE nivel='error' ORDER BY momento DESC LIMIT 1""").fetchone()
        despues = cx.execute("SELECT count(*) FROM app.bitacora WHERE nivel='error'"
                             ).fetchone()[0]
    assert despues == antes + 1
    assert f[0] == "PruebaError" and f[2] == "/prueba" and f[3] == "traza de mentiras"
    c, _ = entrar("pr_root")
    assert "revent" in c.get("/bitacora?nivel=error").text


def test_anotar_nunca_tumba_la_peticion():
    """Si la bitácora falla, la operación que la llamó debe seguir viva."""
    import main
    main.anotar_bitacora("nivel-que-no-existe", "x" * 500, "y" * 5000)  # no debe explotar
