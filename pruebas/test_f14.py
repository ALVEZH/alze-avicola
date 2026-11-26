"""
F14 (25/26-nov-2026) — leer por la API, con el gasto a la vista y la sección careada contra las aves.

Lo que enseñó el careo del Excel de Control de Producción al 24-nov:
  * La API rechazaba el esquema del bloque de producción (22 campos «string|null»): el modo
    facturado nunca había leído una hoja. Ahora las celdas viajan como string y «» vuelve null.
  * Una respuesta cortada por el tope de fichas llegaba como JSON roto; ahora es un error con nombre.
  * Los precios y el tope son parámetros; el costo de la hoja sale de ellos.
  * La hoja 26-11-21-S01 era de S04: pasó censo y capacidad, pero sus aves eran la mitad de la
    última existencia de S01. `revisar_casetas` ahora carea las aves contra la parvada.
"""
import json
import os
import sys
import types
from datetime import date, timedelta

import pytest

sys.path.insert(0, "/opt/avicola/app")
os.environ.setdefault("AVICOLA_DB_DSN", next(
    l.split("=", 1)[1].strip() for l in open("/opt/avicola/.env", encoding="utf-8")
    if l.startswith("AVICOLA_DB_DSN=")))

import interprete  # noqa: E402
from test_bloque_a import db, usuarios_de_prueba  # noqa: E402,F401
from test_candado import candado  # noqa: E402,F401

CAMPOS = interprete.CAMPOS["produccion"]


def _esquema_produccion():
    return {"type": "object", "additionalProperties": False,
            "properties": {"filas": interprete._celdas(CAMPOS)}, "required": ["filas"]}


def test_el_esquema_que_viaja_a_la_api_no_trae_uniones():
    """La API contesta 400 con más de ~20 campos «string|null»; el de producción tenía 22."""
    original = json.dumps(_esquema_produccion())
    assert original.count('["string", "null"]') == 22
    enviado = json.dumps(interprete._esquema_api(_esquema_produccion()))
    assert enviado.count('["string", "null"]') == 0
    assert enviado.count('"type": "string"') == 22
    # y no toca lo que no es celda
    assert interprete._esquema_api(interprete.ESQUEMA_REVISION)["properties"]["es_reporte"] == {
        "type": "boolean", "description": interprete.ESQUEMA_REVISION["properties"]["es_reporte"]["description"]}


def test_la_celda_vacia_vuelve_null_como_antes():
    d = interprete._sin_vacios({"filas": [{"caseta": "1", "blanco_cajas": "", "total_cajas": "0", "pct_prod": "?"}],
                                "seccion": "", "legible": True})
    assert d["filas"][0] == {"caseta": "1", "blanco_cajas": None, "total_cajas": "0", "pct_prod": "?"}
    assert d["seccion"] is None and d["legible"] is True


class _Respuesta:
    def __init__(self, texto, stop="end_turn"):
        self.content = [types.SimpleNamespace(type="text", text=texto)]
        self.usage = types.SimpleNamespace(input_tokens=1200, output_tokens=300)
        self.stop_reason = stop


class _Flujo:
    """Lo que devuelve messages.stream(): un contexto cuyo get_final_message() arma la respuesta."""
    def __init__(self, respuesta):
        self.respuesta = respuesta

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def get_final_message(self):
        return self.respuesta


class _SDK:
    """Un SDK de mentira que guarda lo que se le pidió y contesta lo que se le diga."""
    def __init__(self, respuesta):
        self.pedido = None
        self.messages = types.SimpleNamespace(stream=self._stream)
        self.respuesta = respuesta

    def _stream(self, **kw):
        self.pedido = kw
        return _Flujo(self.respuesta)


@pytest.mark.parametrize("candado", ["false"], indirect=True)
def test_el_cliente_de_la_api_manda_el_esquema_limpio_y_devuelve_null(candado, monkeypatch):
    sdk = _SDK(_Respuesta(json.dumps({"filas": [{c: "" for c in CAMPOS} | {"caseta": "1", "total_cajas": "67"}]})))
    monkeypatch.setattr(interprete, "solo_suscripcion", lambda: False)
    import anthropic
    monkeypatch.setattr(anthropic, "Anthropic", lambda api_key=None: sdk)
    c = interprete.ClienteAnthropic("sk-ant-de-prueba", "claude-opus-5-5", "high", "32000", ("4", "20"))
    datos, uso = c.leer(b"\xff\xd8\xff", "lee", _esquema_produccion())
    assert sdk.pedido["max_tokens"] == 32000 and sdk.pedido["model"] == "claude-opus-5-5"
    assert json.dumps(sdk.pedido["output_config"]["format"]["schema"]).count('["string", "null"]') == 0
    assert datos["filas"][0]["blanco_cajas"] is None and datos["filas"][0]["total_cajas"] == "67"
    assert uso == {"entrada": 1200, "salida": 300}
    assert c.precios == (4.0, 20.0) and c.fuente == "llave"


@pytest.mark.parametrize("candado", ["false"], indirect=True)
def test_una_respuesta_cortada_por_el_tope_es_un_error_con_nombre(candado, monkeypatch):
    sdk = _SDK(_Respuesta('{"filas": [{"caseta": "1", "blanco_ca', stop="max_tokens"))
    monkeypatch.setattr(interprete, "solo_suscripcion", lambda: False)
    import anthropic
    monkeypatch.setattr(anthropic, "Anthropic", lambda api_key=None: sdk)
    c = interprete.ClienteAnthropic("sk-ant-de-prueba", "claude-opus-5-5", "high", 1000)
    with pytest.raises(RuntimeError, match="tope de fichas"):
        c.leer(b"\xff\xd8\xff", "lee", _esquema_produccion())


def test_el_costo_sale_de_los_precios_del_cliente():
    cliente = types.SimpleNamespace(precios=(4.0, 20.0), fuente="llave")
    r = interprete._cerrar({"uso": {"entrada": 1_000_000, "salida": 100_000}}, cliente, 0)
    assert r["costo_usd"] == 6.0 and r["consumo"] == "facturado"
    r = interprete._cerrar({"uso": {"entrada": 1_000_000, "salida": 0}, "fuente": "suscripcion"},
                           types.SimpleNamespace(fuente="suscripcion"), 0)
    assert r["costo_usd"] is None and r["consumo"] == "plan"


def test_los_parametros_nuevos_existen_y_son_editables():
    with db() as cx:
        filas = dict(cx.execute("SELECT clave, coalesce(valor, valor_default) FROM app.configuracion WHERE clave IN "
                                "('modelo.precio_entrada_usd_m','modelo.precio_salida_usd_m','modelo.max_tokens',"
                                "'captura.aves_desvio_pct')").fetchall())
    assert set(filas) == {"modelo.precio_entrada_usd_m", "modelo.precio_salida_usd_m", "modelo.max_tokens",
                          "captura.aves_desvio_pct"}
    assert float(filas["modelo.precio_entrada_usd_m"]) > 0 and int(filas["modelo.max_tokens"]) >= 16000


def _seccion_con_existencia():
    """Una sección real con existencia vigente: devuelve (unidad, {caseta: ex_final}, día siguiente)."""
    with db() as cx:
        f = cx.execute("""SELECT c.unidad_id, max(fe.fecha) FROM alze.fact_existencia fe
                            JOIN alze.parvada p USING (parvada_id) JOIN alze.dim_caseta c ON c.caseta_id=p.caseta_id
                           WHERE fe.vigente AND fe.ex_final > 0 AND c.unidad_id='S01' GROUP BY 1""").fetchone()
        assert f, "S01 sin existencia vigente: la prueba necesita datos reales"
        unidad, ultimo = f
        filas = cx.execute("""SELECT DISTINCT ON (p.parvada_id) p.etiqueta_reporte, fe.ex_final
                                FROM alze.fact_existencia fe JOIN alze.parvada p USING (parvada_id)
                                JOIN alze.dim_caseta c ON c.caseta_id=p.caseta_id
                               WHERE c.unidad_id=%s AND fe.vigente AND fe.ex_final > 0
                               ORDER BY p.parvada_id, fe.fecha DESC""", (unidad,)).fetchall()
    from normalizador import etiqueta_caseta
    return unidad, {etiqueta_caseta(e): int(x) for e, x in filas}, (ultimo + timedelta(days=1)).isoformat()


def _bloques(aves):
    return {"produccion": [{"caseta": k, "total_cajas": "60", "total_restos": "0"} for k in aves],
            "existencia": [{"caseta": k, "ex_inicial": str(v), "ex_final": str(v - 5)} for k, v in aves.items()]}


def test_una_hoja_con_la_mitad_de_las_aves_no_es_de_esa_seccion():
    """26-11-21-S01: cinco casetas de S04 guardadas como S01 porque S04 cabe dentro de S01."""
    unidad, conocida, dia = _seccion_con_existencia()
    mitad = {k: v // 2 for k, v in conocida.items()}
    motivo = interprete.revisar_casetas(unidad, _bloques(mitad), 50, 10, fecha=dia, desvio_pct=25)
    assert motivo and "las aves no son las de S01" in motivo, motivo


def test_una_hoja_con_las_aves_de_la_parvada_pasa_y_el_cero_apaga_la_revision():
    unidad, conocida, dia = _seccion_con_existencia()
    casi = {k: v - max(1, v // 100) for k, v in conocida.items()}          # 1% de mortalidad
    assert interprete.revisar_casetas(unidad, _bloques(casi), 50, 10, fecha=dia, desvio_pct=25) is None
    mitad = {k: v // 2 for k, v in conocida.items()}
    assert interprete.revisar_casetas(unidad, _bloques(mitad), 50, 10, fecha=dia, desvio_pct=0) is None
    assert interprete.revisar_casetas(unidad, _bloques(mitad), 50, 10, fecha="no-es-fecha", desvio_pct=25) is None


def test_una_parvada_nueva_sin_existencia_previa_no_se_aparta():
    unidad, conocida, _ = _seccion_con_existencia()
    # Antes de cualquier existencia registrada no hay contra qué carear
    assert interprete.revisar_casetas(unidad, _bloques({k: v // 2 for k, v in conocida.items()}), 50, 10,
                                      fecha=date(2000, 1, 1).isoformat(), desvio_pct=25) is None


def test_el_costo_viaja_aunque_la_foto_se_descarte(usuarios_de_prueba):
    """Z13 (26-nov-2026): la revisión de una foto que no es hoja ya se pagó; el gasto del día la cuenta."""
    from test_bloque_b5 import ClienteFalso, imagen_de_prueba, jpeg, limpiar_todo
    iid, huella = imagen_de_prueba(jpeg("jerga-costo"))
    try:
        cliente = ClienteFalso(revision={"es_reporte": False, "arriba": "arriba", "que_es": "una jerga"})
        g, r = interprete.procesar_una(iid, cliente=cliente)
        assert g["ok"] is False and g["estado"] == "descartada"
        assert "costo_usd" in g and g["costo_usd"] == r.get("costo_usd")
    finally:
        limpiar_todo(huella)
