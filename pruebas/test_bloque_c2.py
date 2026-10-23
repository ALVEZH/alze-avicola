"""
Pruebas de C2 — exportación a Excel.

Un archivo de Excel se abre fuera del sistema y ahí ya nadie puede
preguntarle nada: lo que diga, se cree. Por eso lo que más se prueba aquí
es que el archivo no mienta — que las celdas vacías sigan vacías, que las
piezas cuadren con la base, y que se pueda ver de qué reporte salió cada
renglón y si alguien lo firmó.
"""
import io
import os
import sys
from datetime import date

import openpyxl
import pytest

sys.path.insert(0, "/opt/avicola/app")
os.environ.setdefault("AVICOLA_DB_DSN", next(
    l.split("=", 1)[1].strip() for l in open("/opt/avicola/.env", encoding="utf-8")
    if l.startswith("AVICOLA_DB_DSN=")))

import exportador  # noqa: E402
from test_bloque_a import BASE, db, entrar, usuarios_de_prueba  # noqa: E402,F401

UNIDAD = "S03"
DESDE, HASTA = date(2026, 8, 1), date(2026, 8, 31)


@pytest.fixture(scope="module")
def libro():
    datos, resumen = exportador.construir(UNIDAD, DESDE, HASTA)
    if not resumen["renglones"]:
        pytest.skip("No hay producción capturada de S03 en el periodo de prueba")
    return openpyxl.load_workbook(io.BytesIO(datos)), resumen


# ============================================================== estructura
def test_el_libro_tiene_las_hojas_que_usa_la_seccion(libro):
    wb, resumen = libro
    assert any(n.startswith("C ") for n in wb.sheetnames), "Falta la hoja por parvada"
    assert "TOT" in wb.sheetnames
    assert "Origen del dato" in wb.sheetnames
    assert "Cómo se armó" in wb.sheetnames


def test_el_encabezado_es_el_del_libro_original(libro):
    """Si el encabezado no coincide, no se puede pegar en el libro de siempre."""
    wb, _ = libro
    ws = wb[next(n for n in wb.sheetnames if n.startswith("C "))]
    fila1 = [c.value for c in ws[1]]
    for etiqueta in ("PRODUCCION", "ROTO 1", "ROTO 2", "MANCHADO", "FRAGIL 1",
                     "FRAGIL 2", "YEMA", "B1", "TOTAL", "TOT. PZAS"):
        assert etiqueta in fila1, f"Falta el grupo {etiqueta} en la fila 1"
    assert any(str(v).startswith("EXTRA(") for v in fila1 if v), "EXTRA debe llevar su tamaño de caja"
    assert ws["A2"].value == "FECHA"
    assert [ws.cell(row=2, column=c).value for c in (2, 3, 4)] == ["C", "R", "%"]


def test_los_grupos_ocupan_tres_columnas_combinadas(libro):
    wb, _ = libro
    ws = wb[next(n for n in wb.sheetnames if n.startswith("C "))]
    anchos = {r.max_col - r.min_col + 1 for r in ws.merged_cells.ranges if r.min_row == 1
              and r.max_row == 1}
    assert anchos == {3}, f"Los grupos deben abarcar 3 columnas, se encontró {anchos}"


# ================================================================== cifras
def test_las_piezas_del_libro_cuadran_con_la_base(libro):
    wb, _ = libro
    with db() as cx:
        esperado = cx.execute("""
            SELECT COALESCE(sum(f.piezas_total),0)
            FROM alze.fact_produccion f
            JOIN alze.parvada p    ON p.parvada_id = f.parvada_id
            JOIN alze.dim_caseta c ON c.caseta_id  = p.caseta_id
            WHERE f.vigente AND c.unidad_id=%s AND f.fecha BETWEEN %s AND %s""",
            (UNIDAD, DESDE, HASTA)).fetchone()[0]
    tot = wb["TOT"]
    suma = sum(tot.cell(row=r, column=2).value or 0 for r in range(2, tot.max_row + 1))
    assert suma == esperado, f"El libro dice {suma:,} piezas y la base {esperado:,}"


def test_las_piezas_totales_salen_de_cajas_por_360_mas_restos(libro):
    """La aritmética del libro original: TOTAL R es una suma, no un residuo."""
    wb, _ = libro
    ws = wb[next(n for n in wb.sheetnames if n.startswith("C "))]
    fila1 = [c.value for c in ws[1]]
    col_total = fila1.index("TOTAL") + 1
    for r in range(3, min(ws.max_row, 12) + 1):
        c = ws.cell(row=r, column=col_total).value
        rest = ws.cell(row=r, column=col_total + 1).value
        pzas = ws.cell(row=r, column=col_total + 3).value
        if pzas is None:
            continue
        assert (c or 0) * 360 + (rest or 0) == pzas, f"Renglón {r} no cuadra"


def test_solo_produccion_y_total_llevan_cajas(libro):
    """Convención del libro original: los demás tipos van en piezas sueltas."""
    wb, _ = libro
    ws = wb[next(n for n in wb.sheetnames if n.startswith("C "))]
    # ROTO 1 empieza en la columna 5; su C debe ir siempre vacía
    for r in range(3, min(ws.max_row, 12) + 1):
        assert ws.cell(row=r, column=5).value in (None, ""), \
            "ROTO 1 no debe llevar cajas: el libro lo anota en piezas sueltas"


def test_un_null_se_queda_vacio_y_no_se_convierte_en_cero():
    """
    Es el error que más daño hace en un Excel: el cero se promedia, el hueco
    no. Si el sistema rellenara nulos con ceros, todos los promedios bajarían.
    """
    wb_datos, resumen = exportador.construir(UNIDAD, DESDE, HASTA)
    if not resumen["renglones"]:
        pytest.skip("Sin datos")
    with db() as cx:
        nulos = cx.execute("""
            SELECT f.fecha, p.etiqueta_reporte
            FROM alze.fact_produccion f
            JOIN alze.parvada p    ON p.parvada_id = f.parvada_id
            JOIN alze.dim_caseta c ON c.caseta_id  = p.caseta_id
            WHERE f.vigente AND c.unidad_id=%s AND f.fecha BETWEEN %s AND %s
              AND f.yema_piezas IS NULL LIMIT 1""", (UNIDAD, DESDE, HASTA)).fetchone()
    if not nulos:
        pytest.skip("No hay ningún null que comprobar en este periodo")
    wb = openpyxl.load_workbook(io.BytesIO(wb_datos))
    ws = wb[f"C {nulos[1]}"]
    fila = next(r for r in range(3, ws.max_row + 1)
                if ws.cell(row=r, column=1).value.date() == nulos[0])
    # YEMA es el séptimo grupo: columnas 20, 21, 22
    assert ws.cell(row=fila, column=21).value is None, \
        "Un null se exportó como cero: eso cambia los promedios de quien reciba el archivo"


def test_las_piezas_sin_desglosar_van_en_su_columna(libro):
    wb, _ = libro
    tot = wb["TOT"]
    assert tot.cell(row=1, column=5).value == "SIN DESGLOSAR"
    valores = [tot.cell(row=r, column=5).value for r in range(2, tot.max_row + 1)]
    assert all(v is not None for v in valores), "La columna no puede quedar en blanco"


# =========================================================== procedencia
def test_la_hoja_de_origen_dice_de_que_reporte_salio_cada_renglon(libro):
    wb, resumen = libro
    org = wb["Origen del dato"]
    assert [c.value for c in org[1]][:5] == [
        "FECHA", "PARVADA", "REPORTE", "ESTADO DEL DATO", "ESTADO DEL REPORTE"]
    assert org.max_row - 1 == resumen["renglones"], \
        "Cada renglón exportado debe poder rastrearse a su reporte"
    for r in range(2, org.max_row + 1):
        assert org.cell(row=r, column=3).value, "Hay un renglón sin reporte de origen"


def test_lo_no_firmado_grita_provisional(libro):
    wb, _ = libro
    org = wb["Origen del dato"]
    estados = {org.cell(row=r, column=4).value for r in range(2, org.max_row + 1)}
    assert estados <= {"firmado", "PROVISIONAL"}
    with db() as cx:
        sin_firmar = cx.execute("""
            SELECT count(*) FROM alze.fact_produccion f
            JOIN alze.parvada p    ON p.parvada_id = f.parvada_id
            JOIN alze.dim_caseta c ON c.caseta_id  = p.caseta_id
            WHERE f.vigente AND c.unidad_id=%s AND f.fecha BETWEEN %s AND %s
              AND f.estado <> 'validado'""", (UNIDAD, DESDE, HASTA)).fetchone()[0]
    if sin_firmar:
        assert "PROVISIONAL" in estados


def test_la_hoja_de_contexto_declara_lo_que_no_se_reprodujo(libro):
    """Copiar una columna sin saber qué mide es peor que dejarla fuera, y hay que decirlo."""
    wb, _ = libro
    texto = "\n".join(str(c.value) for c in wb["Cómo se armó"]["A"] if c.value)
    assert "no está documentado" in texto
    assert "NO que valga cero" in texto
    assert "sería inventar" in texto


def test_la_hoja_de_contexto_marca_la_diferencia_del_tamano_de_caja_extra(libro):
    """El libro histórico rotula EXTRA(200) y el sistema usa otro valor: hay que avisarlo."""
    wb, _ = libro
    texto = "\n".join(str(c.value) for c in wb["Cómo se armó"]["A"] if c.value)
    assert "EXTRA(200)" in texto
    assert "no lo cambia solo" in texto


# ================================================================ pantalla
def test_la_pantalla_de_exportar_abre():
    c, _ = entrar("pr_cons")
    r = c.get("/exportar", follow_redirects=False)
    assert r.status_code == 200
    assert "Origen del dato" in r.text


def test_la_descarga_devuelve_un_xlsx_de_verdad():
    c, _ = entrar("pr_oper")
    r = c.get(f"/exportar/produccion.xlsx?unidad={UNIDAD}&desde={DESDE}&hasta={HASTA}",
              follow_redirects=False)
    assert r.status_code == 200
    assert "spreadsheetml" in r.headers["content-type"]
    assert r.headers["content-disposition"].endswith('.xlsx"')
    assert r.content[:2] == b"PK", "No es un archivo de Excel"
    wb = openpyxl.load_workbook(io.BytesIO(r.content))
    assert "TOT" in wb.sheetnames


def test_una_unidad_inexistente_da_404():
    c, _ = entrar("pr_oper")
    assert c.get("/exportar/produccion.xlsx?unidad=S99",
                 follow_redirects=False).status_code == 404


def test_una_fecha_ilegible_se_rechaza_con_mensaje():
    c, _ = entrar("pr_oper")
    r = c.get(f"/exportar/produccion.xlsx?unidad={UNIDAD}&desde=ayer", follow_redirects=False)
    assert r.status_code == 400
    assert "AAAA-MM-DD" in r.text


def test_una_unidad_sin_datos_lo_dice_en_vez_de_bajar_un_libro_vacio():
    with db() as cx:
        vacia = cx.execute("""SELECT d.unidad_id FROM alze.dim_unidad d
                              LEFT JOIN alze.reporte r ON r.unidad_id = d.unidad_id
                              WHERE d.activa AND r.reporte_id IS NULL LIMIT 1""").fetchone()
    if not vacia:
        pytest.skip("Todas las unidades tienen datos")
    c, _ = entrar("pr_oper")
    r = c.get(f"/exportar/produccion.xlsx?unidad={vacia[0]}", follow_redirects=False)
    assert r.status_code == 303
    assert "todav" in r.headers["location"].lower() or "%" in r.headers["location"]


def test_la_exportacion_queda_en_auditoria():
    with db() as cx:
        antes = cx.execute("SELECT count(*) FROM app.auditoria "
                           "WHERE accion='exportar_excel'").fetchone()[0]
    c, _ = entrar("pr_oper")
    c.get(f"/exportar/produccion.xlsx?unidad={UNIDAD}", follow_redirects=False)
    with db() as cx:
        despues = cx.execute("SELECT count(*) FROM app.auditoria "
                             "WHERE accion='exportar_excel'").fetchone()[0]
    assert despues > antes, "Sacar datos del sistema tiene que dejar rastro"


def test_exportar_esta_en_la_navegacion():
    c, _ = entrar("pr_cons")
    assert 'href="/exportar"' in c.get("/panel").text


def test_las_hojas_van_en_el_orden_del_libro_original(libro):
    """C 1, C 1.1, C 2, C 2.1… Si se desordenan, quien las compara se pierde."""
    wb, _ = libro
    hojas = [n for n in wb.sheetnames if n.startswith("C ")]
    def clave(n):
        return [int(p) for p in n[2:].split(".")]
    assert hojas == sorted(hojas, key=clave), f"Orden inesperado: {hojas}"


def test_el_libro_explica_por_que_el_porcentaje_no_coincide_con_el_historico(libro):
    """
    El % se calcula contra el TOTAL declarado, no contra la suma de tipos.
    Quien compare con el libro viejo va a ver números distintos y merece saber
    por qué antes de pensar que el sistema calcula mal.
    """
    wb, _ = libro
    texto = "\n".join(str(c.value) for c in wb["Cómo se armó"]["A"] if c.value)
    assert "No es un error de cálculo" in texto
    assert "TOTAL que declara el papel" in texto
