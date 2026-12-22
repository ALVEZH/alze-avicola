"""
Patrones a revisar (plan de alertas, fase 4, 21-dic-2026).

Lo que cuadra pero se sale de lo normal, o se repite. Cada regla es una función PURA: recibe los datos ya leídos y
sus parámetros, y devuelve hallazgos. Así se prueba con series armadas, sin base (pruebas/test_patrones_reglas.py).

Lo que NO hace: acusar ni decidir. Las palabras son neutras («por debajo», «del mismo lado», «sin hoja») y cada
hallazgo dice contra qué se midió y cómo se confirma por un camino independiente antes de hablar con nadie (skill
control-interno-y-fraude-operativo, §5–§9). Benford NO se usa: los conteos de una caseta están acotados por su
capacidad y viven en un solo orden de magnitud; sólo daría falsos avisos.

Un hallazgo es un dict:
    codigo, unidad_id, clave (identifica la instancia: la misma racha medida otro día es la misma clave),
    desde, hasta, valor, referencia, magnitud, texto, serie [[fecha, valor, referencia], ...], hojas [reporte_id, ...]
"""
from collections import defaultdict
from datetime import date, timedelta
from statistics import median

# ------------------------------------------------------------------------------------------------ utilidades


def _num(x):
    """Texto o número a float; None si no es número (vacío, «?», raya)."""
    if x is None:
        return None
    try:
        return float(str(x).replace(",", "").strip())
    except ValueError:
        return None


def _fecha_txt(d):
    return d.isoformat() if isinstance(d, date) else str(d)


def _corta(d):
    meses = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]
    return f"{d.day}-{meses[d.month - 1]}"


def _mad(xs):
    """Desviación absoluta mediana, escalada para parecerse a la desviación estándar (×1.4826)."""
    m = median(xs)
    return median(abs(x - m) for x in xs) * 1.4826


def _por_caseta(filas, campo):
    """{(unidad, caseta): [fila ordenada por fecha con campo no vacío]}"""
    g = defaultdict(list)
    for f in filas:
        if f.get(campo) is not None:
            g[(f["unidad_id"], f["caseta"])].append(f)
    for v in g.values():
        v.sort(key=lambda f: f["fecha"])
    return g


def _hallazgo(codigo, unidad, clave, desde, hasta, valor, referencia, magnitud, texto, serie, hojas):
    return {"codigo": codigo, "unidad_id": unidad, "clave": clave, "desde": desde, "hasta": hasta,
            "valor": None if valor is None else round(float(valor), 2),
            "referencia": None if referencia is None else round(float(referencia), 2),
            "magnitud": None if magnitud is None else round(float(magnitud), 2),
            "texto": texto, "serie": [[_fecha_txt(a), b, c] for a, b, c in serie],
            "hojas": sorted({h for h in hojas if h})}


# ------------------------------------------------------------------------------------------------ las reglas


def p01_signo(diferencias, prm):
    """
    Diferencias siempre del mismo lado. diferencias: [{unidad_id, fecha, reporte_id, dif}], UNA por hoja, con dif = lo
    escrito en el TOTAL menos la suma de las casetas (V2 de producción, todas sus columnas juntas). «racha» hojas o más
    seguidas del mismo signo es un hallazgo: con errores simétricos e independientes, 8 seguidas del mismo lado pasa 1
    vez en 256 (Western Electric). Se cuenta por hoja y no por columna: una hoja con ocho columnas mal no es una racha.
    """
    racha_min = int(prm.get("racha", 8))
    out = []
    por_u = defaultdict(list)
    for d in diferencias:
        if d.get("dif"):
            por_u[d["unidad_id"]].append(d)
    for u, ds in por_u.items():
        ds.sort(key=lambda d: (d["fecha"], d["reporte_id"]))
        i = 0
        while i < len(ds):
            s = 1 if ds[i]["dif"] > 0 else -1
            j = i
            while j + 1 < len(ds) and (1 if ds[j + 1]["dif"] > 0 else -1) == s:
                j += 1
            n = j - i + 1
            if n >= racha_min:
                tramo = ds[i:j + 1]
                lado = "por arriba" if s > 0 else "por debajo"
                hojas = [d["reporte_id"] for d in tramo]
                texto = (f"{n} hojas seguidas con el TOTAL escrito {lado} de la suma de las casetas, del "
                         f"{_corta(tramo[0]['fecha'])} al {_corta(tramo[-1]['fecha'])}. Si fueran errores sueltos, "
                         f"caerían a los dos lados.")
                out.append(_hallazgo("P01", u, f"{'+' if s > 0 else '-'}|{_fecha_txt(tramo[0]['fecha'])}",
                                     tramo[0]["fecha"], tramo[-1]["fecha"], n, racha_min,
                                     sum(abs(d["dif"]) for d in tramo), texto,
                                     [(d["fecha"], d["dif"], 0) for d in tramo], hojas))
            i = j + 1
    return out


def p02_postura(filas, prm):
    """
    Postura por debajo de su propia historia. filas: [{unidad_id, caseta, fecha, reporte_id, piezas, aves, std_min}]
    (std_min = mínimo del estándar de la raza a esa edad, o None). Un día cuenta si su % queda «caida_puntos» o más
    debajo de la mediana de los «ventana» días anteriores de la misma caseta. «dias» seguidos así es un hallazgo; su
    tamaño, las piezas que faltan para llegar a la mediana. El estándar se dice como contexto, no como condición: la
    skill de control manda comparar contra la propia historia, y exigir además quedar bajo el estándar dejaba pasar a
    una caseta buena que pierde 5 puntos.
    """
    dias, caida, ventana = int(prm.get("dias", 5)), float(prm.get("caida_puntos", 3)), int(prm.get("ventana", 14))
    out = []
    for (u, cas), fs in _por_caseta([dict(f, pct=(100.0 * f["piezas"] / f["aves"]) if f.get("piezas") is not None
                                          and f.get("aves") else None) for f in filas], "pct").items():
        malos = []

        def cerrar():
            if len(malos) >= dias:
                pzs = sum((m["mediana"] - m["pct"]) / 100.0 * m["aves"] for m in malos)
                ult = malos[-1]
                std = (f" El mínimo del estándar de la raza a esa edad es {float(ult['std_min']):.1f} %."
                       if ult.get("std_min") else " No hay estándar para la raza: sólo contra su propia historia.")
                texto = (f"La postura de la caseta {cas} lleva {len(malos)} días seguidos por debajo de su propia mediana "
                         f"({ult['mediana']:.1f} %): {ult['pct']:.1f} % el {_corta(ult['fecha'])}. Llegar a su "
                         f"mediana serían ≈ {pzs:,.0f} piezas más en esos días.{std}")
                out.append(_hallazgo("P02", u, f"{cas}|{_fecha_txt(malos[0]['fecha'])}", malos[0]["fecha"],
                                     ult["fecha"], ult["pct"], ult["mediana"], pzs, texto,
                                     [(m["fecha"], round(m["pct"], 2), round(m["mediana"], 2)) for m in malos],
                                     [m["reporte_id"] for m in malos]))
            malos.clear()

        for i, f in enumerate(fs):
            previos = [g["pct"] for g in fs[max(0, i - ventana):i] if g["fecha"] < f["fecha"]]
            if len(previos) < max(5, ventana // 2):
                cerrar()
                continue
            med = median(previos[-ventana:])
            if f["pct"] <= med - caida:
                malos.append(dict(f, mediana=med))
            else:
                cerrar()
        cerrar()
    return out


def p03_mortalidad(filas, prm):
    """
    Mortalidad arriba de su banda. filas: [{unidad_id, caseta, fecha, reporte_id, mortalidad}]. Banda = mediana de
    los «ventana» días anteriores de la caseta + k × su variación (MAD), y nunca menos de mediana + «minimo» aves. Es
    hallazgo cuando hay «dias» o más días fuera de banda dentro de cualquier tramo de «de_ultimos» días.
    """
    ventana, k, minimo = int(prm.get("ventana", 28)), float(prm.get("k", 3)), float(prm.get("minimo", 3))
    dias, tramo = int(prm.get("dias", 3)), int(prm.get("de_ultimos", 7))
    out = []
    for (u, cas), fs in _por_caseta(filas, "mortalidad").items():
        fuera = []
        for i, f in enumerate(fs):
            previos = [g["mortalidad"] for g in fs[max(0, i - ventana):i]]
            if len(previos) < 7:
                continue
            med = median(previos)
            banda = med + max(k * _mad(previos), minimo)
            if f["mortalidad"] > banda:
                fuera.append(dict(f, banda=banda))
        # agrupar los días fuera de banda en tramos de «de_ultimos» días
        grupo = []
        for f in fuera + [None]:
            if f is not None and (not grupo or (f["fecha"] - grupo[0]["fecha"]).days < tramo):
                grupo.append(f)
                continue
            if len(grupo) >= dias:
                exceso = sum(g["mortalidad"] - g["banda"] for g in grupo)
                ult = grupo[-1]
                texto = (f"La caseta {cas} tuvo {len(grupo)} días con mortalidad por encima de su banda normal entre el "
                         f"{_corta(grupo[0]['fecha'])} y el {_corta(ult['fecha'])}: {ult['mortalidad']:.0f} aves el "
                         f"{_corta(ult['fecha'])} contra una banda de {ult['banda']:.0f}. Son ≈ {exceso:,.0f} aves "
                         f"por encima de lo normal en esa caseta.")
                out.append(_hallazgo("P03", u, f"{cas}|{_fecha_txt(grupo[0]['fecha'])}", grupo[0]["fecha"],
                                     ult["fecha"], ult["mortalidad"], ult["banda"], exceso, texto,
                                     [(g["fecha"], g["mortalidad"], round(g["banda"], 1)) for g in grupo],
                                     [g["reporte_id"] for g in grupo]))
            grupo = [f] if f is not None else []
    return out


def p04_alimento(filas, prm):
    """
    Alimento por ave fuera de su banda. filas: [{unidad_id, caseta, fecha, reporte_id, consumo_kg, aves}]. g/ave/día
    contra la mediana de los «ventana» días anteriores de la misma caseta: «dias» seguidos «pct» % o más arriba es un
    hallazgo; su tamaño, los kg por encima de la mediana.
    """
    ventana, pct, dias = int(prm.get("ventana", 14)), float(prm.get("pct", 15)), int(prm.get("dias", 3))
    out = []
    datos = [dict(f, g=(1000.0 * float(f["consumo_kg"]) / f["aves"])) for f in filas
             if f.get("consumo_kg") is not None and f.get("aves")]
    for (u, cas), fs in _por_caseta(datos, "g").items():
        altos = []

        def cerrar():
            if len(altos) >= dias:
                kg = sum((a["g"] - a["mediana"]) * a["aves"] / 1000.0 for a in altos)
                ult = altos[-1]
                texto = (f"El alimento de la caseta {cas} lleva {len(altos)} días seguidos {pct:.0f} % o más arriba de "
                         f"lo que esa caseta consume normalmente: {ult['g']:.0f} g por ave el {_corta(ult['fecha'])} "
                         f"contra {ult['mediana']:.0f} g. Son ≈ {kg:,.0f} kg por encima en esos días.")
                out.append(_hallazgo("P04", u, f"{cas}|{_fecha_txt(altos[0]['fecha'])}", altos[0]["fecha"],
                                     ult["fecha"], ult["g"], ult["mediana"], kg, texto,
                                     [(a["fecha"], round(a["g"], 1), round(a["mediana"], 1)) for a in altos],
                                     [a["reporte_id"] for a in altos]))
            altos.clear()

        for i, f in enumerate(fs):
            previos = [g["g"] for g in fs[max(0, i - ventana):i]]
            if len(previos) < max(5, ventana // 2):
                cerrar()
                continue
            med = median(previos)
            if f["g"] >= med * (1 + pct / 100.0):
                altos.append(dict(f, mediana=med))
            else:
                cerrar()
        cerrar()
    return out


def p05_correcciones(correcciones, prm):
    """
    Correcciones siempre hacia el mismo lado. correcciones: [{unidad_id, por, fecha, reporte_id, lado}] con lado = +1
    si la corrección deja menos huevo o más mortalidad, -1 si al revés (0 o None no cuenta). Por sección y cuenta:
    «minimo» o más correcciones con «pct» % o más del mismo lado es un hallazgo.
    """
    minimo, pct = int(prm.get("minimo", 10)), float(prm.get("pct", 90))
    g = defaultdict(list)
    for c in correcciones:
        if c.get("lado") in (1, -1):
            g[(c["unidad_id"], c["por"])].append(c)
    out = []
    for (u, por), cs in g.items():
        n = len(cs)
        menos = sum(1 for c in cs if c["lado"] == 1)
        lado = max(menos, n - menos)
        if n >= minimo and 100.0 * lado / n >= pct:
            hacia = "menos huevo o más mortalidad" if menos >= n - menos else "más huevo o menos mortalidad"
            cs.sort(key=lambda c: c["fecha"])
            texto = (f"De {n} correcciones a mano hechas desde una misma cuenta en esta sección, {lado} "
                     f"({100.0 * lado / n:.0f} %) van hacia {hacia}. Los errores de lectura se corrigen hacia los dos "
                     f"lados.")
            out.append(_hallazgo("P05", u, f"{por}", cs[0]["fecha"], cs[-1]["fecha"], 100.0 * lado / n, pct, n, texto,
                                 [(c["fecha"], c["lado"], 0) for c in cs], [c["reporte_id"] for c in cs]))
    return out


def p06_reaperturas(reaperturas, prm, hasta):
    """reaperturas: [{unidad_id, fecha, reporte_id}]. «minimo» o más en los últimos «dias» días es un hallazgo."""
    minimo, dias = int(prm.get("minimo", 2)), int(prm.get("dias", 30))
    g = defaultdict(list)
    for r in reaperturas:
        if (hasta - r["fecha"]).days < dias:
            g[r["unidad_id"]].append(r)
    out = []
    for u, rs in g.items():
        if len(rs) >= minimo:
            rs.sort(key=lambda r: r["fecha"])
            texto = (f"En los últimos {dias} días se reabrieron {len(rs)} hoja(s) firmada(s) de esta sección. Una hoja "
                     f"firmada se reabre por excepción.")
            out.append(_hallazgo("P06", u, _fecha_txt(rs[0]["fecha"]), rs[0]["fecha"], rs[-1]["fecha"], len(rs),
                                 minimo, len(rs), texto, [(r["fecha"], 1, 0) for r in rs],
                                 [r["reporte_id"] for r in rs]))
    return out


def p07_faltantes(hojas_por_unidad, prm, desde, hasta):
    """
    Días sin hoja. hojas_por_unidad: {unidad_id: set(fechas con hoja)}. Sólo cuentan secciones que mandaron alguna
    hoja en el periodo. «dias_seguidos» o más días seguidos sin hoja es un hallazgo. Un día en que faltó la hoja de
    más del «caida_general_pct» % de las secciones no cuenta para nadie: eso fue del sistema (el bot caído del 18 al
    20 de diciembre), no de la sección; corta la racha.
    """
    seguidos = int(prm.get("dias_seguidos", 3))
    general = float(prm.get("caida_general_pct", 50))
    activas = [u for u, f in hojas_por_unidad.items() if f]
    caidos = set()
    if activas:
        d = desde
        while d <= hasta:
            faltan = sum(1 for u in activas if d not in hojas_por_unidad[u])
            if 100.0 * faltan / len(activas) > general:
                caidos.add(d)
            d += timedelta(days=1)
    out = []
    for u, fechas in hojas_por_unidad.items():
        if not fechas:
            continue
        hueco, d = [], max(desde, min(fechas))
        while d <= hasta + timedelta(days=1):
            if d <= hasta and d not in fechas and d not in caidos:
                hueco.append(d)
            else:
                if len(hueco) >= seguidos:
                    texto = (f"La sección no mandó hoja {len(hueco)} días seguidos: del {_corta(hueco[0])} al "
                             f"{_corta(hueco[-1])}.")
                    out.append(_hallazgo("P07", u, _fecha_txt(hueco[0]), hueco[0], hueco[-1], len(hueco), seguidos,
                                         len(hueco), texto, [(x, 0, 1) for x in hueco], []))
                hueco = []
            d += timedelta(days=1)
    return out


def p08_redondeo(restos, prm):
    """
    Cifras redondas de más. restos: [{unidad_id, fecha, reporte_id, valor}] (piezas sueltas, enteros > 0). Contando
    de verdad, 2 de cada 10 terminan en 0 o en 5. Con «minimo» o más cifras y «pct» % o más redondas, es hallazgo.
    Dice que no se contó, no que se robó.
    """
    minimo, pct = int(prm.get("minimo", 30)), float(prm.get("pct", 40))
    g = defaultdict(list)
    for r in restos:
        v = _num(r.get("valor"))
        if v is not None and v > 0 and v == int(v):
            g[r["unidad_id"]].append(dict(r, v=int(v)))
    out = []
    for u, rs in g.items():
        n = len(rs)
        redondas = [r for r in rs if r["v"] % 5 == 0]
        p = 100.0 * len(redondas) / n if n else 0
        if n >= minimo and p >= pct:
            rs.sort(key=lambda r: r["fecha"])
            texto = (f"De {n} piezas sueltas anotadas en esta sección, {len(redondas)} ({p:.0f} %) terminan en 0 o en "
                     f"5; contando una por una serían cerca del 20 %. Dice que esas cifras no se contaron, no que falte "
                     f"producto.")
            out.append(_hallazgo("P08", u, f"{_fecha_txt(rs[0]['fecha'])}", rs[0]["fecha"], rs[-1]["fecha"], p, 20.0,
                                 p - 20.0, texto, [], [r["reporte_id"] for r in redondas][:40]))
    return out


def p09_repeticion(filas, prm):
    """
    La misma cifra repetida. filas: [{unidad_id, caseta, fecha, reporte_id, piezas, mortalidad}]. La misma producción
    (o la misma mortalidad de «minimo_mortalidad» aves o más) en una caseta «dias» o más hojas seguidas, sin más de un
    día de hueco entre una y otra; o la misma producción en dos casetas de la misma sección el mismo día. La mortalidad
    chica se repite sola (2, 2, 2 aves es normal): medido el 21-dic, sin el mínimo daba 65 avisos en 8 semanas.
    """
    dias = int(prm.get("dias", 3))
    minimo_m = float(prm.get("minimo_mortalidad", 5))
    out = []
    for campo, nombre in (("piezas", "producción"), ("mortalidad", "mortalidad")):
        for (u, cas), fs in _por_caseta(filas, campo).items():
            i = 0
            while i < len(fs):
                j = i
                while (j + 1 < len(fs) and fs[j + 1][campo] == fs[i][campo]
                       and (fs[j + 1]["fecha"] - fs[j]["fecha"]).days <= 2):
                    j += 1
                n = j - i + 1
                if n >= dias and (campo == "piezas" or fs[i][campo] >= minimo_m):
                    tramo = fs[i:j + 1]
                    texto = (f"La caseta {cas} anotó la misma {nombre} ({fs[i][campo]:,}) {n} hojas seguidas, del "
                             f"{_corta(tramo[0]['fecha'])} al {_corta(tramo[-1]['fecha'])}.")
                    out.append(_hallazgo("P09", u, f"{campo}|{cas}|{_fecha_txt(tramo[0]['fecha'])}", tramo[0]["fecha"],
                                         tramo[-1]["fecha"], fs[i][campo], None, n, texto,
                                         [(t["fecha"], t[campo], 0) for t in tramo], [t["reporte_id"] for t in tramo]))
                i = j + 1
    mismo_dia = defaultdict(list)
    for f in filas:
        if f.get("piezas"):
            mismo_dia[(f["unidad_id"], f["fecha"], f["piezas"])].append(f)
    for (u, d, pz), fs in mismo_dia.items():
        cas = sorted({f["caseta"] for f in fs})
        if len(cas) >= 2:
            texto = (f"Las casetas {' y '.join(cas)} anotaron la misma producción ({pz:,} piezas) el {_corta(d)}.")
            out.append(_hallazgo("P09", u, f"copia|{_fecha_txt(d)}|{pz}", d, d, pz, None, len(cas), texto,
                                 [(d, pz, 0)], [f["reporte_id"] for f in fs]))
    return out


def p10_concentracion(marcas, prm):
    """
    Hojas que no cuadran, concentradas. marcas: {unidad_id: (marcas «no cuadra», hojas)}. Con «minimo_hojas» o más,
    «veces» o más la mediana de marcas por hoja de las secciones es un hallazgo.
    """
    veces, minimo = float(prm.get("veces", 2)), int(prm.get("minimo_hojas", 10))
    tasas = {u: m / h for u, (m, h) in marcas.items() if h >= minimo}
    if len(tasas) < 3:
        return []
    med = median(tasas.values())
    out = []
    for u, t in tasas.items():
        if med > 0 and t >= veces * med:
            m, h = marcas[u]
            texto = (f"Esta sección tiene {t:.1f} marcas de «no cuadra» por hoja ({m} en {h} hojas); la mediana de las "
                     f"secciones es {med:.1f}.")
            out.append(_hallazgo("P10", u, "periodo", None, None, t, med, m, texto, [], []))
    return out


# ------------------------------------------------------------------------------------------------ lectura de la base

LADO_CORRECCION = {
    # menos huevo = la corrección bajó un número de producción; más mortalidad = subió la mortalidad
    "alze.raw_produccion": -1,
    ("alze.raw_existencia", "mortalidad"): 1,
}


def cargar(cx, desde, hasta, zona="America/Mexico_City"):
    """Lee de la base todo lo que usan las reglas, para el periodo. cx: conexión psycopg con dict_row. zona: la del
    negocio (sistema.zona_horaria), para saber en qué día cayó una reapertura."""
    estandar = {(r["raza"], r["semana"]): r for r in cx.execute(
        "SELECT raza, semana, pct_postura, pct_postura_min, consumo_g_ave_dia FROM alze.estandar").fetchall()}

    def edad(f):
        if f.get("edad_semanas") is not None:
            return f["edad_semanas"]
        if f.get("fecha_nacimiento"):
            return (f["fecha"] - f["fecha_nacimiento"]).days // 7
        return None

    # La unidad de análisis es la PARVADA, no la caseta: en S03 las casetas 1 y 2 alojan dos parvadas cada una (1 y
    # 1.1, 2 y 2.1) el mismo día. Agrupar por caseta mezclaba dos series y daba falsos avisos. Por eso «caseta» aquí es
    # la etiqueta de la parvada en la hoja (medido el 21-dic: 51 parvadas, todas con etiqueta = caseta o caseta.n).
    filas = cx.execute("""
        SELECT p.fecha, c.unidad_id, coalesce(nullif(pa.etiqueta_reporte, ''), c.caseta) caseta, p.reporte_id,
               p.piezas_total piezas, e.ex_inicial aves, e.mortalidad, e.edad_semanas, pa.raza, pa.fecha_nacimiento
          FROM alze.fact_produccion p
          JOIN alze.parvada pa ON pa.parvada_id = p.parvada_id
          JOIN alze.dim_caseta c ON c.caseta_id = pa.caseta_id
          LEFT JOIN alze.fact_existencia e ON e.parvada_id = p.parvada_id AND e.fecha = p.fecha AND e.vigente
         WHERE p.vigente AND p.fecha BETWEEN %s AND %s""", (desde, hasta)).fetchall()
    # El alimento sí se anota por caseta física: se divide entre las aves de TODAS sus parvadas ese día.
    alimento = cx.execute("""
        SELECT a.fecha, c.unidad_id, c.caseta, min(a.reporte_id) reporte_id, sum(a.consumo_kg) consumo_kg,
               (SELECT sum(e.ex_inicial) FROM alze.fact_existencia e JOIN alze.parvada pa ON pa.parvada_id = e.parvada_id
                 WHERE pa.caseta_id = a.caseta_id AND e.fecha = a.fecha AND e.vigente) aves
          FROM alze.fact_alimento_caseta a JOIN alze.dim_caseta c ON c.caseta_id = a.caseta_id
         WHERE a.vigente AND a.fecha BETWEEN %s AND %s
         GROUP BY a.fecha, c.unidad_id, c.caseta, a.caseta_id""", (desde, hasta)).fetchall()
    for f in filas:
        s = estandar.get((f["raza"], edad(f)))
        f["std_min"] = (s.get("pct_postura_min") or s.get("pct_postura")) if s else None
    mortalidad = cx.execute("""
        SELECT e.fecha, c.unidad_id, coalesce(nullif(pa.etiqueta_reporte, ''), c.caseta) caseta, e.reporte_id,
               e.mortalidad
          FROM alze.fact_existencia e JOIN alze.parvada pa ON pa.parvada_id = e.parvada_id
          JOIN alze.dim_caseta c ON c.caseta_id = pa.caseta_id
         WHERE e.vigente AND e.fecha BETWEEN %s AND %s AND e.mortalidad IS NOT NULL""", (desde, hasta)).fetchall()
    # Una diferencia por hoja: la suma de lo que difiere cada columna (en piezas). La columna «total» no entra: ya es la
    # suma de las otras y la contaría dos veces.
    por_hoja = {}
    for v in cx.execute("""
        SELECT r.fecha, r.unidad_id, v.reporte_id, v.valor_esperado, v.valor_hallado
          FROM alze.validacion v JOIN alze.reporte r ON r.reporte_id = v.reporte_id
         WHERE v.regla = 'V2' AND v.bloque = 'produccion' AND v.nivel <> 'ok'
           AND coalesce(v.campo, '') NOT LIKE 'total%%' AND r.fecha BETWEEN %s AND %s""", (desde, hasta)).fetchall():
        e, h = _num(v["valor_esperado"]), _num(v["valor_hallado"])
        if e is not None and h is not None:
            x = por_hoja.setdefault(v["reporte_id"], {"unidad_id": v["unidad_id"], "fecha": v["fecha"],
                                                      "reporte_id": v["reporte_id"], "dif": 0})
            x["dif"] += h - e
    diferencias = list(por_hoja.values())
    correcciones = []
    for c in cx.execute("""
        SELECT r.unidad_id, c.corregido_por por, r.fecha, r.reporte_id, c.tabla, c.campo, c.valor_anterior,
               c.valor_nuevo
          FROM alze.correccion c JOIN alze.reporte r ON r.reporte_id = split_part(c.llave, '|', 1)
         WHERE c.origen = 'control_produccion' AND r.fecha BETWEEN %s AND %s""", (desde, hasta)).fetchall():
        a, n = _num(c["valor_anterior"]), _num(c["valor_nuevo"])
        sentido = LADO_CORRECCION.get(c["tabla"]) or LADO_CORRECCION.get((c["tabla"], c["campo"]))
        lado = None
        if sentido and a is not None and n is not None and n != a:
            lado = 1 if (n - a) * sentido > 0 else -1
        correcciones.append({"unidad_id": c["unidad_id"], "por": c["por"], "fecha": c["fecha"],
                             "reporte_id": c["reporte_id"], "lado": lado})
    reaperturas = cx.execute("""
        SELECT r.unidad_id, (a.momento AT TIME ZONE %s)::date fecha, a.llave reporte_id
          FROM app.auditoria a JOIN alze.reporte r ON r.reporte_id = a.llave
         WHERE a.accion = 'reporte_reabrir' AND a.momento >= %s""", (zona, desde)).fetchall()
    hojas = defaultdict(set)
    for r in cx.execute("SELECT unidad_id, fecha FROM alze.reporte WHERE fecha BETWEEN %s AND %s",
                        (desde, hasta)).fetchall():
        hojas[r["unidad_id"]].add(r["fecha"])
    cols = [r["column_name"] for r in cx.execute(
        """SELECT column_name FROM information_schema.columns WHERE table_schema='alze' AND table_name='raw_produccion'
           AND column_name LIKE '%%\\_restos' AND column_name <> 'total_restos'""").fetchall()]
    restos = []
    if cols:
        for r in cx.execute(f"""
            SELECT r.unidad_id, r.fecha, r.reporte_id, x.v valor
              FROM alze.raw_produccion rp JOIN alze.reporte r ON r.reporte_id = rp.reporte_id
              CROSS JOIN LATERAL (VALUES {','.join(f'(rp.{c})' for c in cols)}) x(v)
             WHERE r.fecha BETWEEN %s AND %s AND upper(coalesce(rp.etiqueta_caseta,'')) <> 'TOTAL'
               AND x.v ~ '^[0-9]+$'""", (desde, hasta)).fetchall():
            restos.append(r)
    marcas = {r["unidad_id"]: (r["m"], r["h"]) for r in cx.execute("""
        SELECT r.unidad_id, count(v.validacion_id) m, count(DISTINCT r.reporte_id) h
          FROM alze.reporte r
          LEFT JOIN alze.validacion v ON v.reporte_id = r.reporte_id AND v.nivel <> 'ok'
               AND v.regla IN (SELECT codigo FROM app.regla_validacion WHERE origen = 'papel')
         WHERE r.fecha BETWEEN %s AND %s GROUP BY 1""", (desde, hasta)).fetchall()}
    revisores = {r["reporte_id"]: r["quien"] for r in cx.execute("""
        SELECT r.reporte_id, coalesce((SELECT validado_por FROM alze.validacion_control vc
                                        WHERE vc.reporte_id = r.reporte_id ORDER BY validado_en DESC LIMIT 1),
                                       r.cotejado_por) quien
          FROM alze.reporte r WHERE r.fecha BETWEEN %s AND %s""", (desde, hasta)).fetchall()}
    return {"filas": filas, "alimento": alimento, "mortalidad": mortalidad, "diferencias": diferencias,
            "correcciones": correcciones, "reaperturas": reaperturas, "hojas": hojas, "restos": restos,
            "marcas": marcas, "revisores": revisores}


def evaluar(datos, reglas, desde, hasta):
    """Corre las reglas activas sobre los datos. reglas: {codigo: {parametros, activa}}. Devuelve los hallazgos."""
    hechos = []
    llamar = {
        "P01": lambda p: p01_signo(datos["diferencias"], p),
        "P02": lambda p: p02_postura(datos["filas"], p),
        "P03": lambda p: p03_mortalidad(datos["mortalidad"], p),
        "P04": lambda p: p04_alimento(datos.get("alimento", []), p),
        "P05": lambda p: p05_correcciones(datos["correcciones"], p),
        "P06": lambda p: p06_reaperturas(datos["reaperturas"], p, hasta),
        "P07": lambda p: p07_faltantes(datos["hojas"], p, desde, hasta),
        "P08": lambda p: p08_redondeo(datos["restos"], p),
        "P09": lambda p: p09_repeticion(datos["filas"], p),
        "P10": lambda p: p10_concentracion(datos["marcas"], p),
    }
    for codigo, regla in reglas.items():
        if regla.get("activa", True) and codigo in llamar:
            hechos.extend(llamar[codigo](regla.get("parametros") or {}))
    for h in hechos:
        h["revisores"] = sorted({datos["revisores"].get(x) for x in h["hojas"] if datos["revisores"].get(x)})
    return hechos


def resumen_sombra(hechos, unidades, reglas, desde, hasta):
    """Cuántos avisos daría cada regla por sección, por día medido y por quien cotejó: lo que se calibra antes de encender."""
    dias = (hasta - desde).days + 1
    tabla, por_revisor = {}, defaultdict(int)
    for u in unidades:
        for c in reglas:
            n = sum(1 for h in hechos if h["unidad_id"] == u and h["codigo"] == c)
            tabla[f"{u}|{c}"] = {"avisos": n, "por_dia": round(n / dias, 3)}
    for h in hechos:
        for r in h.get("revisores") or ["(sin cotejar)"]:
            por_revisor[f"{h['codigo']}|{r}"] += 1
    return {"dias": dias, "total": len(hechos), "por_seccion": tabla, "por_revisor": dict(por_revisor)}


def medir(cx, por="sistema", desde=None, hasta=None):
    """
    Mide en sombra: corre todas las reglas activas, guarda cada hallazgo (la misma clave se actualiza, no se duplica;
    si un hallazgo revisado sigue creciendo, se reabre) y deja el resumen en app.patron_medicion. Devuelve el resumen.
    """
    import json
    from datetime import datetime
    from zoneinfo import ZoneInfo
    z = cx.execute("SELECT coalesce(valor, valor_default) v FROM app.configuracion "
                   "WHERE clave='sistema.zona_horaria'").fetchone()
    nombre_zona = (z or {}).get("v") or "America/Mexico_City"
    try:
        zona = ZoneInfo(nombre_zona)
    except Exception:
        nombre_zona, zona = "America/Mexico_City", ZoneInfo("America/Mexico_City")
    if hasta is None:
        # hasta ayer en la hora del negocio (el servidor está en UTC): el día de hoy todavía no termina
        hasta = datetime.now(zona).date() - timedelta(days=1)
    if desde is None:
        r = cx.execute("SELECT coalesce(valor, valor_default) v FROM app.configuracion "
                       "WHERE clave='patrones.ventana_dias'").fetchone()
        try:
            n = max(7, min(400, int(r["v"]))) if r else 56
        except (TypeError, ValueError):
            n = 56
        desde = hasta - timedelta(days=n - 1)
    reglas = {r["codigo"]: r for r in cx.execute("SELECT * FROM app.patron_regla").fetchall()}
    hechos = evaluar(cargar(cx, desde, hasta, nombre_zona), reglas, desde, hasta)
    vistos = set()
    for h in hechos:
        vistos.add((h["codigo"], h["unidad_id"], h["clave"]))
        cx.execute("""
            INSERT INTO app.patron_hallazgo (codigo, unidad_id, clave, desde, hasta, valor, referencia, magnitud, texto,
                                             serie, hojas, revisores, medido_en, vigente)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s::jsonb,%s::jsonb,now(),true)
            ON CONFLICT (codigo, unidad_id, clave) DO UPDATE SET
                desde=EXCLUDED.desde, hasta=EXCLUDED.hasta, valor=EXCLUDED.valor, referencia=EXCLUDED.referencia,
                magnitud=EXCLUDED.magnitud, texto=EXCLUDED.texto, serie=EXCLUDED.serie, hojas=EXCLUDED.hojas,
                revisores=EXCLUDED.revisores, medido_en=now(), vigente=true,
                revisado_en = CASE WHEN app.patron_hallazgo.hasta_revisado IS NOT NULL
                                    AND EXCLUDED.hasta > app.patron_hallazgo.hasta_revisado
                                   THEN NULL ELSE app.patron_hallazgo.revisado_en END""",
                   (h["codigo"], h["unidad_id"], h["clave"], h["desde"], h["hasta"], h["valor"], h["referencia"],
                    h["magnitud"], h["texto"], json.dumps(h["serie"]), json.dumps(h["hojas"]),
                    json.dumps(h["revisores"])))
    for r in cx.execute("SELECT codigo, unidad_id, clave FROM app.patron_hallazgo WHERE vigente").fetchall():
        if (r["codigo"], r["unidad_id"], r["clave"]) not in vistos:
            cx.execute("UPDATE app.patron_hallazgo SET vigente=false WHERE codigo=%s AND unidad_id=%s AND clave=%s",
                       (r["codigo"], r["unidad_id"], r["clave"]))
    unidades = sorted({h["unidad_id"] for h in hechos} | set(cargar_unidades(cx)))
    res = resumen_sombra(hechos, unidades, sorted(reglas), desde, hasta)
    cx.execute("INSERT INTO app.patron_medicion (desde, hasta, por, resumen) VALUES (%s,%s,%s,%s::jsonb)",
               (desde, hasta, por, json.dumps(res)))
    res.update(desde=desde.isoformat(), hasta=hasta.isoformat())
    return res


def cargar_unidades(cx):
    return [r["unidad_id"] for r in cx.execute(
        "SELECT unidad_id FROM alze.dim_unidad WHERE activa AND tipo = 'produccion' ORDER BY unidad_id").fetchall()]
