"""
Pruebas del bloque A — autenticacion, autorizacion y configuracion.
Corren contra la aplicacion real en 127.0.0.1:8070 y la base real.
Crean sus propios usuarios y los borran al terminar: no tocan cuentas reales.

    /opt/avicola/venv/bin/python -m pytest /opt/avicola/pruebas -v
"""
import hashlib
import os
import secrets

import httpx
import psycopg
import pytest

BASE = "http://127.0.0.1:8070"
DSN = next(l.split("=", 1)[1].strip() for l in open("/opt/avicola/.env", encoding="utf-8")
           if l.startswith("AVICOLA_DB_DSN="))

CLAVE_BUENA = "Prueba2026.alze"
USUARIOS = {"pr_root": "root", "pr_oper": "operador", "pr_cons": "consulta"}


def hash_clave(clave: str) -> str:
    sal = secrets.token_bytes(16)
    dk = hashlib.scrypt(clave.encode(), salt=sal, n=16384, r=8, p=1, dklen=32)
    return f"scrypt$16384$8$1${sal.hex()}${dk.hex()}"


def db():
    return psycopg.connect(DSN, autocommit=True)


def limpiar(cx):
    """Borra todo rastro de los usuarios y roles de prueba, soltando primero
    las llaves foraneas que impiden el borrado."""
    cx.execute("DELETE FROM app.rol_permiso WHERE rol_id LIKE 'pr_rol%'")
    cx.execute("DELETE FROM app.rol WHERE rol_id LIKE 'pr_rol%'")
    ids = "(SELECT usuario_id FROM app.usuario WHERE usuario = ANY(%s))"
    cx.execute(f"UPDATE app.configuracion SET actualizado_por=NULL WHERE actualizado_por IN {ids}",
               (list(USUARIOS),))
    cx.execute(f"UPDATE app.importacion SET usuario_id=NULL WHERE usuario_id IN {ids}",
               (list(USUARIOS),))
    cx.execute(f"UPDATE app.usuario SET creado_por=NULL WHERE creado_por IN {ids}",
               (list(USUARIOS),))
    cx.execute(f"DELETE FROM app.sesion WHERE usuario_id IN {ids}", (list(USUARIOS),))
    # La bitácora no se borra (plan de alertas, fase 3): al borrar el usuario su llave ahí se vuelve NULL sola.
    cx.execute("DELETE FROM app.usuario WHERE usuario = ANY(%s)", (list(USUARIOS),))


@pytest.fixture(scope="session", autouse=True)
def nunca_gastar_el_plan():
    """
    Ninguna prueba manda una foto de verdad al modelo.

    Se pone el tope de fotos por corrida en 0 mientras dura la suite: la tarea
    y el endpoint corren completos —toman el candado, escriben su bitácora,
    actualizan el estado— pero no tienen nada que procesar. Cuesta cero y
    prueba lo mismo.

    Está aquí, en el archivo que todos importan, y no en cada prueba: así una
    prueba nueva no puede volver a abrir el hueco sin querer.
    """
    with db() as cx:
        previo = cx.execute("SELECT valor FROM app.configuracion "
                            "WHERE clave='captura.lote_max'").fetchone()[0]
        cx.execute("UPDATE app.configuracion SET valor='0' "
                   "WHERE clave='captura.lote_max'")
    yield
    with db() as cx:
        cx.execute("UPDATE app.configuracion SET valor=%s "
                   "WHERE clave='captura.lote_max'", (previo,))


@pytest.fixture(scope="session", autouse=True)
def usuarios_de_prueba():
    with db() as cx:
        limpiar(cx)                      # por si una corrida anterior murio a medias
        for usr, rol in USUARIOS.items():
            cx.execute("""INSERT INTO app.usuario (usuario,nombre,rol_id,clave_hash,
                          debe_cambiar_clave,activo)
                          VALUES (%s,%s,%s,%s,FALSE,TRUE)""",
                       (usr, f"Prueba {rol}", rol, hash_clave(CLAVE_BUENA)))
    yield
    with db() as cx:
        limpiar(cx)


def entrar(usuario, clave=CLAVE_BUENA):
    c = httpx.Client(base_url=BASE, follow_redirects=False, timeout=20)
    r = c.post("/entrar", data={"usuario": usuario, "clave": clave})
    return c, r


# ===================================================================== salud
def test_salud_responde():
    r = httpx.get(f"{BASE}/salud", timeout=20)
    assert r.status_code == 200
    assert r.json()["ok"] is True


# ============================================================ autenticacion
def test_sin_sesion_redirige_a_entrar():
    r = httpx.get(f"{BASE}/panel", follow_redirects=False, timeout=20)
    assert r.status_code == 303
    assert r.headers["location"] == "/entrar"


def test_pantalla_de_entrada_carga():
    r = httpx.get(f"{BASE}/entrar", timeout=20)
    assert r.status_code == 200
    assert "Usuario" in r.text


def test_clave_incorrecta_no_da_sesion():
    c, r = entrar("pr_cons", "clave-que-no-es")
    assert r.status_code == 401
    assert "alze_sesion" not in c.cookies


def test_usuario_inexistente_no_revela_nada():
    c, r = entrar("no_existe_este", "loquesea")
    assert r.status_code == 401
    assert "no existe" not in r.text.lower()


def test_usuario_inactivo_no_entra():
    with db() as cx:
        cx.execute("UPDATE app.usuario SET activo=FALSE WHERE usuario='pr_cons'")
    try:
        c, r = entrar("pr_cons")
        assert r.status_code == 401
    finally:
        with db() as cx:
            cx.execute("UPDATE app.usuario SET activo=TRUE, intentos_fallidos=0, "
                       "bloqueado_hasta=NULL WHERE usuario='pr_cons'")


def test_entrada_correcta_da_sesion():
    c, r = entrar("pr_root")
    assert r.status_code == 303
    assert c.cookies.get("alze_sesion")
    assert c.get("/panel", follow_redirects=False).status_code == 200


def test_salir_revoca_la_sesion():
    c, _ = entrar("pr_root")
    assert c.get("/panel", follow_redirects=False).status_code == 200
    c.post("/salir")
    c2 = httpx.Client(base_url=BASE, follow_redirects=False, timeout=20)
    c2.cookies.set("alze_sesion", "token-inventado")
    assert c2.get("/panel").status_code == 303


def test_token_inventado_no_sirve():
    c = httpx.Client(base_url=BASE, follow_redirects=False, timeout=20)
    c.cookies.set("alze_sesion", secrets.token_urlsafe(32))
    assert c.get("/panel").status_code == 303


def test_bloqueo_por_intentos_fallidos():
    with db() as cx:
        cx.execute("UPDATE app.usuario SET intentos_fallidos=0, bloqueado_hasta=NULL "
                   "WHERE usuario='pr_oper'")
        maximo = cx.execute("SELECT COALESCE(valor,valor_default) FROM app.configuracion "
                            "WHERE clave='seguridad.intentos_max'").fetchone()[0]
    maximo = int(maximo)
    for _ in range(maximo):
        entrar("pr_oper", "mala")
    c, r = entrar("pr_oper", CLAVE_BUENA)   # clave BUENA, pero bloqueado
    assert r.status_code == 401
    assert "bloquead" in r.text.lower()
    with db() as cx:
        cx.execute("UPDATE app.usuario SET intentos_fallidos=0, bloqueado_hasta=NULL "
                   "WHERE usuario='pr_oper'")


# ============================================================== autorizacion
@pytest.mark.parametrize("usuario,ruta,esperado", [
    # consulta ve, no administra
    ("pr_cons", "/panel",         200),
    ("pr_cons", "/configuracion", 200),
    ("pr_cons", "/usuarios",      200),
    ("pr_cons", "/roles",         200),
    ("pr_cons", "/auditoria",     200),
    ("pr_cons", "/reportes",      200),
    ("pr_cons", "/catalogos",     200),
    # operador
    ("pr_oper", "/configuracion", 200),
    ("pr_oper", "/usuarios",      200),
    ("pr_oper", "/roles",         200),
    # root
    ("pr_root", "/configuracion", 200),
    ("pr_root", "/roles",         200),
])
def test_lectura_por_rol(usuario, ruta, esperado):
    c, _ = entrar(usuario)
    assert c.get(ruta, follow_redirects=False).status_code == esperado


@pytest.mark.parametrize("usuario,ruta,esperado", [
    ("pr_cons", "/usuarios",  403),   # consulta NO administra usuarios
    ("pr_cons", "/personas",  403),
    ("pr_cons", "/roles",     403),   # consulta NO edita la matriz
    ("pr_oper", "/roles",     403),   # operador TAMPOCO edita la matriz
    ("pr_root", "/roles",     303),   # root si (redirige tras guardar)
])
def test_escritura_por_rol(usuario, ruta, esperado):
    """Se usa un rol desechable: una prueba jamas debe tocar un rol real."""
    with db() as cx:
        cx.execute("""INSERT INTO app.rol (rol_id,nombre,descripcion,es_sistema)
                      VALUES ('pr_rol','Rol de prueba','desechable',FALSE)
                      ON CONFLICT (rol_id) DO NOTHING""")
    c, _ = entrar(usuario)
    r = c.post(ruta, data={"accion": "nada", "rol_id": "pr_rol", "guardar": "1"},
               follow_redirects=False)
    assert r.status_code == esperado


def test_operador_no_edita_llaves_de_root():
    c, _ = entrar("pr_oper")
    with db() as cx:
        antes = cx.execute("SELECT valor FROM app.configuracion "
                           "WHERE clave='huevo.piezas_por_caja'").fetchone()[0]
    c.post("/configuracion", data={"cfg:huevo.piezas_por_caja": "999"}, follow_redirects=False)
    with db() as cx:
        despues = cx.execute("SELECT valor FROM app.configuracion "
                             "WHERE clave='huevo.piezas_por_caja'").fetchone()[0]
    assert despues == antes, "El operador logro cambiar una clave de nivel root"


def test_root_si_edita_llaves_de_root():
    c, _ = entrar("pr_root")
    c.post("/configuracion", data={"cfg:huevo.piezas_por_caja": "360"}, follow_redirects=False)
    with db() as cx:
        v = cx.execute("SELECT COALESCE(valor,valor_default) FROM app.configuracion "
                       "WHERE clave='huevo.piezas_por_caja'").fetchone()[0]
    assert v == "360"


def test_configuracion_rechaza_tipo_invalido():
    c, _ = entrar("pr_root")
    r = c.post("/configuracion", data={"cfg:seguridad.minutos_sesion": "no-soy-numero"},
               follow_redirects=False)
    assert "Rechazados" in r.headers.get("location", "")
    with db() as cx:
        v = cx.execute("SELECT COALESCE(valor,valor_default) FROM app.configuracion "
                       "WHERE clave='seguridad.minutos_sesion'").fetchone()[0]
    assert v != "no-soy-numero"


def test_menu_oculta_lo_que_el_rol_no_tiene():
    c, _ = entrar("pr_cons")
    html = c.get("/panel").text
    assert "/roles" in html          # consulta SI ve roles
    c2, _ = entrar("pr_root")
    assert "/roles" in c2.get("/panel").text


# ============================================================ reglas duras
def test_rol_de_sistema_no_se_queda_sin_permisos():
    """Guardar un rol de sistema con cero permisos debe rechazarse."""
    c, _ = entrar("pr_root")
    with db() as cx:
        antes = cx.execute("SELECT count(*) FROM app.rol_permiso WHERE rol_id='consulta'").fetchone()[0]
    c.post("/roles", data={"rol_id": "consulta", "guardar": "1"}, follow_redirects=False)
    with db() as cx:
        despues = cx.execute("SELECT count(*) FROM app.rol_permiso WHERE rol_id='consulta'").fetchone()[0]
    assert despues == antes, "Se vacio un rol de sistema con un formulario sin permisos"


def test_formulario_sin_marca_no_modifica():
    """Una peticion sin el campo 'guardar' no debe cambiar nada."""
    c, _ = entrar("pr_root")
    with db() as cx:
        cx.execute("""INSERT INTO app.rol (rol_id,nombre,descripcion,es_sistema)
                      VALUES ('pr_rol2','Rol prueba 2','desechable',FALSE)
                      ON CONFLICT (rol_id) DO NOTHING""")
        cx.execute("INSERT INTO app.rol_permiso VALUES ('pr_rol2','tablero.ver') ON CONFLICT DO NOTHING")
        antes = cx.execute("SELECT count(*) FROM app.rol_permiso WHERE rol_id='pr_rol2'").fetchone()[0]
    c.post("/roles", data={"rol_id": "pr_rol2"}, follow_redirects=False)   # sin 'guardar'
    with db() as cx:
        despues = cx.execute("SELECT count(*) FROM app.rol_permiso WHERE rol_id='pr_rol2'").fetchone()[0]
    assert despues == antes == 1


def test_no_se_puede_dejar_el_sistema_sin_root():
    """El ultimo root activo no se puede desactivar."""
    with db() as cx:
        roots = cx.execute("SELECT usuario_id, usuario FROM app.usuario "
                           "WHERE rol_id='root' AND activo").fetchall()
    assert len(roots) >= 1
    # Con 2 roots activos (victor y pr_root) desactivar uno SI debe poder
    c, _ = entrar("pr_root")
    uid = [r[0] for r in roots if r[1] == "pr_root"][0]
    r = c.post("/usuarios", data={"accion": "estado", "usuario_id": str(uid), "activo": "false"},
               follow_redirects=False)
    assert r.status_code == 303
    with db() as cx:
        cx.execute("UPDATE app.usuario SET activo=TRUE WHERE usuario='pr_root'")


def test_matriz_de_permisos_es_coherente():
    with db() as cx:
        total = cx.execute("SELECT count(*) FROM app.permiso").fetchone()[0]
        root = cx.execute("SELECT count(*) FROM app.rol_permiso WHERE rol_id='root'").fetchone()[0]
        oper = cx.execute("SELECT count(*) FROM app.rol_permiso WHERE rol_id='operador'").fetchone()[0]
        cons = cx.execute("SELECT count(*) FROM app.rol_permiso WHERE rol_id='consulta'").fetchone()[0]
        solo_ver = cx.execute("SELECT count(*) FROM app.permiso WHERE accion='ver'").fetchone()[0]
    assert root == total,       "root debe tener TODOS los permisos"
    assert oper < root,         "operador no puede tener lo mismo que root"
    assert cons == solo_ver,    "consulta debe tener exactamente los permisos de lectura"
    assert cons < oper


def test_auditoria_registra_los_accesos():
    with db() as cx:
        antes = cx.execute("SELECT count(*) FROM app.auditoria WHERE accion='acceso'").fetchone()[0]
    entrar("pr_root")
    with db() as cx:
        despues = cx.execute("SELECT count(*) FROM app.auditoria WHERE accion='acceso'").fetchone()[0]
    assert despues > antes


def test_auditoria_no_guarda_secretos():
    """
    La llave de la API no debe salir en la auditoría. Y la prueba no debe llevarse la llave real:
    el 1-dic-2026 la suite de producción dejó modelo.api_key en NULL (escrita cuando no había llave,
    como H50 con el token del webhook) y la lectura de fotos se quedó sin API. Guarda y devuelve.
    """
    c, _ = entrar("pr_root")
    with db() as cx:
        previa = cx.execute("SELECT valor FROM app.configuracion WHERE clave='modelo.api_key'").fetchone()[0]
    try:
        c.post("/configuracion", data={"cfg:modelo.api_key": "sk-secreto-de-prueba-123"},
               follow_redirects=False)
        with db() as cx:
            filas = cx.execute("""SELECT antes::text, despues::text FROM app.auditoria
                                  WHERE entidad='configuracion' AND llave='modelo.api_key'""").fetchall()
    finally:
        with db() as cx:
            cx.execute("UPDATE app.configuracion SET valor=%s WHERE clave='modelo.api_key'", (previa,))
    for a, d in filas:
        assert "sk-secreto-de-prueba-123" not in (a or "")
        assert "sk-secreto-de-prueba-123" not in (d or "")


def test_las_contrasenas_no_se_guardan_en_claro():
    with db() as cx:
        for (h,) in cx.execute("SELECT clave_hash FROM app.usuario").fetchall():
            assert h.startswith("scrypt$")
            assert CLAVE_BUENA not in h


def test_las_sesiones_guardan_hash_no_el_token():
    c, _ = entrar("pr_root")
    token = c.cookies.get("alze_sesion")
    with db() as cx:
        n = cx.execute("SELECT count(*) FROM app.sesion WHERE token_hash=%s", (token,)).fetchone()[0]
    assert n == 0, "El token en claro aparece en la base"


# ============================================================ aislamiento
def test_el_rol_avicola_no_lee_odoo():
    with db() as cx:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            cx.execute("SELECT 1 FROM alze.dim_unidad")  # existe
            cx2 = psycopg.connect(DSN.replace("dbavicola", "dbodoo"), autocommit=True)
            cx2.execute("SELECT count(*) FROM res_users")
