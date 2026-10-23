"""
Fase 1 — el camino de la suscripción.

Todo esto se prueba **sin iniciar sesión y sin gastar nada**: se pone un
cliente falso en disco, un guion que imita al de verdad, y se comprueba que
nuestro código lo invoque bien y entienda su respuesta.

Lo único que NO se puede probar aquí es que el cliente real conteste: eso
depende de que Victor inicie sesión en la VM. Está marcado como tal.
"""
import json
import os
import stat
import sys

import pytest

sys.path.insert(0, "/opt/avicola/app")
os.environ.setdefault("AVICOLA_DB_DSN", next(
    l.split("=", 1)[1].strip() for l in open("/opt/avicola/.env", encoding="utf-8")
    if l.startswith("AVICOLA_DB_DSN=")))

import interprete  # noqa: E402
from test_bloque_a import db, entrar, usuarios_de_prueba  # noqa: E402,F401

SOBRE_BUENO = {
    "type": "result", "subtype": "success", "is_error": False,
    "result": json.dumps({"filas": [{"caseta": "1", "edad": "76.6", "ex_inicial": "7500",
                                     "entradas": None, "mortalidad": "4", "salidas": None,
                                     "ex_final": "7496", "pct_mor": "0.05"}]}),
    "usage": {"input_tokens": 1200, "output_tokens": 300,
              "cache_read_input_tokens": 5000},
}


def guion_falso(tmp_path, sobre, codigo=0):
    """Un guion que se hace pasar por el cliente y escupe lo que se le diga."""
    ruta = tmp_path / "claude"
    ruta.write_text(
        "#!/bin/sh\n"
        f"cat <<'FIN'\n{json.dumps(sobre)}\nFIN\n"
        f"exit {codigo}\n", encoding="utf-8")
    ruta.chmod(ruta.stat().st_mode | stat.S_IEXEC | stat.S_IXGRP | stat.S_IXOTH)
    return str(ruta)


# ============================================ el cliente arma bien la llamada
def test_el_cliente_pide_salida_estructurada_y_solo_lectura(tmp_path):
    """
    Un modelo que transcribe hojas de granja no tiene por qué poder tocar nada
    más. Se comprueba que la invocación lo limite.
    """
    registro = tmp_path / "argumentos.txt"
    guion = tmp_path / "claude"
    guion.write_text(
        "#!/bin/sh\n"
        f'printf "%s\\n" "$@" > {registro}\n'
        f"cat <<'FIN'\n{json.dumps(SOBRE_BUENO)}\nFIN\n", encoding="utf-8")
    guion.chmod(guion.stat().st_mode | stat.S_IEXEC)

    c = interprete.ClienteClaudeCode(binario=str(guion), carpeta=str(tmp_path / "trabajo"))
    c.leer(b"\xff\xd8\xffimagen", "Transcribe el bloque de EXISTENCIA DE AVES.",
           {"type": "object", "properties": {"filas": {"type": "array"}}})

    args = registro.read_text(encoding="utf-8")
    assert "-p" in args, "Debe correr en modo no interactivo"
    assert "--output-format" in args and "json" in args
    assert "--json-schema" in args, "Sin esquema, la respuesta no viene estructurada"
    assert "--allowedTools" in args and "Read" in args
    assert "--add-dir" in args, "Debe abrir acceso solo a la carpeta de trabajo"


def test_no_deja_que_una_llave_suelta_empiece_a_facturar(tmp_path, monkeypatch):
    """
    Si hubiera una llave en el ambiente, el cliente la usaría y empezaría a
    generar factura sin avisar. Por este camino se quiere la suscripción.
    """
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-no-deberia-usarse")
    c = interprete.ClienteClaudeCode(binario="/bin/true")
    entorno = c._entorno()
    assert "ANTHROPIC_API_KEY" not in entorno
    assert "ANTHROPIC_AUTH_TOKEN" not in entorno


def test_la_imagen_temporal_se_borra_siempre(tmp_path):
    trabajo = tmp_path / "trabajo"
    guion = guion_falso(tmp_path, SOBRE_BUENO)
    c = interprete.ClienteClaudeCode(binario=guion, carpeta=str(trabajo))
    c.leer(b"\xff\xd8\xffimagen", "Transcribe el bloque de EXISTENCIA DE AVES.", {})
    assert list(trabajo.glob("hoja-*.jpg")) == [], "Quedó una foto suelta en el disco"


def test_si_el_cliente_falla_se_borra_igual(tmp_path):
    trabajo = tmp_path / "trabajo"
    guion = guion_falso(tmp_path, {"is_error": True}, codigo=1)
    c = interprete.ClienteClaudeCode(binario=guion, carpeta=str(trabajo))
    with pytest.raises(RuntimeError):
        c.leer(b"\xff\xd8\xffimagen", "Transcribe el bloque de EXISTENCIA DE AVES.", {})
    assert list(trabajo.glob("hoja-*.jpg")) == []


# ================================================ entiende bien la respuesta
def test_saca_el_resultado_del_sobre(tmp_path):
    contenido, uso = interprete.ClienteClaudeCode._interpretar_sobre(json.dumps(SOBRE_BUENO))
    assert contenido["filas"][0]["ex_final"] == "7496"
    assert uso["medido"] is True
    assert uso["entrada"] == 1200 + 5000, "El consumo en caché también cuenta"
    assert uso["salida"] == 300


def test_acepta_el_resultado_ya_como_objeto(tmp_path):
    sobre = {"result": {"filas": [{"caseta": "2"}]}, "usage": {"output_tokens": 10}}
    contenido, uso = interprete.ClienteClaudeCode._interpretar_sobre(json.dumps(sobre))
    assert contenido["filas"][0]["caseta"] == "2"


def test_sin_consumo_reportado_lo_dice_en_vez_de_poner_cero():
    """Un cero se leería como «no consumió nada», y eso no es lo mismo."""
    sobre = {"result": json.dumps({"filas": []})}
    _, uso = interprete.ClienteClaudeCode._interpretar_sobre(json.dumps(sobre))
    assert uso["medido"] is False


def test_un_error_del_cliente_no_se_confunde_con_un_resultado():
    sobre = {"is_error": True, "result": "límite de uso alcanzado"}
    with pytest.raises(RuntimeError, match="error"):
        interprete.ClienteClaudeCode._interpretar_sobre(json.dumps(sobre))


def test_una_respuesta_que_no_es_json_se_reporta_clara():
    with pytest.raises(RuntimeError, match="no devolvió JSON"):
        interprete.ClienteClaudeCode._interpretar_sobre("Error: not logged in")


# ============================================== elección de camino y costo
def test_sin_llave_se_elige_el_cliente_de_la_maquina(monkeypatch, tmp_path):
    """El camino acordado: si no hay llave, se usa la suscripción, no se falla."""
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setenv("ANTHROPIC_CONFIG_DIR", str(tmp_path))
    monkeypatch.setattr(interprete, "sesion_del_cliente", lambda: True)
    hay, fuente, nota = interprete.credenciales({})
    assert hay is True and fuente == "suscripcion"
    assert "sin factura nueva" in nota


def test_sobre_la_suscripcion_no_se_inventa_un_costo_en_dolares():
    """
    Poner un importe ahí sería inventar una factura que no existe. Se reportan
    los tokens y el costo queda vacío.
    """
    class Falso:
        fuente = "suscripcion"
        simulado = False

        def leer(self, imagen, instruccion, esquema):
            if "encabezado" in instruccion:
                return {"seccion": None, "fecha": None, "encargado": None,
                        "supervisor": None, "chofer": None, "observaciones": None,
                        "legible": True, "confianza": 0.5}, {"entrada": 100, "salida": 10}
            return {"filas": []}, {"entrada": 100, "salida": 10}

    import hashlib

    from test_bloque_b5 import limpiar_todo
    from test_bloque_b7 import foto
    datos = foto("costo-suscripcion")
    huella = hashlib.sha256(datos).hexdigest()
    limpiar_todo(huella)
    c, _ = entrar("pr_oper")
    import io as _io
    c.post("/imagenes/cargar",
           files={"archivos": ("r.jpg", _io.BytesIO(datos), "image/jpeg")},
           follow_redirects=False)
    with db() as cx:
        iid = cx.execute("SELECT imagen_id FROM alze.imagen WHERE huella=%s",
                         (huella,)).fetchone()[0]
    try:
        r = interprete.interpretar(iid, cliente=Falso(), doble=False)
    finally:
        limpiar_todo(huella)
    assert r["costo_usd"] is None, "Se inventó un costo en dólares sobre la suscripción"
    assert r["consumo"] == "plan"
    assert r["uso"]["entrada"] > 0, "Los tokens sí se reportan"


def test_el_cliente_esta_instalado_en_la_maquina():
    """Instalado dentro de /opt/avicola, sin tocar el sistema."""
    assert os.path.isfile(interprete.BIN_CLAUDE), "Falta el cliente de sesión"
    assert os.path.isfile(interprete.NODE_BIN), "Falta el Node propio del proyecto"
    assert interprete.BIN_CLAUDE.startswith("/opt/avicola/")
    assert interprete.NODE_BIN.startswith("/opt/avicola/")


@pytest.mark.skipif(
    not interprete.sesion_del_cliente() or not os.environ.get("ALZE_PROBAR_MODELO"),
    reason="Prueba que SÍ consume el plan: se corre a propósito con ALZE_PROBAR_MODELO=1")
def test_el_cliente_real_contesta():
    """
    La única prueba que habla con el modelo de verdad, y por eso **no corre
    sola**: hay que pedirla con `ALZE_PROBAR_MODELO=1`. Consume plan, poco,
    pero consume — y la suite se corre muchas veces al día.

        ALZE_PROBAR_MODELO=1 /opt/avicola/pruebas/correr.sh test_fase1.py
    """
    c = interprete.ClienteClaudeCode()
    contenido, uso = c.leer(
        open("/opt/avicola/pruebas/hoja-de-prueba.jpg", "rb").read()
        if os.path.isfile("/opt/avicola/pruebas/hoja-de-prueba.jpg") else b"",
        "Responde con filas vacías.",
        {"type": "object", "properties": {"filas": {"type": "array"}},
         "required": ["filas"]})
    assert "filas" in contenido
