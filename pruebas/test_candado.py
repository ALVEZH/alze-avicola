"""
El candado de costo.

Victor pidió que por ningún motivo se genere un cobro fuera de la suscripción.
Estas pruebas existen para que esa promesa no dependa de mi palabra: comprueban
que **aunque haya una llave configurada**, el sistema se niega a facturar.
"""
import os
import sys

import pytest

sys.path.insert(0, "/opt/avicola/app")
os.environ.setdefault("AVICOLA_DB_DSN", next(
    l.split("=", 1)[1].strip() for l in open("/opt/avicola/.env", encoding="utf-8")
    if l.startswith("AVICOLA_DB_DSN=")))

import interprete  # noqa: E402
from test_bloque_a import db, entrar, usuarios_de_prueba  # noqa: E402,F401


@pytest.fixture
def candado(request):
    """Pone el candado como lo pida la prueba y lo devuelve a como estaba."""
    valor = request.param
    with db() as cx:
        previo = cx.execute("SELECT valor FROM app.configuracion "
                            "WHERE clave='modelo.solo_suscripcion'").fetchone()[0]
        cx.execute("UPDATE app.configuracion SET valor=%s "
                   "WHERE clave='modelo.solo_suscripcion'", (valor,))
    yield valor
    with db() as cx:
        cx.execute("UPDATE app.configuracion SET valor=%s "
                   "WHERE clave='modelo.solo_suscripcion'", (previo,))


def test_el_candado_nace_puesto():
    """Apagarlo debe ser una decisión consciente, no un descuido."""
    with db() as cx:
        f = cx.execute("""SELECT valor, valor_default, nivel_edicion, requerido
                          FROM app.configuracion WHERE clave='modelo.solo_suscripcion'"""
                       ).fetchone()
    assert f is not None, "No existe el candado"
    assert f[1] == "true", "El valor por omisión debe ser puesto"
    assert f[2] == "root", "Solo root debería poder quitarlo"
    # Nace puesto; desde el 25-nov-2026 (DEC-016) está quitado a propósito. Lo que se exige es
    # que el código refleje exactamente lo que dice la base, puesto o quitado.
    assert (f[0] or f[1]) in ("true", "false")
    assert interprete.solo_suscripcion() is ((f[0] or f[1]) != "false")


@pytest.mark.parametrize("candado", ["true"], indirect=True)
def test_con_candado_una_llave_configurada_se_ignora(candado, monkeypatch):
    """El caso que importa: alguien pega una llave y NO debe empezar a cobrar."""
    monkeypatch.setattr(interprete, "sesion_del_cliente", lambda: True)
    hay, fuente, nota = interprete.credenciales({"api_key": "sk-ant-de-prueba"})
    assert fuente == "suscripcion", f"Con candado puesto eligió «{fuente}»"
    assert "ignorando" in nota, "Debe decir que hay llave pero no se está usando"


@pytest.mark.parametrize("candado", ["true"], indirect=True)
def test_con_candado_una_llave_del_ambiente_se_ignora(candado, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-del-ambiente")
    monkeypatch.setattr(interprete, "sesion_del_cliente", lambda: True)
    _, fuente, _ = interprete.credenciales({})
    assert fuente == "suscripcion"


@pytest.mark.parametrize("candado", ["true"], indirect=True)
def test_con_candado_el_cliente_facturado_no_se_puede_ni_construir(candado):
    """Segunda barrera: aunque alguien lo llame directo, se niega."""
    with pytest.raises(RuntimeError, match="candado"):
        interprete.ClienteAnthropic(api_key="sk-ant-de-prueba")


@pytest.mark.parametrize("candado", ["true"], indirect=True)
def test_con_candado_y_sin_sesion_no_se_cae_al_camino_facturado(candado, monkeypatch):
    """Sin sesión NO debe usar la llave como plan B: debe quedarse quieto."""
    monkeypatch.setattr(interprete, "sesion_del_cliente", lambda: False)
    hay, fuente, nota = interprete.credenciales({"api_key": "sk-ant-de-prueba"})
    assert hay is False and fuente is None
    assert "candado" in nota.lower()


def test_si_la_base_no_responde_el_candado_se_queda_puesto(monkeypatch):
    """Un candado que se abre solo cuando algo falla no es un candado."""
    def truena():
        raise RuntimeError("base caída")
    monkeypatch.setattr(interprete, "_cx", truena)
    assert interprete.solo_suscripcion() is True


@pytest.mark.parametrize("candado", ["false"], indirect=True)
def test_quitando_el_candado_a_proposito_si_se_puede_facturar(candado):
    """
    El candado se puede quitar: es una decisión de Victor, no una jaula. Lo que
    no puede pasar es que se quite solo.
    """
    _, fuente, _ = interprete.credenciales({"api_key": "sk-ant-de-prueba"})
    assert fuente == "llave"


def test_el_candado_solo_lo_puede_tocar_root():
    """Un operador no lo quita ni lo pone: el valor queda exactamente como estaba."""
    c, _ = entrar("pr_oper")
    with db() as cx:
        antes = cx.execute("SELECT COALESCE(valor,valor_default) FROM app.configuracion "
                           "WHERE clave='modelo.solo_suscripcion'").fetchone()[0]
    for intento in ("false", "true"):
        c.post("/configuracion", data={"cfg:modelo.solo_suscripcion": intento, "guardar": "1"},
               follow_redirects=False)
        with db() as cx:
            v = cx.execute("SELECT COALESCE(valor,valor_default) FROM app.configuracion "
                           "WHERE clave='modelo.solo_suscripcion'").fetchone()[0]
        assert v == antes, f"Un operador pudo poner el candado en «{intento}»"


def test_si_hay_llave_configurada_es_a_proposito_y_quedo_en_la_auditoria():
    """
    Verificación del estado, no solo del mecanismo. Hasta el 25-nov-2026 aquí se exigía que
    no hubiera llave. Ese día Victor pidió leer por la API («usa la API que ya tenemos»): la
    llave existe, pero sólo vale si el candado se quitó a propósito y las dos cosas quedaron
    en la auditoría. Una llave con el candado puesto, o sin rastro, sigue siendo una falla.
    """
    with db() as cx:
        v = cx.execute("SELECT valor FROM app.configuracion WHERE clave='modelo.api_key'").fetchone()[0]
        if v is None:
            return
        candado = cx.execute("SELECT valor FROM app.configuracion "
                             "WHERE clave='modelo.solo_suscripcion'").fetchone()[0]
        rastro = cx.execute("SELECT count(*) FROM app.auditoria WHERE entidad='configuracion' "
                            "AND accion='config_editar' AND llave IN ('modelo.api_key','modelo.solo_suscripcion')"
                            ).fetchone()[0]
    assert candado == "false", "Hay una llave de API pero el candado sigue puesto: alguien la dejó a medias"
    assert rastro >= 2, "La llave y el candado cambiaron sin quedar en la auditoría"


def test_el_cliente_de_suscripcion_limpia_el_ambiente(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-suelta")
    monkeypatch.setenv("ANTHROPIC_AUTH_TOKEN", "token-suelto")
    e = interprete.ClienteClaudeCode(binario="/bin/true")._entorno()
    assert "ANTHROPIC_API_KEY" not in e and "ANTHROPIC_AUTH_TOKEN" not in e


@pytest.mark.parametrize("candado", ["true"], indirect=True)
def test_el_candado_reconoce_las_dos_formas_de_suscripcion(candado, tmp_path, monkeypatch):
    """
    Hueco real que tuvo el candado: cuando ignoraba la llave, solo miraba la
    sesión del cliente y se saltaba el perfil en disco. Con perfil pero sin
    sesión, decía que no había nada y se quedaba parado.
    """
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setattr(interprete, "sesion_del_cliente", lambda: False)
    perfiles = tmp_path / "credentials"
    perfiles.mkdir()
    (perfiles / "default.json").write_text("{}", encoding="utf-8")
    monkeypatch.setenv("ANTHROPIC_CONFIG_DIR", str(tmp_path))

    hay, fuente, nota = interprete.credenciales({"api_key": "sk-de-prueba"})
    assert hay is True and fuente == "suscripcion", "No reconoció el perfil en disco"
    assert "ignorando" in nota

    # Y al revés: sin perfil pero con sesión del cliente, también.
    monkeypatch.setenv("ANTHROPIC_CONFIG_DIR", str(tmp_path / "vacio"))
    monkeypatch.setattr(interprete, "sesion_del_cliente", lambda: True)
    _, fuente2, _ = interprete.credenciales({"api_key": "sk-de-prueba"})
    assert fuente2 == "suscripcion", "No reconoció la sesión del cliente"
