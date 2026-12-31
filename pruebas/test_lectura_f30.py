"""
F30 (30-dic-2026) — caché de prompt al leer una hoja.

Una hoja se lee con 11 llamadas y diez llevan la misma foto. Sin caché cada llamada la pagaba completa (46,719 fichas de
entrada por hoja con claude-opus-5-5). Con la caché la foto lleva la marca `cache_control`, la API la escribe una vez y
las demás llamadas la leen a una fracción del precio. Lo que protegen estas pruebas:
  * la marca viaja sólo con el parámetro encendido, y en la foto, no en la instrucción;
  * el consumo trae lo escrito y lo leído de la caché, se acumula en la hoja y se guarda completo;
  * el costo los cuenta a su precio (sin esto, la hoja se vería más barata de lo que fue).
Ninguna llama a la API ni escribe en la base.
"""
import json
import os
import sys
import types

import pytest

sys.path.insert(0, os.environ.get("AVICOLA_APP", "/opt/avicola/app"))
os.environ.setdefault("AVICOLA_DB_DSN", "postgresql://no-se-usa/en-estas-pruebas")

import interprete  # noqa: E402


class _Respuesta:
    def __init__(self, escritas=0, leidas=0):
        self.content = [types.SimpleNamespace(type="text", text=json.dumps({"filas": []}))]
        self.usage = types.SimpleNamespace(input_tokens=700, output_tokens=300,
                                           cache_creation_input_tokens=escritas, cache_read_input_tokens=leidas)
        self.stop_reason = "end_turn"


class _Flujo:
    def __init__(self, respuesta):
        self.respuesta = respuesta

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def get_final_message(self):
        return self.respuesta


class _SDK:
    def __init__(self, respuesta):
        self.pedido = None
        self.respuesta = respuesta
        self.messages = types.SimpleNamespace(stream=self._stream)

    def _stream(self, **kw):
        self.pedido = kw
        return _Flujo(self.respuesta)


def _cliente(monkeypatch, respuesta, **kw):
    sdk = _SDK(respuesta)
    monkeypatch.setattr(interprete, "solo_suscripcion", lambda: False)
    import anthropic
    monkeypatch.setattr(anthropic, "Anthropic", lambda api_key=None: sdk)
    return interprete.ClienteAnthropic("sk-ant-de-prueba", "claude-opus-5-6", "high", "32000", ("4", "20"), **kw), sdk


ESQUEMA = {"type": "object", "properties": {"filas": {"type": "array"}}, "required": ["filas"]}


def test_con_la_cache_encendida_la_foto_lleva_la_marca_y_la_instruccion_no(monkeypatch):
    c, sdk = _cliente(monkeypatch, _Respuesta(), cache=True, precios_cache=("5", "0.2"))
    c.leer(b"\xff\xd8\xff", "lee el bloque", ESQUEMA)
    foto, instruccion = sdk.pedido["messages"][0]["content"]
    assert foto["type"] == "image" and foto["cache_control"] == {"type": "ephemeral"}, \
        "con modelo.cache_prompt encendido la foto tiene que viajar con cache_control"
    assert instruccion == {"type": "text", "text": "lee el bloque"}, \
        "la instrucción cambia en cada bloque: si llevara la marca, el prefijo dejaría de repetirse"


def test_con_la_cache_apagada_no_viaja_la_marca(monkeypatch):
    c, sdk = _cliente(monkeypatch, _Respuesta(), cache=False)
    c.leer(b"\xff\xd8\xff", "lee", ESQUEMA)
    assert "cache_control" not in sdk.pedido["messages"][0]["content"][0], \
        "con el parámetro apagado la lectura tiene que ser como antes de F30, sin caché"


def test_el_consumo_trae_lo_escrito_y_lo_leido_de_la_cache(monkeypatch):
    c, _ = _cliente(monkeypatch, _Respuesta(escritas=3000), cache=True)
    assert c.leer(b"\xff\xd8\xff", "lee", ESQUEMA)[1] == {"entrada": 700, "salida": 300, "cache_escritura": 3000}
    c, _ = _cliente(monkeypatch, _Respuesta(leidas=3000), cache=True)
    assert c.leer(b"\xff\xd8\xff", "lee", ESQUEMA)[1] == {"entrada": 700, "salida": 300, "cache_lectura": 3000}
    # sin caché la respuesta trae ceros: el consumo se ve como antes
    c, _ = _cliente(monkeypatch, _Respuesta(), cache=False)
    assert c.leer(b"\xff\xd8\xff", "lee", ESQUEMA)[1] == {"entrada": 700, "salida": 300}


def test_el_costo_cuenta_lo_escrito_y_lo_leido_a_su_precio():
    cliente = types.SimpleNamespace(precios=(4.0, 20.0), precios_cache=(5.0, 0.2), fuente="llave")
    uso = {"entrada": 1_000_000, "salida": 100_000, "cache_escritura": 1_000_000, "cache_lectura": 1_000_000}
    r = interprete._cerrar({"uso": uso}, cliente, 0)
    assert r["costo_usd"] == pytest.approx(4 + 2 + 5 + 0.2), \
        "el costo tiene que sumar entrada, salida, escritura (5/M) y lectura (0.2/M) de la caché"


def test_sin_precios_de_cache_se_supone_lo_mas_caro(monkeypatch):
    c, _ = _cliente(monkeypatch, _Respuesta(), cache=True, precios_cache=(None, None))
    assert c.precios_cache == (5.0, 0.4), "sin precio de caché: 1.25 y 0.1 veces la entrada, para no contar de menos"
    c, _ = _cliente(monkeypatch, _Respuesta(), cache=True, precios_cache=("6", "0.3"))
    assert c.precios_cache == (6.0, 0.3)


def test_la_hoja_acumula_la_cache_de_cada_llamada():
    total = {"entrada": 0, "salida": 0, "cache_escritura": 0, "cache_lectura": 0}
    interprete._acumular(total, {"entrada": 700, "salida": 300, "cache_escritura": 3000})
    interprete._acumular(total, {"entrada": 700, "salida": 250, "cache_lectura": 3000})
    interprete._acumular(total, {"entrada": 10, "salida": 5})          # cliente de demostración o sin caché
    assert total == {"entrada": 1410, "salida": 555, "cache_escritura": 3000, "cache_lectura": 3000}


def test_lo_que_se_guarda_como_entrada_incluye_la_cache():
    assert interprete.fichas_de_entrada({"entrada": 1410, "salida": 555, "cache_escritura": 3000,
                                         "cache_lectura": 3000}) == 7410, \
        "tokens_entrada tiene que seguir siendo todo lo que recibió el modelo, como antes de la caché"
    assert interprete.fichas_de_entrada({"entrada": 10, "salida": 5}) == 10


class _BaseFalsa:
    """Contesta SELECT COALESCE(valor, valor_default) de app.configuracion con lo que se le dé."""
    def __init__(self, valores):
        self.valores = valores

    def execute(self, sql, args=()):
        v = self.valores.get(args[0]) if args else None
        return types.SimpleNamespace(fetchone=lambda: {"v": v} if v is not None else None)


@pytest.mark.parametrize("valor,esperado", [("true", True), ("TRUE ", True), ("false", False), ("", False),
                                            ("sí", False), (None, False)])
def test_solo_true_enciende_la_cache(valor, esperado):
    cache, precios = interprete.opciones_de_cache(_BaseFalsa({"modelo.cache_prompt": valor,
                                                              "modelo.precio_cache_escritura_usd_m": "5",
                                                              "modelo.precio_cache_lectura_usd_m": "0.2"}))
    assert cache is esperado, f"modelo.cache_prompt={valor!r} tiene que dar cache={esperado}"
    assert precios == ("5", "0.2")
