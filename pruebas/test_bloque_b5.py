"""
Pruebas de B5 — interpretación de imágenes.

Todo el camino se prueba con un cliente falso: no se gasta una sola llamada
real al modelo, y aun así se verifica lo que de verdad importa — que la doble
lectura deje vacío lo que no coincide, que nada nazca validado, y que una
foto que no se pudo identificar no invente un reporte.
"""
import io
import os
import sys

import pytest

sys.path.insert(0, "/opt/avicola/app")

import interprete  # noqa: E402
from test_bloque_a import BASE, db, entrar, usuarios_de_prueba  # noqa: E402,F401

SECCION = "S03"
FECHA = "2026-01-02"
REPORTE = "26-01-02-S03"


# =============================================================== utilidades
def jpeg(texto="X", tam=(900, 700)):
    """Una foto de verdad, distinta por prueba, para no chocar con la deduplicación."""
    from PIL import Image, ImageDraw
    im = Image.new("RGB", tam, "white")
    ImageDraw.Draw(im).text((20, 20), texto * 40, fill="black")
    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=80)
    return buf.getvalue()


CABEZA = {"seccion": SECCION, "fecha": FECHA, "encargado": "J. Pérez",
          "supervisor": "M. López", "chofer": "R. Díaz",
          "observaciones": "sin novedad", "legible": True, "confianza": 0.93}

FILAS = {
    "produccion": [
        {"caseta": "1", "blanco_cajas": "17", "blanco_restos": "9", "roto1_cajas": "0",
         "roto1_restos": "12", "roto2_cajas": None, "roto2_restos": None,
         "manchado_cajas": "1", "manchado_restos": "0", "fragil1_cajas": None,
         "fragil1_restos": None, "fragil2_cajas": None, "fragil2_restos": None,
         "yema_cajas": None, "yema_restos": None, "b1_cajas": None, "b1_restos": None,
         "extra_cajas": None, "extra_restos": None, "total_cajas": "18",
         "total_restos": "3+67", "pct_prod": "88.4"},
        {"caseta": "TOTAL", "blanco_cajas": "17", "blanco_restos": "9", "roto1_cajas": "0",
         "roto1_restos": "12", "roto2_cajas": None, "roto2_restos": None,
         "manchado_cajas": "1", "manchado_restos": "0", "fragil1_cajas": None,
         "fragil1_restos": None, "fragil2_cajas": None, "fragil2_restos": None,
         "yema_cajas": None, "yema_restos": None, "b1_cajas": None, "b1_restos": None,
         "extra_cajas": None, "extra_restos": None, "total_cajas": "18",
         "total_restos": "3+67", "pct_prod": None},
    ],
    "existencia": [
        {"caseta": "1", "edad": "76.6", "ex_inicial": "7500", "entradas": None,
         "mortalidad": "4", "salidas": None, "ex_final": "7496", "pct_mor": "0.05"},
    ],
    "alimento": [
        {"caseta": "1", "ex_inicial": "1200", "entrada": "0", "consumo": "820",
         "ex_final": "380", "tipo_alimento": "PST-1", "tinta": "negra", "es_silo": "no"},
    ],
    "envases": [
        {"envase": "CAJA", "ex_inicial": "40", "recibido": "0", "consumo": "18", "ex_final": "22"},
    ],
}


class ClienteFalso:
    """
    Imita al modelo sin gastar una llamada. `variar` cambia una celda en la
    segunda lectura para poder probar que la comparación la detecta.
    """

    def __init__(self, variar=None, falla=None, veces_falla=0, revision=None, cabezas=None):
        self.llamadas = []
        self.imagenes = []
        self.variar = variar or {}
        self.falla = falla
        self.veces_falla = veces_falla
        # Lo que contesta la revisión previa y, si se da, cada lectura del
        # encabezado en orden (para probar que dos encabezados distintos se detienen).
        self.revision = revision or {"es_reporte": True, "arriba": "arriba",
                                     "que_es": "hoja de reporte"}
        self.cabezas = list(cabezas or [])

    def leer(self, imagen, instruccion, esquema):
        self.llamadas.append(instruccion)
        self.imagenes.append(imagen)
        if self.falla and self.veces_falla > 0:
            self.veces_falla -= 1
            raise RuntimeError(self.falla)
        uso = {"entrada": 1500, "salida": 300}
        if instruccion == interprete.INSTRUCCION_REVISION:
            return dict(self.revision), uso
        if "encabezado" in instruccion:
            return dict(self.cabezas.pop(0) if self.cabezas else CABEZA), uso
        bloque = next(b for b, marca in (
            ("produccion", "PRODUCCIÓN"), ("existencia", "EXISTENCIA"),
            ("alimento", "ALIMENTO"), ("envases", "ENVASE")) if marca in instruccion)
        filas = [dict(f) for f in FILAS[bloque]]
        # La segunda vez que se pide el mismo bloque, se altera lo indicado
        if self.variar.get(bloque) and self.llamadas.count(instruccion) == 2:
            campo, valor = self.variar[bloque]
            filas[0][campo] = valor
        return {"filas": filas}, uso


def imagen_de_prueba(datos, nombre="reporte.jpg"):
    """Sube una foto y devuelve su imagen_id, ya limpia de corridas previas."""
    import hashlib
    huella = hashlib.sha256(datos).hexdigest()
    limpiar_todo(huella)
    c, _ = entrar("pr_oper")
    r = c.post("/imagenes/cargar",
               files={"archivos": (nombre, io.BytesIO(datos), "image/jpeg")},
               follow_redirects=False)
    assert r.status_code == 303, r.text
    with db() as cx:
        return cx.execute("SELECT imagen_id FROM alze.imagen WHERE huella=%s",
                          (huella,)).fetchone()[0], huella


def limpiar_todo(huella=None):
    for ext in (".jpg", ".png"):
        c = f"/opt/avicola/datos/imagenes/canonicas/{REPORTE}{ext}"
        if os.path.isfile(c):
            os.chmod(c, 0o600)
            os.remove(c)
    with db() as cx:
        cx.execute("DELETE FROM alze.interpretacion WHERE reporte_id=%s", (REPORTE,))
        for t in ("raw_produccion", "raw_existencia", "raw_alimento", "raw_envases",
                  "validacion"):
            cx.execute(f"DELETE FROM alze.{t} WHERE reporte_id=%s", (REPORTE,))
        for t in ("fact_produccion", "fact_existencia", "fact_alimento_caseta",
                  "fact_alimento_silo", "fact_envases"):
            cx.execute(f"DELETE FROM alze.{t} WHERE reporte_id=%s", (REPORTE,))
        cx.execute("UPDATE alze.imagen SET reporte_id=NULL WHERE reporte_id=%s", (REPORTE,))
        cx.execute("DELETE FROM alze.reporte WHERE reporte_id=%s", (REPORTE,))
        if huella:
            f = cx.execute("SELECT ruta FROM alze.imagen WHERE huella=%s", (huella,)).fetchone()
            cx.execute("DELETE FROM alze.interpretacion WHERE imagen_id IN "
                       "(SELECT imagen_id FROM alze.imagen WHERE huella=%s)", (huella,))
            cx.execute("DELETE FROM alze.imagen WHERE huella=%s", (huella,))
            if f and os.path.isfile(f[0]):
                os.chmod(f[0], 0o600)
                os.remove(f[0])


# ========================================================== preparación
def test_la_foto_se_endereza_y_se_reduce():
    datos = jpeg("A", tam=(4000, 3000))
    ruta = "/tmp/prueba_b5_grande.jpg"
    open(ruta, "wb").write(datos)
    try:
        salida, notas = interprete.preparar_imagen(ruta, lado_max=2576)
        assert notas["preparada"] is True
        assert notas["original"] == "4000x3000"
        assert max(int(x) for x in notas["final"].split("x")) == 2576
        assert len(salida) < len(datos), "Una foto preparada debe pesar menos, no más"
        assert salida.startswith(b"\xff\xd8\xff"), "El resultado debe seguir siendo un JPEG"
    finally:
        os.remove(ruta)


def test_una_foto_pequena_no_se_agranda():
    ruta = "/tmp/prueba_b5_chica.jpg"
    open(ruta, "wb").write(jpeg("B", tam=(600, 400)))
    try:
        _, notas = interprete.preparar_imagen(ruta)
        assert notas["final"] == "600x400", "Estirar una foto chica no agrega información"
    finally:
        os.remove(ruta)


def test_un_archivo_corrupto_no_tumba_la_preparacion():
    """Preparar es una mejora, nunca un requisito: si falla, se manda el original."""
    ruta = "/tmp/prueba_b5_corrupta.jpg"
    open(ruta, "wb").write(b"\xff\xd8\xff esto no abre")
    try:
        salida, notas = interprete.preparar_imagen(ruta)
        assert notas["preparada"] is False
        assert salida == b"\xff\xd8\xff esto no abre", "Debe devolver el original intacto"
    finally:
        os.remove(ruta)


# ========================================================== comparación
def test_lo_que_coincide_pasa_y_lo_que_no_se_deja_vacio():
    a = [{"caseta": "1", "blanco_cajas": "17", "blanco_restos": "9"}]
    b = [{"caseta": "1", "blanco_cajas": "17", "blanco_restos": "4"}]
    filas, dif = interprete._comparar(a, b, "caseta")
    assert filas[0]["blanco_cajas"] == "17", "Lo que coincide debe pasar tal cual"
    assert filas[0]["blanco_restos"] == "?", "Lo que no coincide NO se adivina: queda ilegible"
    assert len(dif) == 1 and dif[0]["campo"] == "blanco_restos"
    assert {dif[0]["a"], dif[0]["b"]} == {"9", "4"}, "La diferencia debe quedar registrada"


def test_un_renglon_que_solo_vio_una_lectura_se_marca():
    filas, dif = interprete._comparar(
        [{"caseta": "1", "x": "1"}, {"caseta": "2", "x": "2"}],
        [{"caseta": "1", "x": "1"}], "caseta")
    assert len(filas) == 2, "No se pierde el renglón: se conserva y se marca"
    assert any(d["campo"] == "(renglón completo)" for d in dif)


# ============================================================= reintento
def test_reintenta_ante_un_fallo_temporal():
    intentos = {"n": 0}

    def falla_dos_veces():
        intentos["n"] += 1
        if intentos["n"] < 3:
            raise RuntimeError("overloaded_error: server busy")
        return "listo"

    valor, error = interprete._con_reintento(falla_dos_veces, espera=0.01)
    assert valor == "listo" and error is None
    assert intentos["n"] == 3


def test_no_reintenta_ante_un_fallo_permanente():
    """Reintentar un error de credenciales solo quema tiempo y dinero."""
    intentos = {"n": 0}

    def siempre_falla():
        intentos["n"] += 1
        raise ValueError("invalid_api_key: authentication failed")

    valor, error = interprete._con_reintento(siempre_falla, espera=0.01)
    assert valor is None and "invalid_api_key" in error
    assert intentos["n"] == 1, "Un error permanente no se reintenta"


# ============================================================ interpretar
def test_lectura_sencilla_produce_los_cuatro_bloques():
    iid, huella = imagen_de_prueba(jpeg("sencilla"))
    try:
        cliente = ClienteFalso()
        r = interprete.interpretar(iid, cliente=cliente, doble=False)
        assert r["ok"] is True
        assert set(r["bloques"]) == {"produccion", "existencia", "alimento", "envases"}
        assert r["encabezado"]["seccion"] == SECCION
        assert len(cliente.llamadas) == 6, "Revisión + encabezado + 4 bloques, uno por llamada"
        assert r["uso"]["entrada"] > 0 and r["costo_usd"] > 0
        assert r["segundos"] >= 0
    finally:
        limpiar_todo(huella)


def test_la_doble_lectura_pregunta_dos_veces_cada_bloque():
    iid, huella = imagen_de_prueba(jpeg("doble"))
    try:
        cliente = ClienteFalso()
        r = interprete.interpretar(iid, cliente=cliente, doble=True)
        assert len(cliente.llamadas) == 11, "Revisión + encabezado y 4 bloques leídos dos veces"
        assert r["lecturas"] == 2
        assert r["discrepancias"] == [], "Dos lecturas idénticas no producen discrepancias"
    finally:
        limpiar_todo(huella)


def test_donde_las_dos_lecturas_difieren_la_celda_queda_vacia():
    iid, huella = imagen_de_prueba(jpeg("difieren"))
    try:
        cliente = ClienteFalso(variar={"produccion": ("blanco_cajas", "71")})
        r = interprete.interpretar(iid, cliente=cliente, doble=True)
        assert len(r["discrepancias"]) >= 1
        fila = next(f for f in r["bloques"]["produccion"] if f["caseta"] == "1")
        assert fila["blanco_cajas"] == "?", "17 contra 71 no se resuelve adivinando: queda ilegible"
        assert fila["blanco_restos"] == "9", "Lo demás del renglón sí pasa"
    finally:
        limpiar_todo(huella)


def test_sin_llave_configurada_lo_dice_claro_y_no_truena():
    iid, huella = imagen_de_prueba(jpeg("sin-llave"))
    try:
        with db() as cx:
            previo = cx.execute("SELECT valor FROM app.configuracion "
                                "WHERE clave='modelo.api_key'").fetchone()[0]
            cx.execute("UPDATE app.configuracion SET valor=NULL WHERE clave='modelo.api_key'")
        ambiente = os.environ.pop("ANTHROPIC_API_KEY", None)
        # Ahora que hay sesión de verdad, hay que simular que NO la hay: si no,
        # esta prueba mandaría una foto al modelo y gastaría el plan.
        monkeypatch = pytest.MonkeyPatch()
        monkeypatch.setattr(interprete, "sesion_del_cliente", lambda: False)
        try:
            r = interprete.interpretar(iid)
            assert r["ok"] is False and r.get("sin_llave") is True
            # Con el candado puesto NO ofrece la llave como salida («inicia sesión»); con el
            # candado quitado (DEC-016) la ofrece junto a la suscripción («iniciar sesión… o
            # configurar una llave»). En los dos casos dice claro que falta la credencial.
            assert "suscripci" in r["motivo"].lower()
            assert "sesión" in r["motivo"].lower()
            if interprete.solo_suscripcion():
                assert "configurar una llave" not in r["motivo"].lower()
        finally:
            monkeypatch.undo()
            if ambiente:
                os.environ["ANTHROPIC_API_KEY"] = ambiente
            with db() as cx:
                cx.execute("UPDATE app.configuracion SET valor=%s WHERE clave='modelo.api_key'",
                           (previo,))
    finally:
        limpiar_todo(huella)


def test_una_imagen_que_no_existe_no_truena():
    r = interprete.interpretar(99999999, cliente=ClienteFalso())
    assert r["ok"] is False and "no existe" in r["motivo"]


# =============================================================== guardado
def test_guardar_crea_el_reporte_y_la_capa_cruda():
    iid, huella = imagen_de_prueba(jpeg("guardar"))
    try:
        r = interprete.interpretar(iid, cliente=ClienteFalso(), doble=False)
        g = interprete.guardar(r)
        assert g["ok"] is True and g["reporte_id"] == REPORTE
        with db() as cx:
            rep = cx.execute("SELECT estado, unidad_id, supervisor, n_casetas_leidas "
                             "FROM alze.reporte WHERE reporte_id=%s", (REPORTE,)).fetchone()
            assert rep[0] == "transcrito", "Nada nace validado"
            assert rep[1] == SECCION and rep[2] == "M. López"
            assert rep[3] == 1, "El renglón TOTAL no es una caseta"
            prod = cx.execute("SELECT etiqueta_caseta, blanco_cajas, total_restos "
                              "FROM alze.raw_produccion WHERE reporte_id=%s ORDER BY fila",
                              (REPORTE,)).fetchall()
            assert [p[0] for p in prod] == ["1", "TOTAL"]
            assert prod[0][1] == "17"
            assert prod[0][2] == "3+67", "La capa cruda guarda literal lo que dice el papel"
            for t, n in (("raw_existencia", 1), ("raw_alimento", 1), ("raw_envases", 1)):
                assert cx.execute(f"SELECT count(*) FROM alze.{t} WHERE reporte_id=%s",
                                  (REPORTE,)).fetchone()[0] == n
    finally:
        limpiar_todo(huella)


def test_guardar_deja_la_bitacora_de_costo_y_tiempo():
    iid, huella = imagen_de_prueba(jpeg("costo"))
    try:
        r = interprete.interpretar(iid, cliente=ClienteFalso(), doble=True)
        interprete.guardar(r)
        with db() as cx:
            f = cx.execute("""SELECT lecturas,tokens_entrada,tokens_salida,costo_usd,
                                     segundos,discrepancias,modelo
                              FROM alze.interpretacion WHERE imagen_id=%s""", (iid,)).fetchone()
        assert f[0] == 2
        assert f[1] == 1500 * 11 and f[2] == 300 * 11, "Se cobran las 11 llamadas, no 1"
        assert float(f[3]) > 0 and float(f[4]) >= 0
        assert f[6], "Debe quedar registrado con qué modelo se leyó"
    finally:
        limpiar_todo(huella)


def test_la_imagen_queda_ligada_al_reporte():
    iid, huella = imagen_de_prueba(jpeg("ligada"))
    try:
        interprete.guardar(interprete.interpretar(iid, cliente=ClienteFalso(), doble=False))
        with db() as cx:
            f = cx.execute("SELECT estado, reporte_id, unidad_id, fecha_detectada "
                           "FROM alze.imagen WHERE imagen_id=%s", (iid,)).fetchone()
        assert f[0] == "procesada" and f[1] == REPORTE and f[2] == SECCION
        assert str(f[3]) == FECHA
    finally:
        limpiar_todo(huella)


def test_la_foto_se_renombra_a_su_nombre_canonico_sin_tocar_el_original():
    """Nombrar la foto por su contenido solo se pudo hacer al tener quién la leyera."""
    datos = jpeg("canonica")
    iid, huella = imagen_de_prueba(datos)
    canonica = f"/opt/avicola/datos/imagenes/canonicas/{REPORTE}.jpg"
    try:
        with db() as cx:
            original = cx.execute("SELECT ruta FROM alze.imagen WHERE imagen_id=%s",
                                  (iid,)).fetchone()[0]
        interprete.guardar(interprete.interpretar(iid, cliente=ClienteFalso(), doble=False))
        with db() as cx:
            nombre = cx.execute("SELECT archivo_canonico FROM alze.reporte WHERE reporte_id=%s",
                                (REPORTE,)).fetchone()[0]
        assert nombre == f"{REPORTE}.jpg"
        assert os.path.isfile(canonica), "La copia canónica no se escribió"
        assert open(canonica, "rb").read() == datos, "La copia no es idéntica a la foto recibida"
        assert os.path.isfile(original), "El original NO se mueve: es el respaldo"
        assert open(original, "rb").read() == datos
    finally:
        if os.path.isfile(canonica):
            os.chmod(canonica, 0o600)
            os.remove(canonica)
        limpiar_todo(huella)


def test_las_discrepancias_se_levantan_como_regla_r5():
    iid, huella = imagen_de_prueba(jpeg("r5"))
    try:
        r = interprete.interpretar(
            iid, cliente=ClienteFalso(variar={"produccion": ("blanco_cajas", "71")}), doble=True)
        interprete.guardar(r)
        with db() as cx:
            v = cx.execute("SELECT mensaje, valor_esperado, valor_hallado FROM alze.validacion "
                           "WHERE reporte_id=%s AND regla='R5'", (REPORTE,)).fetchall()
        assert len(v) >= 1, "Una celda en duda tiene que aparecer en la pantalla de validación"
        assert "coincidieron" in v[0][0]
        assert {v[0][1], v[0][2]} == {"17", "71"}
    finally:
        limpiar_todo(huella)


def test_sin_seccion_o_fecha_no_se_inventa_el_reporte():
    iid, huella = imagen_de_prueba(jpeg("sin-cabeza"))
    try:
        r = interprete.interpretar(iid, cliente=ClienteFalso(), doble=False)
        r["encabezado"]["fecha"] = None
        g = interprete.guardar(r)
        assert g["ok"] is False and g.get("requiere_captura") is True
        with db() as cx:
            assert cx.execute("SELECT count(*) FROM alze.reporte WHERE unidad_id=%s "
                              "AND fecha=%s", (SECCION, FECHA)).fetchone()[0] == 0
    finally:
        limpiar_todo(huella)


def test_una_seccion_fuera_del_catalogo_se_rechaza():
    iid, huella = imagen_de_prueba(jpeg("seccion-mala"))
    try:
        r = interprete.interpretar(iid, cliente=ClienteFalso(), doble=False)
        r["encabezado"]["seccion"] = "S99"
        g = interprete.guardar(r)
        assert g["ok"] is False and "catálogo" in g["motivo"]
    finally:
        limpiar_todo(huella)


def test_no_se_sobrescribe_un_reporte_ya_firmado():
    """Lo firmado por Control de Producción no lo pisa el modelo."""
    iid, huella = imagen_de_prueba(jpeg("firmado"))
    try:
        r = interprete.interpretar(iid, cliente=ClienteFalso(), doble=False)
        assert interprete.guardar(r)["ok"] is True
        with db() as cx:
            cx.execute("UPDATE alze.reporte SET estado='validado' WHERE reporte_id=%s", (REPORTE,))
        g = interprete.guardar(r)
        assert g["ok"] is False and "validado" in g["motivo"]
        with db() as cx:
            assert cx.execute("SELECT estado FROM alze.reporte WHERE reporte_id=%s",
                              (REPORTE,)).fetchone()[0] == "validado"
    finally:
        limpiar_todo(huella)


def test_una_columna_que_el_modelo_invente_no_pierde_el_renglon():
    iid, huella = imagen_de_prueba(jpeg("columna-rara"))
    try:
        r = interprete.interpretar(iid, cliente=ClienteFalso(), doble=False)
        r["bloques"]["produccion"][0]["columna_inventada"] = "??"
        assert interprete.guardar(r)["ok"] is True
        with db() as cx:
            n = cx.execute("SELECT count(*) FROM alze.raw_produccion WHERE reporte_id=%s",
                           (REPORTE,)).fetchone()[0]
            d = cx.execute("SELECT detalle FROM alze.interpretacion WHERE imagen_id=%s",
                           (iid,)).fetchone()[0]
        assert n == 2, "El renglón entra aunque traiga un campo de más"
        assert any("columna_inventada" in c for c in d["columnas_descartadas"])
    finally:
        limpiar_todo(huella)


def test_lo_guardado_se_puede_normalizar():
    """La prueba de que B5 y B1 hablan el mismo idioma."""
    import normalizador
    iid, huella = imagen_de_prueba(jpeg("normaliza"))
    try:
        interprete.guardar(interprete.interpretar(iid, cliente=ClienteFalso(), doble=False))
        res = normalizador.normalizar([REPORTE])[0]
        assert res["produccion"] >= 0 and res["existencia"] >= 0
        with db() as cx:
            estado = cx.execute("SELECT estado FROM alze.reporte WHERE reporte_id=%s",
                                (REPORTE,)).fetchone()[0]
        assert estado in ("transcrito", "normalizado", "revisado"), \
            "Normalizar no puede dar por buena una lectura del modelo"
    finally:
        limpiar_todo(huella)


# ================================================================ pantalla
def test_la_pantalla_de_interpretacion_abre():
    c, _ = entrar("pr_oper")
    r = c.get("/interpretacion", follow_redirects=False)
    assert r.status_code == 200
    assert "doble lectura" in r.text.lower()
    assert "Gasto de hoy" in r.text, "El costo tiene que estar a la vista, no escondido"


def test_consulta_no_puede_disparar_la_interpretacion():
    c, _ = entrar("pr_cons")
    assert c.get("/interpretacion", follow_redirects=False).status_code == 200
    r = c.post("/interpretacion/ejecutar", follow_redirects=False)
    assert r.status_code == 403


def test_operador_si_puede_disparar():
    c, _ = entrar("pr_oper")
    r = c.post("/interpretacion/ejecutar", follow_redirects=False)
    assert r.status_code == 303, "El operador tiene sistema.ejecutar"


def test_la_pantalla_avisa_cuando_falta_la_llave():
    with db() as cx:
        previo = cx.execute("SELECT valor FROM app.configuracion "
                            "WHERE clave='modelo.api_key'").fetchone()[0]
        cx.execute("UPDATE app.configuracion SET valor=NULL WHERE clave='modelo.api_key'")
    try:
        c, _ = entrar("pr_oper")
        html = c.get("/interpretacion").text
        # Sin llave puede seguir habiendo credencial: un perfil de sesion en
        # disco sirve igual y no genera factura. La pantalla dice cual aplica.
        if "No hay con qué hablarle al modelo" in html:
            assert "no se pierde" in html, "Debe decir qué pasa con las fotos mientras tanto"
            assert "iniciar sesión en el servidor" in html and "llave de API" in html,                 "Debe ofrecer los dos caminos, no solo la llave"
        else:
            assert "Corriendo sobre la suscripción" in html
            assert "no genera factura nueva" in html.lower()
    finally:
        with db() as cx:
            cx.execute("UPDATE app.configuracion SET valor=%s WHERE clave='modelo.api_key'",
                       (previo,))


def test_la_configuracion_de_interpretacion_esta_completa():
    with db() as cx:
        claves = {r[0] for r in cx.execute(
            "SELECT clave FROM app.configuracion WHERE grupo='Interpretación'").fetchall()}
    assert {"modelo.nombre", "modelo.esfuerzo", "captura.doble_lectura",
            "captura.lote_max"} <= claves


def test_el_manual_documenta_la_interpretacion():
    """Victor lo pidió explícito: qué hace, cuándo corre, cuánto cuesta, cómo se dispara."""
    c, _ = entrar("pr_cons")
    html = c.get("/manual").text
    for frase in ("La interpretación de las fotos", "Qué hace, exactamente", "Cuándo corre",
                  "Cuánto cuesta", "doble lectura", "R5", "sin desglosar",
                  "Interpretar las pendientes"):
        assert frase in html, f"El manual no explica: {frase}"


def test_el_horario_no_se_toca_desde_esta_pantalla():
    """B5 interpreta; el horario es B6. Que se note en la pantalla."""
    c, _ = entrar("pr_oper")
    html = c.get("/interpretacion").text
    assert "tarea programada" in html.lower()


# ================================================= con qué credencial corre
def test_un_perfil_de_sesion_en_disco_cuenta_como_credencial(tmp_path, monkeypatch):
    """
    El camino acordado desde la propuesta: correr sobre la suscripción, sin
    factura nueva. Durante un tiempo el código exigía llave de API y bloqueaba
    justamente esto.
    """
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    perfiles = tmp_path / "credentials"
    perfiles.mkdir()
    (perfiles / "default.json").write_text("{}", encoding="utf-8")
    monkeypatch.setenv("ANTHROPIC_CONFIG_DIR", str(tmp_path))
    hay, fuente, nota = interprete.credenciales({})
    assert hay is True
    assert fuente == "suscripcion"
    assert "sin factura nueva" in nota


def test_la_llave_de_api_se_declara_como_facturable(monkeypatch):
    """
    Solo con el candado de costo quitado a propósito. Con el candado puesto
    —que es como nace— la llave se ignora; eso lo prueba `test_candado.py`.
    """
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setattr(interprete, "solo_suscripcion", lambda: False)
    hay, fuente, nota = interprete.credenciales({"api_key": "sk-de-prueba"})
    assert hay is True and fuente == "llave"
    assert "factura" in nota


def test_sin_nada_apunta_a_la_suscripcion_no_a_la_llave(tmp_path, monkeypatch):
    """
    Con el candado de costo puesto, ofrecer la llave sería mandar a la persona
    justo a lo que se pidió evitar. Sin candado sí se ofrecen los dos caminos.
    """
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setenv("ANTHROPIC_CONFIG_DIR", str(tmp_path))
    monkeypatch.setattr(interprete, "sesion_del_cliente", lambda: False)

    monkeypatch.setattr(interprete, "solo_suscripcion", lambda: True)
    hay, fuente, nota = interprete.credenciales({})
    assert hay is False and fuente is None
    assert "suscripci" in nota
    assert "llave de API" not in nota, "Con candado no debe ofrecer facturar"

    monkeypatch.setattr(interprete, "solo_suscripcion", lambda: False)
    _, _, nota2 = interprete.credenciales({})
    assert "suscripci" in nota2 and "llave de API" in nota2


def test_el_candado_manda_sobre_la_llave(tmp_path, monkeypatch):
    """
    Regla nueva, puesta a pedido de Victor: aunque haya llave y aunque el SDK
    la prefiriera, con el candado de costo puesto se corre sobre la
    suscripción. La llave solo gana si alguien quita el candado a propósito.
    """
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    perfiles = tmp_path / "credentials"
    perfiles.mkdir()
    (perfiles / "default.json").write_text("{}", encoding="utf-8")
    monkeypatch.setenv("ANTHROPIC_CONFIG_DIR", str(tmp_path))

    monkeypatch.setattr(interprete, "solo_suscripcion", lambda: True)
    _, con_candado, _ = interprete.credenciales({"api_key": "sk-de-prueba"})
    assert con_candado == "suscripcion", "El candado no detuvo la llave"

    monkeypatch.setattr(interprete, "solo_suscripcion", lambda: False)
    _, sin_candado, _ = interprete.credenciales({"api_key": "sk-de-prueba"})
    assert sin_candado == "llave", "Sin candado, la llave debe poder usarse"
