"""
ALZE — exportación a Excel con el formato de los libros actuales.

El libro que usa la sección (SECCION 1.xlsx y sus hermanos) tiene una
estructura muy concreta y se respeta al pie de la letra, para que lo que
salga del sistema se pueda pegar en el libro de siempre sin recortar nada:

  fila 1  grupos combinados de 3 columnas: PRODUCCION, ROTO 1, ROTO 2,
          MANCHADO, FRAGIL 1, FRAGIL 2, YEMA, B1, EXTRA(n), y al final
          TOTAL y TOT. PZAS
  fila 2  FECHA, y luego C | R | % repetidos por cada grupo
  fila 3+ un renglón por día

Dos convenciones del libro original que hay que respetar aunque sorprendan:
  * Solo PRODUCCION y TOTAL llevan cajas. Los demás tipos se anotan en
    piezas sueltas, en la columna R, y la C se deja vacía.
  * TOTAL R es la SUMA de todas las erres, no un residuo; por eso puede
    pasar de 360. Las piezas totales salen de C x 360 + R.

Lo que este exportador agrega y el libro de Excel no puede tener: una hoja
que dice, día por día, de qué reporte salió cada renglón y si alguien lo
firmó. Un libro sin esa hoja no distingue un dato revisado de uno que
todavía nadie miró.
"""
import os
from datetime import date, timedelta

import psycopg
from psycopg.rows import dict_row

DSN = os.environ.get("AVICOLA_DB_DSN") or next(
    l.split("=", 1)[1].strip() for l in open("/opt/avicola/.env", encoding="utf-8")
    if l.startswith("AVICOLA_DB_DSN="))

# (etiqueta del libro, columna en fact_produccion, lleva cajas)
TIPOS = [
    ("PRODUCCION", "bueno_piezas", True),
    ("ROTO 1", "roto1_piezas", False),
    ("ROTO 2", "roto2_piezas", False),
    ("MANCHADO", "manchado_piezas", False),
    ("FRAGIL 1", "fragil1_piezas", False),
    ("FRAGIL 2", "fragil2_piezas", False),
    ("YEMA", "yema_piezas", False),
    ("B1", "b1_piezas", False),
    ("EXTRA", "extra_piezas", False),
]


def _cx():
    return psycopg.connect(DSN, row_factory=dict_row, autocommit=True)


def config(cx, clave, defecto=None):
    r = cx.execute("SELECT COALESCE(valor,valor_default) v FROM app.configuracion "
                   "WHERE clave=%s", (clave,)).fetchone()
    return r["v"] if r and r["v"] is not None else defecto


def _entero(v):
    return int(v) if v is not None else None


def datos(unidad_id, desde, hasta):
    """Un renglón por (parvada, día) con lo necesario para armar el libro."""
    with _cx() as cx:
        por_caja = int(config(cx, "huevo.piezas_por_caja", "360"))
        por_extra = int(config(cx, "huevo.piezas_por_caja_extra", "240"))
        filas = cx.execute("""
            SELECT p.etiqueta_reporte, f.fecha, f.parvada_id, f.reporte_id,
                   f.bueno_piezas, f.roto1_piezas, f.roto2_piezas, f.manchado_piezas,
                   f.fragil1_piezas, f.fragil2_piezas, f.yema_piezas, f.b1_piezas,
                   f.extra_piezas, f.piezas_total, f.estado,
                   r.estado estado_reporte, c.unidad_id
            FROM alze.fact_produccion f
            JOIN alze.parvada p    ON p.parvada_id = f.parvada_id
            JOIN alze.dim_caseta c ON c.caseta_id  = p.caseta_id
            JOIN alze.reporte r    ON r.reporte_id = f.reporte_id
            WHERE f.vigente AND c.unidad_id = %s AND f.fecha BETWEEN %s AND %s
            ORDER BY p.etiqueta_reporte, f.fecha""",
            (unidad_id, desde, hasta)).fetchall()
        unidad = cx.execute("SELECT * FROM alze.dim_unidad WHERE unidad_id=%s",
                            (unidad_id,)).fetchone()
    return filas, unidad, por_caja, por_extra


def construir(unidad_id, desde, hasta, destino=None):
    """
    Arma el libro. Devuelve (ruta_o_bytes, resumen). Si `destino` es None
    devuelve los bytes, que es lo que necesita la descarga por HTTP.
    """
    import io

    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    filas, unidad, por_caja, por_extra = datos(unidad_id, desde, hasta)
    wb = Workbook()
    wb.remove(wb.active)

    negrita = Font(bold=True, size=10)
    centro = Alignment(horizontal="center", vertical="center")
    gris = PatternFill("solid", fgColor="EDEDED")

    def encabezado(ws):
        ws["A2"] = "FECHA"
        ws["A2"].font = negrita
        ws.column_dimensions["A"].width = 12
        col = 2
        for etiqueta, _, _ in TIPOS:
            titulo = f"EXTRA({por_extra})" if etiqueta == "EXTRA" else etiqueta
            ws.cell(row=1, column=col, value=titulo).font = negrita
            ws.cell(row=1, column=col).alignment = centro
            ws.merge_cells(start_row=1, start_column=col, end_row=1, end_column=col + 2)
            for i, sub in enumerate(("C", "R", "%")):
                c = ws.cell(row=2, column=col + i, value=sub)
                c.font, c.alignment, c.fill = negrita, centro, gris
                ws.column_dimensions[get_column_letter(col + i)].width = 9 if sub == "%" else 7
            col += 3
        col += 1                                   # la columna en blanco del libro original
        ws.cell(row=1, column=col, value="TOTAL").font = negrita
        ws.cell(row=1, column=col).alignment = centro
        ws.merge_cells(start_row=1, start_column=col, end_row=1, end_column=col + 2)
        for i, sub in enumerate(("C", "R", "CAJAS")):
            c = ws.cell(row=2, column=col + i, value=sub)
            c.font, c.alignment, c.fill = negrita, centro, gris
            ws.column_dimensions[get_column_letter(col + i)].width = 9
        ws.cell(row=1, column=col + 3, value="TOT. PZAS").font = negrita
        ws.merge_cells(start_row=1, start_column=col + 3, end_row=2, end_column=col + 3)
        ws.column_dimensions[get_column_letter(col + 3)].width = 11
        ws.freeze_panes = "B3"
        return col

    # ---------------------------------------------------- una hoja por parvada
    por_parvada = {}
    for f in filas:
        por_parvada.setdefault(f["etiqueta_reporte"], []).append(f)

    def orden(etiqueta):
        """C 1, C 1.1, C 2, C 2.1… como en el libro original, no C 1, C 2, C 1.1."""
        try:
            return (0, [int(p) for p in str(etiqueta).split(".")])
        except ValueError:
            return (1, [0])

    for etiqueta in sorted(por_parvada, key=orden):
        # El libro nombra las hojas "C 1", "C 1.1"...
        ws = wb.create_sheet(f"C {etiqueta}"[:31])
        col_total = encabezado(ws)
        for i, f in enumerate(sorted(por_parvada[etiqueta], key=lambda x: x["fecha"])):
            fila = 3 + i
            ws.cell(row=fila, column=1, value=f["fecha"]).number_format = "yyyy-mm-dd"
            total = _entero(f["piezas_total"]) or 0
            suma_c = suma_r = 0
            col = 2
            for _, campo, lleva_cajas in TIPOS:
                piezas = _entero(f[campo])
                if piezas is None:
                    # Null es "no hay base para medir", no cero. Se deja vacio.
                    col += 3
                    continue
                if lleva_cajas:
                    cajas, restos = divmod(piezas, por_caja)
                    ws.cell(row=fila, column=col, value=cajas)
                    suma_c += cajas
                else:
                    cajas, restos = 0, piezas
                ws.cell(row=fila, column=col + 1, value=restos)
                suma_r += restos
                if total:
                    c = ws.cell(row=fila, column=col + 2, value=round(piezas / total, 12))
                    c.number_format = "0.00%"
                col += 3
            ws.cell(row=fila, column=col_total, value=suma_c)
            ws.cell(row=fila, column=col_total + 1, value=suma_r)
            pzas = suma_c * por_caja + suma_r
            ws.cell(row=fila, column=col_total + 2, value=round(pzas / por_caja, 2))
            ws.cell(row=fila, column=col_total + 3, value=pzas)

    # ------------------------------------------------------------- hoja TOT
    tot = wb.create_sheet("TOT")
    for i, t in enumerate(("FECHA", "TOT PZAS", "CAJAS", "PARVADAS",
                           "SIN DESGLOSAR", "FIRMADO")):
        c = tot.cell(row=1, column=i + 1, value=t)
        c.font, c.fill = negrita, gris
    tot.column_dimensions["A"].width = 12
    for i, letra in enumerate("BCDEF"):
        tot.column_dimensions[letra].width = 14

    por_dia = {}
    for f in filas:
        d = por_dia.setdefault(f["fecha"], {"pzas": 0, "desglose": 0, "n": 0, "firmados": 0})
        d["pzas"] += _entero(f["piezas_total"]) or 0
        d["desglose"] += sum(_entero(f[campo]) or 0 for _, campo, _ in TIPOS)
        d["n"] += 1
        d["firmados"] += 1 if f["estado"] == "validado" else 0
    for i, (dia, d) in enumerate(sorted(por_dia.items())):
        tot.cell(row=2 + i, column=1, value=dia).number_format = "yyyy-mm-dd"
        tot.cell(row=2 + i, column=2, value=d["pzas"])
        tot.cell(row=2 + i, column=3, value=round(d["pzas"] / por_caja, 2))
        tot.cell(row=2 + i, column=4, value=d["n"])
        tot.cell(row=2 + i, column=5, value=d["pzas"] - d["desglose"])
        tot.cell(row=2 + i, column=6,
                 value="sí" if d["firmados"] == d["n"] else f"{d['firmados']} de {d['n']}")

    # ------------------------------------------------- hoja de procedencia
    org = wb.create_sheet("Origen del dato")
    for i, t in enumerate(("FECHA", "PARVADA", "REPORTE", "ESTADO DEL DATO",
                           "ESTADO DEL REPORTE", "PIEZAS", "SIN DESGLOSAR")):
        c = org.cell(row=1, column=i + 1, value=t)
        c.font, c.fill = negrita, gris
    org.column_dimensions["A"].width = 12
    for letra in "BCDEFG":
        org.column_dimensions[letra].width = 20
    for i, f in enumerate(sorted(filas, key=lambda x: (x["fecha"], x["etiqueta_reporte"]))):
        total = _entero(f["piezas_total"]) or 0
        desglose = sum(_entero(f[campo]) or 0 for _, campo, _ in TIPOS)
        org.cell(row=2 + i, column=1, value=f["fecha"]).number_format = "yyyy-mm-dd"
        org.cell(row=2 + i, column=2, value=f["etiqueta_reporte"])
        org.cell(row=2 + i, column=3, value=f["reporte_id"])
        org.cell(row=2 + i, column=4,
                 value="firmado" if f["estado"] == "validado" else "PROVISIONAL")
        org.cell(row=2 + i, column=5, value=f["estado_reporte"])
        org.cell(row=2 + i, column=6, value=total)
        org.cell(row=2 + i, column=7, value=total - desglose)

    # --------------------------------------------------- hoja de contexto
    nota = wb.create_sheet("Cómo se armó")
    nota.column_dimensions["A"].width = 118
    sin_firmar = sum(1 for f in filas if f["estado"] != "validado")
    lineas = [
        ("Reporte de producción — " + (unidad["nombre"] if unidad else unidad_id), True),
        ("", False),
        (f"Unidad: {unidad_id}" + (f" · {unidad['nombre']}" if unidad else ""), False),
        (f"Periodo: {desde} a {hasta}", False),
        (f"Renglones: {len(filas)} · Parvadas: {len(por_parvada)} · Días: {len(por_dia)}", False),
        ("", False),
        ("Qué tan confiable es esto", True),
        (f"{sin_firmar} de {len(filas)} renglones NO están firmados por Control de Producción.",
         False),
        ("Un dato sin firmar sirve para darse una idea, no para tomar una decisión que cueste",
         False),
        ("dinero. La hoja «Origen del dato» dice, renglón por renglón, de qué reporte salió y si",
         False),
        ("alguien lo revisó.", False),
        ("", False),
        ("Convenciones del libro que se respetaron", True),
        ("· Solo PRODUCCION y TOTAL llevan cajas. Los demás tipos van en piezas sueltas, en la",
         False),
        ("  columna R, con la C vacía. Así viene en el libro original.", False),
        ("· TOTAL R es la SUMA de todas las erres, no un residuo: por eso puede pasar de 360.",
         False),
        (f"· Las piezas totales salen de C x {por_caja} + R.", False),
        ("· Una celda vacía significa que no hay base para medir, NO que valga cero.", False),
        ("· El % de cada tipo se calcula contra el TOTAL que declara el papel. Si el papel no", False),
        ("  desglosa todo, ese % sale más bajo que en el libro histórico, donde el total era la", False),
        ("  suma de los tipos. No es un error de cálculo: es que el papel declara más piezas de", False),
        ("  las que reparte, y la diferencia se ve en «SIN DESGLOSAR».", False),
        ("", False),
        ("Diferencias que conviene revisar con la sección", True),
        (f"· El sistema usa caja de EXTRA de {por_extra} piezas. El libro histórico rotula esa",
         False),
        ("  columna como EXTRA(200). Si el valor correcto es 200, se cambia en Configuración;",
         False),
        ("  el sistema no lo cambia solo porque un rótulo viejo diga otra cosa.", False),
        ("· «SIN DESGLOSAR» es la diferencia entre el TOTAL que declara el papel y la suma de",
         False),
        ("  sus tipos. Suele ser el bloque derecho de la hoja, que viene corrido o ilegible.",
         False),
        ("  No se reparte entre los tipos porque eso sería inventar.", False),
        ("", False),
        ("El libro histórico trae dos columnas más al final del bloque TOTAL cuyo significado", False),
        ("no está documentado. No se reproducen: copiar una columna sin saber qué mide es peor", False),
        ("que dejarla fuera.", False),
    ]
    for i, (texto, titulo) in enumerate(lineas):
        c = nota.cell(row=1 + i, column=1, value=texto)
        if titulo:
            c.font = Font(bold=True, size=12)

    resumen = {"renglones": len(filas), "parvadas": len(por_parvada), "dias": len(por_dia),
               "sin_firmar": sin_firmar, "unidad": unidad_id,
               "hojas": wb.sheetnames}
    if destino:
        wb.save(destino)
        return destino, resumen
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue(), resumen


if __name__ == "__main__":
    import sys
    unidad = sys.argv[1] if len(sys.argv) > 1 else "S03"
    hoy = date.today()
    ruta, res = construir(unidad, hoy - timedelta(days=365), hoy, f"/tmp/{unidad}.xlsx")
    print(ruta, res)


# ===================================================================== C5b
def libro_pivote(universo, pivote, dimensiones, medidas, fila, columna, medida,
                 desde, hasta, solo_firmados):
    """
    Dos hojas que se necesitan mutuamente: la tabla dinámica ya calculada y el
    universo plano del que salió. Sin el universo, quien reciba el archivo no
    puede rehacer el cálculo ni cambiar de pregunta; sin la dinámica, tiene que
    volver a armarla a mano.
    """
    import io

    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    encabezados, renglones, totales, gran = pivote
    negrita = Font(bold=True, size=10)
    gris = PatternFill("solid", fgColor="EDEDED")
    wb = Workbook()

    # ------------------------------------------------------- tabla dinámica
    ws = wb.active
    ws.title = "Tabla dinámica"
    etiqueta_medida = medidas[medida][0]
    ws["A1"] = etiqueta_medida
    ws["A1"].font = Font(bold=True, size=13)
    ws["A2"] = (f"Filas: {dimensiones[fila][0]}"
                + (f" · Columnas: {dimensiones[columna][0]}" if columna else "")
                + f" · Periodo: {desde} a {hasta}"
                + (" · solo datos firmados" if solo_firmados else " · incluye provisionales"))
    ws["A3"] = ("Los valores se " + ("promedian" if medidas[medida][1] == "promedio"
                                     else "suman") + ". Una celda vacía significa que no hubo "
                "dato, no que valga cero.")

    fila0 = 5
    c = ws.cell(row=fila0, column=1, value=dimensiones[fila][0])
    c.font, c.fill = negrita, gris
    for i, e in enumerate(encabezados):
        c = ws.cell(row=fila0, column=2 + i, value=e)
        c.font, c.fill, c.alignment = negrita, gris, Alignment(horizontal="center")
    c = ws.cell(row=fila0, column=2 + len(encabezados), value="TOTAL")
    c.font, c.fill = negrita, gris

    for r, ren in enumerate(renglones):
        ws.cell(row=fila0 + 1 + r, column=1, value=ren["clave"])
        for i, v in enumerate(ren["celdas"]):
            ws.cell(row=fila0 + 1 + r, column=2 + i, value=v)
        ws.cell(row=fila0 + 1 + r, column=2 + len(encabezados), value=ren["total"]).font = negrita
    ultima = fila0 + 1 + len(renglones)
    ws.cell(row=ultima, column=1, value="TOTAL").font = negrita
    for i, v in enumerate(totales):
        ws.cell(row=ultima, column=2 + i, value=v).font = negrita
    ws.cell(row=ultima, column=2 + len(encabezados), value=gran).font = negrita
    ws.column_dimensions["A"].width = 24
    for i in range(len(encabezados) + 1):
        ws.column_dimensions[get_column_letter(2 + i)].width = 15
    ws.freeze_panes = ws.cell(row=fila0 + 1, column=2)

    # ------------------------------------------------------------- universo
    datos = wb.create_sheet("Datos")
    if universo:
        cols = list(universo[0].keys())
        for i, k in enumerate(cols):
            c = datos.cell(row=1, column=i + 1, value=k)
            c.font, c.fill = negrita, gris
            datos.column_dimensions[get_column_letter(i + 1)].width = max(11, min(22, len(k) + 3))
        for r, f in enumerate(universo):
            for i, k in enumerate(cols):
                v = f[k]
                datos.cell(row=2 + r, column=i + 1,
                           value=float(v) if hasattr(v, "quantize") else v)
        datos.freeze_panes = "A2"
        datos.auto_filter.ref = (f"A1:{get_column_letter(len(cols))}"
                                 f"{len(universo) + 1}")

    # --------------------------------------------------------- explicación
    nota = wb.create_sheet("Cómo se armó")
    nota.column_dimensions["A"].width = 116
    sin_firmar = sum(1 for f in universo if not f["firmado"])
    lineas = [
        (f"Tabla dinámica — {etiqueta_medida}", True),
        ("", False),
        (f"Periodo: {desde} a {hasta} · Renglones del universo: {len(universo)}", False),
        (f"Filas: {dimensiones[fila][0]}"
         + (f" · Columnas: {dimensiones[columna][0]}" if columna else " · sin columnas"), False),
        ("", False),
        ("Las dos hojas se necesitan", True),
        ("«Tabla dinámica» trae el cálculo ya hecho. «Datos» trae el universo plano del que", False),
        ("salió: un renglón por parvada y día, con todas las dimensiones y medidas. Con esa", False),
        ("hoja puedes armar tus propias dinámicas en Excel sin volver a pedirle nada al", False),
        ("sistema, y puedes comprobar que el cálculo de arriba está bien.", False),
        ("", False),
        ("Qué tan confiable es", True),
        (f"{sin_firmar} de {len(universo)} renglones NO están firmados por Control de", False),
        ("Producción. La columna «firmado» de la hoja «Datos» los distingue uno por uno.", False),
        ("", False),
        ("Cómo leer las celdas vacías", True),
        ("Una celda vacía significa que no hubo dato, NO que valga cero: el cero se promedia",
         False),
        ("y el hueco no. Rellenarlas cambiaría los promedios de quien reciba el archivo.", False),
    ]
    for i, (texto, titulo) in enumerate(lineas):
        c = nota.cell(row=1 + i, column=1, value=texto)
        if titulo:
            c.font = Font(bold=True, size=12)

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# ===================================================================== F17
def libro_cierre(datos, rango):
    """
    El cierre de semana en seis hojas, con las mismas cifras de la pantalla /cierre: contra el
    estándar, producción por día, resumen por semana, mortalidad, existencia y las notas de qué
    entra y qué no (lo que la hoja diaria no captura no se inventa).
    """
    import io

    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill

    negrita = Font(bold=True, size=10)
    gris = PatternFill("solid", fgColor="EDEDED")
    dias = datos["dias"]
    etiqueta = lambda d: f"{d.day:02d}/{d.month:02d}"           # noqa: E731
    wb = Workbook()
    wb.remove(wb.active)

    def hoja(titulo, subtitulo, encabezados):
        ws = wb.create_sheet(titulo)
        ws["A1"] = titulo
        ws["A1"].font = Font(bold=True, size=13)
        ws["A2"] = subtitulo
        for i, e in enumerate(encabezados, start=1):
            c = ws.cell(row=4, column=i, value=e)
            c.font, c.fill, c.alignment = negrita, gris, Alignment(horizontal="center", wrap_text=True)
        ws.freeze_panes = "A5"
        return ws

    def renglon(ws, fila, valores, fuerte=False):
        for i, v in enumerate(valores, start=1):
            c = ws.cell(row=fila, column=i, value=v)
            if fuerte:
                c.font = negrita

    periodo = f"Semana del {rango['desde']} al {rango['hasta']}"
    estados = datos["estados"]
    razas = datos.get("razas") or {}
    fecha_txt = lambda d: d.strftime("%d/%m/%Y") if d else ""          # noqa: E731

    # ------------------------------------------------------- contra el estándar
    ws = hoja("Contra estándar",
              f"{periodo} · faltante = cajas que daría el estándar con las aves del día − cajas reales. "
              f"Banda «en línea»: {datos['parametros']['banda']:g} puntos (tablero.banda_amarilla_pct)",
              ["Sección", "Caseta", "Raza", "Edad (sem)", "STD % semana"]
              + [x for d in dias for x in (f"% {etiqueta(d)}", f"faltante {etiqueta(d)}")]
              + ["% semana", "Faltante cajas semana", "Estado"])
    fila = 5
    for s in datos["estandar"]:
        for c in s["casetas"]:
            valores = [s["nombre"], c["parvada"], razas.get(c["raza"], c["raza"]), c["edad"], c["std"]]
            for d in dias:
                x = c["dias"].get(d) or {}
                valores += [f"¿? {x.get('pct')}" if x.get("dudosa") else x.get("pct"), x.get("faltante")]
            valores += [c["pct"], c["faltante"], estados.get(c["estado"], c["estado"])
                        + (f" (sin {c['dudosas']} día(s) dudoso(s))" if c.get("dudosas") else "")]
            renglon(ws, fila, valores)
            fila += 1
        t = s["total"]
        valores = [s["nombre"], "TOTAL", "", "", t["std"]]
        for d in dias:
            x = t["dias"][d]
            valores += [x["pct"], x["faltante"]]
        valores += [t["pct"], t["faltante"], estados.get(t["estado"], t["estado"])]
        renglon(ws, fila, valores, fuerte=True)
        fila += 1
    t = datos["estandar_total"]
    renglon(ws, fila, ["TOTAL", "", "", "", t["std"]] + [None] * (2 * len(dias))
            + [t["pct"], t["faltante"], estados.get(t["estado"], t["estado"])], fuerte=True)

    # ------------------------------------------------------- producción por día
    tipos = datos["tipos"]
    ws = hoja("Producción por día",
              f"{periodo} · cajas = piezas ÷ {datos['parametros']['por_caja']} "
              f"(EXTRA ÷ {datos['parametros']['por_extra']}). % de línea = bueno + B1 + extra",
              ["Día", "Secciones con hoja", "Cajas", "Piezas", "Casetas con hoja", "Aves", "Casetas con aves",
               "% postura (sobre casetas con aves)"]
              + [x for _, n in tipos for x in (f"{n} cajas", f"{n} % (sobre lo desglosado)")]
              + ["Sin desglosar cajas", "% desglosado", "% línea (sobre lo desglosado)", "% segunda (sobre lo desglosado)"])
    fila = 5
    for p in datos["produccion"] + [datos["produccion_total"]]:
        valores = [etiqueta(p["fecha"]) if p["fecha"] else "TOTAL", p["con_hoja"], p["cajas"],
                   p["piezas"], p.get("casetas"), p["aves"], p.get("casetas_con_aves"), p["pct"]]
        for k, _ in tipos:
            valores += [p["tipos"].get(k), p["tipos_pct"].get(k)]
        valores += [p["sin_desglosar"], p["pct_desglosado"], p["pct_linea"], p["pct_segunda"]]
        renglon(ws, fila, valores, fuerte=p["fecha"] is None)
        fila += 1

    # ------------------------------------------------------- por semana
    ws = hoja("Por semana", f"Las últimas {len(datos['semanas'])} semanas, la consultada al final",
              ["Semana del", "al", "Días-sección con hoja", "Posibles", "Cajas", "Piezas",
               "Aves promedio", "Aves-día", "% postura", "% línea", "% segunda"])
    fila = 5
    for s in datos["semanas"]:
        renglon(ws, fila, [s["desde"], s["hasta"], s["dias_seccion"], s["posibles"], s["cajas"],
                           s["piezas"], s["aves_promedio"], s["aves"], s["pct"], s["pct_linea"],
                           s["pct_segunda"]], fuerte=s["es_la_consultada"])
        fila += 1

    # ------------------------------------------------------- mortalidad
    ws = hoja("Mortalidad", f"{periodo} · % = mortalidad de la semana ÷ aves al inicio de la semana. "
              f"Una celda marcada «alta» pasa de {datos['parametros']['mort_max']:g} % de las aves del día "
              f"(tablero.alerta_mortalidad_pct): puede ser una despoblación escrita como mortalidad; ver la hoja",
              ["Sección", "Caseta", "Aves al inicio"] + [etiqueta(d) for d in dias]
              + ["Total", "% (sobre casetas con aves)", "Celdas altas", "Total sin las altas", "% sin las altas",
                 "Casetas con aves / con hoja"])
    fila = 5

    def celda_m(c, d):
        x = c["dias"].get(d)
        if not x:
            return None
        return f"{x['n']} (alta)" if x["alta"] else x["n"]

    for s in datos["mortalidad"]:
        for c in s["casetas"]:
            renglon(ws, fila, [s["nombre"], c["parvada"], "aves ilegibles" if c.get("sin_aves") else c["aves_inicio"]]
                    + [celda_m(c, d) for d in dias]
                    + [c["total"], c["pct"], c["altas"], c["total_sin_altas"], c["pct_sin_altas"], ""])
            fila += 1
        t = s["total"]
        renglon(ws, fila, [s["nombre"], "TOTAL", t["aves_inicio"]] + [t["dias"][d] for d in dias]
                + [t["total"], t["pct"], t["altas"], t["total_sin_altas"], t["pct_sin_altas"],
                   f"{t['casetas_con_aves']} / {t['casetas']}"], fuerte=True)
        fila += 1
    t = datos["mortalidad_total"]
    renglon(ws, fila, ["TOTAL", "", t["aves_inicio"]] + [t["dias"][d] for d in dias]
            + [t["total"], t["pct"], t["altas"], t["total_sin_altas"], t["pct_sin_altas"],
               f"{t['casetas_con_aves']} / {t['casetas']}"], fuerte=True)

    # ------------------------------------------------------- existencia
    ws = hoja("Existencia", f"{periodo} · la existencia final del último día con dato de cada caseta; "
              "sin dato no es cero y no se suma",
              ["Sección", "Caseta", "Raza", "Edad (sem)", "Existencia", "Último día con dato", "Casetas sin dato"])
    fila = 5
    for s in datos["existencia"]:
        for c in s["casetas"]:
            renglon(ws, fila, [s["nombre"], c["parvada"], razas.get(c["raza"], c["raza"]), c["edad"], c["aves"],
                               fecha_txt(c["fecha"]) if c["aves"] is not None else "sin dato", ""])
            fila += 1
        renglon(ws, fila, [s["nombre"], "TOTAL", "", "", s["total"], "", s["sin_dato"]], fuerte=True)
        fila += 1
    renglon(ws, fila, ["TOTAL", "", "", "", datos["existencia_total"]["aves"], "",
                       datos["existencia_total"]["sin_dato"]], fuerte=True)

    # ------------------------------------------------------- notas
    ws = wb.create_sheet("Notas")
    lineas = [
        ("Cierre de semana · ALZE Avícola", True),
        (periodo, False),
        (f"Hay hoja de {datos['con_hoja']} de {datos['posibles']} días-sección posibles; "
         f"{datos['firmados']} de {datos['renglones']} renglones (parvada × día) están firmados.", False),
        ("Un día sin hoja no es un día sin producción: es una foto que no llegó o no se pudo leer.", False),
        ("Sin hoja: " + ("; ".join(f"{x['nombre']} ({'toda la semana' if x['toda'] else ', '.join(d.strftime('%d/%m') for d in x['dias'])})"
                                   for x in datos.get("faltan", [])) or "ninguna sección"), False),
        ("Casetas que no están en el censo (sus renglones no entran): "
         + ("; ".join(f"{x['unidad_id']} caseta {x['etiqueta']} ({x['hojas']} hojas)" for x in datos.get("sin_parvada_censo", [])) or "ninguna"), False),
        ("Renglones con la etiqueta de caseta ilegible (se corrigen en Dudas): "
         + ("; ".join(f"{x['unidad_id']}: {x['renglones']} renglones en {x['hojas']} hojas" for x in datos.get("sin_parvada_ilegible", [])) or "ninguno"), False),
        (f"Una celda ¿? en Contra estándar es un % de postura por encima de {datos['parametros'].get('postura_max', 0):g} % "
         "(cierre.postura_maxima_pct, PROPUESTO): no entra a la semana ni decide el estado.", False),
        ("", False),
        ("Lo que la hoja diaria NO captura y por eso no está aquí: kilos y peso promedio del huevo,", False),
        ("peso corporal del ave, peso del huevo por caseta, y todo lo de crianza (otro formato de hoja).", False),
        ("", False),
        ("Estándar de la raza: " + ("; ".join(datos.get("fuentes_estandar") or []) or "sin cargar"), False),
        ("Las curvas se editan o se reemplazan en Catálogos → Curvas de estándar (importar).", False),
    ]
    for i, (texto, titulo) in enumerate(lineas, start=1):
        c = ws.cell(row=i, column=1, value=texto)
        if titulo:
            c.font = Font(bold=True, size=12)

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
