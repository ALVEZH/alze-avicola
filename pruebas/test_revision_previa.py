"""
Revisión previa, fecha careada y renglones emparejados (sql_f4, 30-oct-2026).

Nacen de la primera hoja de octubre leída de verdad: la sección 9 del
18-oct-2026 (imagen 1497) salió como 26-02-18-S09 con la producción entera
en blanco. Venía de lado y no se enderezó; la fecha se leyó en febrero y
nadie lo marcó; y una lectura nombró los renglones «1..6» y la otra
«CASETA 1..6», así que ninguno empató. Además, de 540 fotos del grupo, 321
no eran hojas.

Todo con el cliente falso: ninguna prueba gasta plan.
"""
import io
import sys
from datetime import date, datetime, timezone

import pytest

sys.path.insert(0, "/opt/avicola/app")

import interprete  # noqa: E402
import preparacion  # noqa: E402
from test_bloque_a import db, usuarios_de_prueba  # noqa: E402,F401
from test_bloque_b5 import (CABEZA, FILAS, REPORTE, ClienteFalso,  # noqa: E402
                            imagen_de_prueba, jpeg, limpiar_todo)


def estado_de(iid):
    with db() as cx:
        return cx.execute("SELECT estado, nota FROM alze.imagen WHERE imagen_id=%s",
                          (iid,)).fetchone()


# ================================================================ revisión
def test_lo_que_no_es_hoja_se_descarta_sin_pagar_la_lectura():
    iid, huella = imagen_de_prueba(jpeg("jerga"))
    try:
        cliente = ClienteFalso(revision={"es_reporte": False, "arriba": "arriba",
                                         "que_es": "una jerga sobre una mesa"})
        r = interprete.interpretar(iid, cliente=cliente, doble=True)
        assert r["ok"] is False and r.get("no_es_reporte") is True
        assert len(cliente.llamadas) == 1, "Se leyó una foto que no era hoja"
        assert interprete.apartar(iid, r) == "descartada"
        estado, nota = estado_de(iid)
        assert estado == "descartada" and "jerga" in nota, "La nota debe decir qué se vio"
    finally:
        limpiar_todo(huella)


def test_la_revision_va_con_la_foto_reducida():
    iid, huella = imagen_de_prueba(jpeg("reducida", tam=(3000, 2200)))
    try:
        cliente = ClienteFalso()
        interprete.interpretar(iid, cliente=cliente, doble=False)
        from PIL import Image
        chica = Image.open(io.BytesIO(cliente.imagenes[0]))
        grande = Image.open(io.BytesIO(cliente.imagenes[1]))
        assert max(chica.size) <= interprete.LADO_REVISION
        assert max(grande.size) > interprete.LADO_REVISION, "La lectura sí va completa"
    finally:
        limpiar_todo(huella)


def test_la_hoja_de_lado_se_endereza_antes_de_leer():
    iid, huella = imagen_de_prueba(jpeg("de-lado", tam=(900, 700)))
    try:
        cliente = ClienteFalso(revision={"es_reporte": True, "arriba": "derecha",
                                         "que_es": "hoja de reporte de lado"})
        r = interprete.interpretar(iid, cliente=cliente, doble=False)
        from PIL import Image
        leida = Image.open(io.BytesIO(cliente.imagenes[1]))
        ancho, alto = (int(x) for x in r["preparacion"]["final"].split("x"))
        assert leida.size == (alto, ancho), "La foto no se giró antes de leer"
        assert any("girada 90°" in p for p in r["preparacion"]["pasos"])
    finally:
        limpiar_todo(huella)


def test_el_giro_sube_el_titulo_que_quedaba_a_la_derecha():
    """El sentido importa: girar al revés deja la hoja de cabeza."""
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (400, 300), "white")
    ImageDraw.Draw(im).rectangle([380, 0, 399, 299], fill="black")   # el «título», a la derecha
    buf = io.BytesIO()
    im.save(buf, format="JPEG")
    datos, nota = preparacion.girar(buf.getvalue(), "derecha")
    g = Image.open(io.BytesIO(datos)).convert("L")
    assert g.size == (300, 400)
    assert g.getpixel((150, 8)) < 60, "El título debió quedar arriba"
    assert g.getpixel((150, 390)) > 200
    assert "a la derecha" in nota


def test_derecha_ya_no_se_gira():
    datos = jpeg("derecho")
    assert preparacion.girar(datos, "arriba") == (datos, None)
    assert preparacion.girar(datos, None) == (datos, None)


# ============================================================== encabezado
def test_dos_encabezados_distintos_no_crean_reporte():
    iid, huella = imagen_de_prueba(jpeg("dos-fechas"))
    try:
        cliente = ClienteFalso(cabezas=[dict(CABEZA), {**CABEZA, "fecha": "2026-02-01"}])
        r = interprete.interpretar(iid, cliente=cliente, doble=True)
        assert r["ok"] is False and r.get("requiere_captura") is True
        assert "fecha" in r["motivo"]
        assert len(cliente.llamadas) == 3, "Con la llave en duda no se leen los bloques"
        assert interprete.apartar(iid, r) == "ilegible"
        assert estado_de(iid)[0] == "ilegible"
    finally:
        limpiar_todo(huella)


def test_la_seccion_se_escribe_como_el_catalogo():
    assert interprete._normalizar_seccion("9") == "S09"
    assert interprete._normalizar_seccion("S9") == "S09"
    assert interprete._normalizar_seccion(" s 03 ") == "S03"
    assert interprete._normalizar_seccion("CC") == "CC"
    assert interprete._normalizar_seccion(None) is None


# =================================================================== fecha
@pytest.mark.fecha_real
def test_la_fecha_que_no_cuadra_con_la_foto_se_aparta():
    """El caso de la hoja 1497: foto del 19-oct, hoja leída como de otro mes."""
    iid, huella = imagen_de_prueba(jpeg("fecha-mala"), nombre="IMG-20261019-WA0001.jpg")
    try:
        cliente = ClienteFalso()            # su encabezado dice 2026-01-02
        r = interprete.interpretar(iid, cliente=cliente, doble=False)
        assert r["ok"] is False and r.get("fecha_dudosa") is True
        assert "19-10-2026" in r["motivo"] and "nombre del archivo" in r["motivo"]
        assert len(cliente.llamadas) == 2, "Con la fecha en duda no se leen los bloques"
    finally:
        limpiar_todo(huella)


@pytest.mark.fecha_real
def test_la_fecha_que_cuadra_pasa():
    iid, huella = imagen_de_prueba(jpeg("fecha-buena"), nombre="IMG-20260103-WA0001.jpg")
    try:
        r = interprete.interpretar(iid, cliente=ClienteFalso(), doble=False)
        assert r["ok"] is True and set(r["bloques"]) == set(interprete.CAMPOS)
    finally:
        limpiar_todo(huella)


@pytest.mark.fecha_real
def test_la_llegada_sale_del_nombre_y_si_no_de_cuando_entro():
    entro = datetime(2026, 10, 30, 22, 33, tzinfo=timezone.utc)
    llegada = interprete.fecha_de_llegada
    assert llegada({"nombre_origen": "IMG-20261019-WA0012.jpg", "recibida_en": entro}) == \
        (date(2026, 10, 19), "nombre del archivo")
    assert llegada({"nombre_origen": "20261008-170205_ACEF.jpg", "recibida_en": entro})[0] == \
        date(2026, 10, 8)
    # 22:33 UTC del 30 todavía es 30 en México; el nombre sin fecha cae a la llegada
    assert llegada({"nombre_origen": "whatsapp-AC8F", "recibida_en": entro}) == \
        (date(2026, 10, 30), "llegada al sistema")
    assert llegada({"nombre_origen": "IMG-20261399-WA1.jpg", "recibida_en": entro})[0] == \
        date(2026, 10, 30), "Una fecha imposible en el nombre no se usa"
    assert llegada({"origen": "webhook", "nombre_origen": "whatsapp-AC20261019FF",
                    "recibida_en": entro})[0] == date(2026, 10, 30), \
        "El id hexadecimal de un mensaje no es una fecha"


def test_revisar_fecha():
    llegada = date(2026, 10, 19)
    assert interprete.revisar_fecha("2026-10-18", llegada, 15) is None
    assert interprete.revisar_fecha("2026-10-20", llegada, 15) is None, "Un día de holgura"
    assert "después" in interprete.revisar_fecha("2026-10-22", llegada, 15)
    assert "243 días" in interprete.revisar_fecha("2026-02-18", llegada, 15)
    assert "no es una fecha" in interprete.revisar_fecha("18-oct-26", llegada, 15)
    assert interprete.revisar_fecha("2026-02-18", None, 15) is None, \
        "Sin llegada conocida no se inventa un rango"


# =============================================================== renglones
def test_caseta_con_y_sin_la_palabra_es_el_mismo_renglon():
    a = [{"caseta": "CASETA 1", "blanco_cajas": "149", "total_restos": "3 + 67"},
         {"caseta": "CASETA 2", "blanco_cajas": "90", "total_restos": "—"},
         {"caseta": "TOTAL", "blanco_cajas": "239", "total_restos": None}]
    b = [{"caseta": "1", "blanco_cajas": "149", "total_restos": "3+67"},
         {"caseta": "2", "blanco_cajas": "90", "total_restos": None},
         {"caseta": "Total", "blanco_cajas": "239", "total_restos": "-"}]
    filas, dif = interprete._comparar(a, b, "caseta")
    assert dif == [], f"Decían lo mismo y se marcó como distinto: {dif}"
    assert [f["caseta"] for f in filas] == ["1", "2", "TOTAL"]
    assert filas[0]["total_restos"] == "3 + 67", "Se guarda lo que escribió la primera lectura"


def test_lo_que_de_verdad_difiere_se_sigue_marcando():
    filas, dif = interprete._comparar([{"caseta": "CASETA 1", "blanco_cajas": "149"}],
                                      [{"caseta": "1", "blanco_cajas": "148"}], "caseta")
    assert filas[0]["blanco_cajas"] == "?" and len(dif) == 1


def test_las_etiquetas_reales_del_censo_no_se_mutilan():
    for etiqueta in ("C1", "2R", "4.1", "D2"):
        assert interprete._llave_renglon(etiqueta, "caseta") == etiqueta
    assert interprete._llave_renglon("Caseta 2R", "caseta") == "2R"
    assert interprete._llave_renglon("CAS. 1", "caseta") == "1", "Así la escribe S08"
    assert interprete._llave_renglon("Cas 4.1", "caseta") == "4.1"
    assert interprete._llave_renglon("Caja", "envase") == "CAJA", "En envases no se quita nada"


def test_un_renglon_repetido_no_se_pierde():
    filas, dif = interprete._comparar([{"caseta": "1", "x": "a"}, {"caseta": "1", "x": "b"}],
                                      [{"caseta": "1", "x": "a"}, {"caseta": "1", "x": "b"}],
                                      "caseta")
    assert len(filas) == 2 and dif == []


# ==================================================================== cupo
def test_el_plan_sin_cupo_detiene_la_lectura_y_no_pierde_la_foto():
    iid, huella = imagen_de_prueba(jpeg("sin-cupo"))
    try:
        cliente = ClienteFalso(falla="Claude AI usage limit reached|1761872400", veces_falla=5)
        r = interprete.interpretar(iid, cliente=cliente, doble=True)
        assert r["ok"] is False and r.get("limite") is True
        assert len(cliente.llamadas) == 1, "Sin cupo, no se reintenta ni se sigue"
        assert interprete.apartar(iid, r) == "recibida"
        assert estado_de(iid)[0] == "recibida", "La foto debe quedar para la siguiente corrida"
    finally:
        limpiar_todo(huella)


def test_reconoce_los_avisos_de_limite():
    assert interprete.es_limite_de_uso("Claude AI usage limit reached|1761872400")
    assert interprete.es_limite_de_uso("You've hit your limit · resets 3am")
    assert not interprete.es_limite_de_uso("overloaded_error")


# ============================================================ normalizador
def test_una_raya_en_el_papel_no_tumba_la_normalizacion():
    import normalizador
    assert normalizador.a_piezas("—", "—", 360) == 0, "Una raya es «nada», y nada es cero"
    assert normalizador.a_piezas("2", "–", 360) == 720
    assert normalizador.a_piezas("1", "3+67", 360) == 1507
    assert normalizador.a_entero("-") is None
    assert normalizador.a_decimal(" — ") is None


# ======================================================= renglones en blanco
def test_un_renglon_en_blanco_no_es_una_caseta():
    assert interprete._renglon_vacio({"caseta": "3", "blanco_cajas": None, "pct_prod": "—"},
                                     "caseta")
    assert interprete._renglon_vacio({"caseta": "4", "consumo": None, "es_silo": "no",
                                      "tinta": "negra"}, "caseta")
    assert not interprete._renglon_vacio({"caseta": "1", "blanco_cajas": "0"}, "caseta"), \
        "Un cero escrito sí es dato"


def test_un_renglon_en_blanco_que_solo_vio_una_lectura_no_es_duda():
    vacio = {"caseta": "CASETA 5", "blanco_cajas": None, "pct_prod": None}
    filas, dif = interprete._comparar([{"caseta": "1", "blanco_cajas": "9"}, vacio],
                                      [{"caseta": "1", "blanco_cajas": "9"}], "caseta")
    assert dif == [] and len(filas) == 1


class ConCasetasEnBlanco(ClienteFalso):
    def leer(self, imagen, instruccion, esquema):
        datos, uso = super().leer(imagen, instruccion, esquema)
        if "filas" in datos:
            campos = list(datos["filas"][0])
            datos["filas"].append({c: None for c in campos} | {campos[0]: "CASETA 5"})
        return datos, uso


def test_las_casetas_en_blanco_no_llegan_a_la_capa_cruda():
    iid, huella = imagen_de_prueba(jpeg("en-blanco"))
    try:
        r = interprete.interpretar(iid, cliente=ConCasetasEnBlanco(), doble=True)
        for bloque, filas in r["bloques"].items():
            assert len(filas) == len(FILAS[bloque]), f"{bloque}: entró un renglón en blanco"
    finally:
        limpiar_todo(huella)


# ================================================== las marcas de la lectura
def test_normalizar_no_borra_las_celdas_en_duda():
    """La hoja 26-10-18-S09 tenía 19 celdas en duda y la pantalla mostraba 0."""
    iid, huella = imagen_de_prueba(jpeg("r5-se-queda"))
    try:
        r = interprete.interpretar(
            iid, cliente=ClienteFalso(variar={"produccion": ("blanco_cajas", "71")}), doble=True)
        assert interprete.guardar(r)["ok"] is True
        assert interprete.reprocesar(REPORTE) is None
        with db() as cx:
            n = cx.execute("SELECT count(*) FROM alze.validacion WHERE reporte_id=%s "
                           "AND regla='R5' AND NOT resuelta", (REPORTE,)).fetchone()[0]
        assert n >= 1, "Normalizar borró las marcas de la doble lectura"
    finally:
        limpiar_todo(huella)


def test_un_total_sin_cajas_no_se_toma_como_el_total():
    """26-10-18-S09: TOTAL con las cajas en duda y 74 restos salía como 74 piezas."""
    iid, huella = imagen_de_prueba(jpeg("total-sin-cajas"))
    try:
        r = interprete.interpretar(
            iid, cliente=ClienteFalso(variar={"produccion": ("total_cajas", "81")}), doble=True)
        assert interprete.guardar(r)["ok"] is True
        assert interprete.reprocesar(REPORTE) is None
        with db() as cx:
            total = cx.execute("SELECT piezas_total FROM alze.fact_produccion "
                               "WHERE reporte_id=%s AND vigente", (REPORTE,)).fetchone()[0]
        # blanco 17×360+9 + roto1 12 + manchado 1×360 = 6,501; los puros restos serían 1,147
        assert total == 6501, f"Se tomó {total} como total de la caseta"
    finally:
        limpiar_todo(huella)


def test_una_lectura_que_no_leyo_la_fecha_se_repite_una_vez():
    """Hoja 1408: una lectura dio 2026-10-08 y la otra null; no se contradicen, una no leyó."""
    iid, huella = imagen_de_prueba(jpeg("fecha-sin-leer"))
    try:
        cliente = ClienteFalso(cabezas=[dict(CABEZA), {**CABEZA, "fecha": None}, dict(CABEZA)])
        r = interprete.interpretar(iid, cliente=cliente, doble=True)
        assert r["ok"] is True and r.get("encabezado_repetido") is True
        assert r["encabezado"]["fecha"] == CABEZA["fecha"]
        assert len(cliente.llamadas) == 12, "Revisión + 3 encabezados + 4 bloques × 2"
    finally:
        limpiar_todo(huella)


def test_si_al_repetir_dice_otra_fecha_se_aparta():
    iid, huella = imagen_de_prueba(jpeg("fecha-repetida-distinta"))
    try:
        cliente = ClienteFalso(cabezas=[dict(CABEZA), {**CABEZA, "fecha": None},
                                        {**CABEZA, "fecha": "2026-01-03"}])
        r = interprete.interpretar(iid, cliente=cliente, doble=True)
        assert r["ok"] is False and r.get("requiere_captura") is True
        assert len(cliente.llamadas) == 4, "Con la fecha en duda no se leen los bloques"
    finally:
        limpiar_todo(huella)


def test_la_etiqueta_y_la_edad_como_las_escribe_s08():
    import normalizador
    assert normalizador.etiqueta_caseta("CAS. 1") == "1"
    assert normalizador.etiqueta_caseta(" caseta  5 ") == "5"
    assert normalizador.etiqueta_caseta("C1") == "C1", "Una etiqueta real del censo no se toca"
    assert normalizador.etiqueta_caseta("TOTAL") == "TOTAL"
    assert normalizador.partir_edad("30+1") == (30, 1)
    assert normalizador.partir_edad("76.6") == (76, 6)


# ========================================================= sección vs censo
class ConOtrasCasetas(ClienteFalso):
    """Una hoja de otra sección: casetas que S03 no tiene."""

    def leer(self, imagen, instruccion, esquema):
        datos, uso = super().leer(imagen, instruccion, esquema)
        for f in datos.get("filas", []):
            if f.get("caseta") == "1":
                f["caseta"] = "CASETA 7"
        return datos, uso


def test_una_hoja_con_casetas_de_otra_seccion_se_aparta():
    """1410: era S04 y se leyó S09; sus casetas no son las de S09."""
    iid, huella = imagen_de_prueba(jpeg("otra-seccion"))
    try:
        # Por el mismo camino que la tarea y el botón: la primera versión de esta
        # prueba llamaba interpretar() y apartar() a mano, y no vio que guardar
        # se brincaba la detención porque «había bloques».
        hecho, r = interprete.procesar_una(iid, cliente=ConOtrasCasetas())
        assert r.get("seccion_dudosa") is True and r.get("detenida") is True
        assert "S03" in r["motivo"] and "7" in r["motivo"]
        assert hecho["ok"] is False and hecho["estado"] == "ilegible"
        with db() as cx:
            assert cx.execute("SELECT count(*) FROM alze.reporte WHERE reporte_id=%s",
                              (REPORTE,)).fetchone()[0] == 0, "Se guardó una hoja apartada"
            assert cx.execute("SELECT estado FROM alze.imagen WHERE imagen_id=%s",
                              (iid,)).fetchone()[0] == "ilegible"
    finally:
        limpiar_todo(huella)


def test_una_hoja_buena_por_el_mismo_camino_se_guarda_y_limpia_la_nota():
    iid, huella = imagen_de_prueba(jpeg("buena-camino"))
    try:
        with db() as cx:
            cx.execute("UPDATE alze.imagen SET nota='Se aparta para captura a mano' "
                       "WHERE imagen_id=%s", (iid,))
        hecho, _ = interprete.procesar_una(iid, cliente=ClienteFalso())
        assert hecho["ok"] is True and hecho["reporte_id"] == REPORTE
        with db() as cx:
            estado, nota = cx.execute("SELECT estado, nota FROM alze.imagen WHERE imagen_id=%s",
                                      (iid,)).fetchone()
            n = cx.execute("SELECT count(*) FROM alze.fact_produccion WHERE reporte_id=%s",
                           (REPORTE,)).fetchone()[0]
        assert estado == "procesada" and nota is None, "Quedó la nota de un intento viejo"
        assert n >= 1, "Lo guardado no se normalizó"
    finally:
        limpiar_todo(huella)


def test_casetas_que_si_son_de_la_seccion_pasan():
    assert interprete.revisar_casetas(
        "S03", {"produccion": [{"caseta": "1"}, {"caseta": "TOTAL"}]}, 50) is None
    assert "S03" in interprete.revisar_casetas(
        "S03", {"existencia": [{"caseta": "7"}, {"caseta": "8"}, {"caseta": "1"}]}, 50)
    assert interprete.revisar_casetas("S03", {}, 50) is None, "Sin casetas no hay contra qué"


# ======================================================== tinta y guardado
class ConTintaAzul(ClienteFalso):
    def leer(self, imagen, instruccion, esquema):
        datos, uso = super().leer(imagen, instruccion, esquema)
        for f in datos.get("filas", []):
            if "tinta" in f:
                f["tinta"] = "azul"
        return datos, uso


def test_una_tinta_azul_no_tumba_el_guardado():
    """26-10-11-S05 trae el alimento en azul y la base sólo acepta roja o negra."""
    iid, huella = imagen_de_prueba(jpeg("tinta-azul"))
    try:
        hecho, _ = interprete.procesar_una(iid, cliente=ConTintaAzul())
        assert hecho["ok"] is True, hecho
        with db() as cx:
            tinta = cx.execute("SELECT tinta FROM alze.raw_alimento WHERE reporte_id=%s",
                               (REPORTE,)).fetchone()[0]
            ajustes = cx.execute("SELECT detalle->'ajustes' FROM alze.interpretacion "
                                 "WHERE imagen_id=%s", (iid,)).fetchone()[0]
        assert tinta is None
        assert ajustes and "azul" in ajustes[0], "El cambio tiene que quedar anotado"
    finally:
        limpiar_todo(huella)


def test_si_guardar_truena_no_queda_nada_a_medias_y_el_lote_sigue(monkeypatch):
    iid, huella = imagen_de_prueba(jpeg("guardar-truena"))
    try:
        mapa = dict(interprete.MAPA_BLOQUE)
        mapa["envases"] = ("alze.tabla_que_no_existe", "etiqueta_envase", "envase")
        monkeypatch.setattr(interprete, "MAPA_BLOQUE", mapa)
        hecho, _ = interprete.procesar_una(iid, cliente=ClienteFalso())
        assert hecho["ok"] is False and hecho["estado"] == "error"
        assert "No se pudo guardar" in hecho["motivo"]
        with db() as cx:
            assert cx.execute("SELECT count(*) FROM alze.reporte WHERE reporte_id=%s",
                              (REPORTE,)).fetchone()[0] == 0, "Quedó un reporte a medias"
            assert cx.execute("SELECT count(*) FROM alze.raw_produccion WHERE reporte_id=%s",
                              (REPORTE,)).fetchone()[0] == 0
            assert cx.execute("SELECT estado FROM alze.imagen WHERE imagen_id=%s",
                              (iid,)).fetchone()[0] == "error", \
                "Debe salir de la fila: si sigue «recibida» se relee y truena otra vez"
    finally:
        limpiar_todo(huella)


def test_una_celda_que_no_es_numero_no_tumba_la_normalizacion():
    import normalizador
    assert normalizador.a_piezas("148", "L-234 CH-242", 360) is None
    assert normalizador.a_piezas("abc", None, 360) is None
    assert normalizador.a_piezas("148", "12", 360) == 148 * 360 + 12


def test_un_porcentaje_sin_punto_no_tumba_la_normalizacion():
    """S09 del 10-oct escribe «7492» por 74.92: no cabía en numeric(5,2) y tronaba el reporte."""
    iid, huella = imagen_de_prueba(jpeg("pct-sin-punto"))
    try:
        r = interprete.interpretar(
            iid, cliente=ClienteFalso(variar={"produccion": ("pct_prod", "8840")}), doble=False)
        r["bloques"]["produccion"][0]["pct_prod"] = "8840"
        assert interprete.guardar(r)["ok"] is True
        assert interprete.reprocesar(REPORTE) is None, "La normalización tronó"
        with db() as cx:
            dec = cx.execute("SELECT pct_prod_declarado FROM alze.fact_produccion "
                             "WHERE reporte_id=%s AND vigente", (REPORTE,)).fetchone()[0]
        assert dec is None
    finally:
        limpiar_todo(huella)


# ================================================ capacidad y reporte tomado
class ConMuchasAves(ClienteFalso):
    """Una hoja de una sección grande (S11, 107 mil aves en la caseta 1) leída como S03."""

    def leer(self, imagen, instruccion, esquema):
        datos, uso = super().leer(imagen, instruccion, esquema)
        for f in datos.get("filas", []):
            if "ex_final" in f:
                f["ex_inicial"], f["ex_final"] = "107329", "107296"
        return datos, uso


def test_una_caseta_con_mas_aves_de_las_que_caben_se_aparta():
    iid, huella = imagen_de_prueba(jpeg("muchas-aves"))
    try:
        hecho, r = interprete.procesar_una(iid, cliente=ConMuchasAves())
        assert r.get("seccion_dudosa") is True, r.get("motivo")
        assert "107,296" in r["motivo"] and "caben" in r["motivo"]
        assert hecho["estado"] == "ilegible"
    finally:
        limpiar_todo(huella)


def test_otra_foto_del_mismo_reporte_no_lo_pisa():
    """1439 (S11 leída S01) pisó a 1438 (S01 del 13-oct): la segunda se aparta."""
    # Las dos se suben ANTES de leer: imagen_de_prueba limpia el reporte de prueba
    # al empezar, y subir la segunda después borraría lo que guardó la primera.
    iid1, huella1 = imagen_de_prueba(jpeg("primera-foto"))
    iid2, huella2 = imagen_de_prueba(jpeg("segunda-foto"), nombre="otra.jpg")
    try:
        assert interprete.procesar_una(iid1, cliente=ClienteFalso())[0]["ok"] is True
        hecho, _ = interprete.procesar_una(iid2, cliente=ClienteFalso())
        assert hecho["ok"] is False and hecho["estado"] == "ilegible"
        assert f"foto {iid1}" in hecho["motivo"]
        with db() as cx:
            ligada = cx.execute("SELECT imagen_id FROM alze.imagen WHERE reporte_id=%s",
                                (REPORTE,)).fetchall()
        assert [x[0] for x in ligada] == [iid1], "El reporte cambió de foto"
    finally:
        limpiar_todo(huella2)
        limpiar_todo(huella1)


# ========================================================== recorte y año
def test_sin_recorte_la_foto_se_manda_completa():
    from PIL import Image
    ruta = "/tmp/prueba_sin_recorte.jpg"
    im = Image.new("RGB", (900, 1200), (40, 40, 40))
    im.paste((255, 255, 255), (100, 400, 800, 1100))     # hoja clara sobre fondo oscuro
    im.save(ruta)
    try:
        _, con = interprete.preparar_imagen(ruta, recortar=True)
        _, sin = interprete.preparar_imagen(ruta, recortar=False)
        assert any(p.startswith("recortar") for p in con["pasos"])
        assert not any(p.startswith("recortar") for p in sin["pasos"]), "Recortó con el recorte apagado"
    finally:
        import os
        os.remove(ruta)


@pytest.mark.fecha_real
def test_un_anio_imposible_cuenta_como_no_leido_y_se_repite():
    """1463/1464: una lectura dio 2026-10-15 y la otra 2025-10-15."""
    iid, huella = imagen_de_prueba(jpeg("anio-imposible"), nombre="IMG-20260103-WA0001.jpg")
    try:
        cliente = ClienteFalso(cabezas=[dict(CABEZA), {**CABEZA, "fecha": "2025-01-02"}, dict(CABEZA)])
        r = interprete.interpretar(iid, cliente=cliente, doble=True)
        assert r["ok"] is True and r.get("encabezado_repetido") is True, r.get("motivo")
        assert r["encabezado"]["fecha"] == CABEZA["fecha"]
    finally:
        limpiar_todo(huella)
