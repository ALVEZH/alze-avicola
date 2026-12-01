# -*- coding: utf-8 -*-
"""
Cierre de semana contra el estándar de la raza (F17, 30-nov-2026).

Lo que Control de Producción arma hoy a mano en el Excel del cierre («CIERRE SEMANA DEL 16 AL 22
NOVIEMBRE 2026.pdf»), calculado desde `alze.v_universo` —un renglón por parvada y día— y con la
curva de `alze.estandar` que ya viene unida en `estandar_pct_postura`. Aquí no hay base de datos:
recibe renglones y parámetros y devuelve diccionarios, para que se pruebe con cifras conocidas.

Lo que el PDF trae y aquí NO está, porque la hoja diaria no lo captura: kilos y peso promedio del
huevo, peso corporal del ave, peso del huevo por caseta, y todo lo de crianza (otro formato, H66).
La pantalla lo dice; no se inventa.

Convención del estándar (una sola, la del parámetro tablero.banda_amarilla_pct):
  por encima  = el % de postura es igual o mayor que el estándar de la raza a esa edad
  en línea    = está por debajo, pero dentro de la banda de puntos que ALZE fijó
  por debajo  = está más abajo que la banda

Lo que pidieron las dos vueltas de la crítica de tres sombreros (1-dic-2026, sombreros-1 y -2) y
aquí vive, siempre con el mismo patrón —se marca, no se descarta, y el total se da sobre el mismo
conjunto que su denominador—:
  · lo que falta se nombra: secciones y días sin hoja;
  · % por tipo, % de línea y % de segunda se calculan sobre las cajas DESGLOSADAS y dicen sobre qué
    parte; si lo desglosado baja de cierre.desglose_minimo_pct, línea y segunda no se imprimen;
  · piezas y aves de un día se dicen con cuántas casetas traen cada cifra, y el % de postura va
    sobre las casetas que traen las dos;
  · un % de postura por encima de cierre.postura_maxima_pct es una celda dudosa (viene de una hoja
    mal leída): no entra a la semana ni decide el estado;
  · una mortalidad diaria por encima de cierre.mortalidad_maxima_pct se marca alta (puede ser una
    despoblación escrita como mortalidad) y el total se da con y sin esas celdas; una caseta sin
    aves al inicio no entra al % de su sección.
"""
from datetime import timedelta

TIPOS = [("bueno_piezas", "Bueno"), ("b1_piezas", "B1"), ("extra_piezas", "Extra"),
         ("fragil1_piezas", "Frágil 1"), ("fragil2_piezas", "Frágil 2"),
         ("manchado_piezas", "Manchado"), ("roto1_piezas", "Roto 1"),
         ("roto2_piezas", "Roto 2"), ("yema_piezas", "Yema")]
PRIMERA = {"bueno_piezas", "b1_piezas", "extra_piezas"}
ESTADOS = {"por_encima": "por encima", "en_linea": "en línea",
           "por_debajo": "por debajo", "sin_referencia": "sin referencia"}


def comparar(pct, estandar, banda):
    """Las tres palabras de Victor sobre el mismo semáforo del tablero: una sola convención."""
    if pct is None or estandar is None or float(estandar) == 0:
        return "sin_referencia"
    if float(pct) >= float(estandar):
        return "por_encima"
    if float(pct) >= float(estandar) - float(banda or 0):
        return "en_linea"
    return "por_debajo"


def _pct(num, den, dec=2):
    return round(num / den * 100, dec) if den else None


def _cajas(piezas, factor):
    return round((piezas or 0) / factor, 2) if factor else None


def cobertura(filas):
    """Días-sección con hoja: una sola cuenta para todas las pantallas."""
    return len({(f["unidad_id"], f["fecha"]) for f in filas})


# ------------------------------------------------------------------ producción
def produccion_por_dia(universo, dias, por_caja, por_extra, desglose_minimo=0):
    """Producción general de huevo: un renglón por día con cajas y % por tipo, y el total."""
    filas = []
    for d in dias:
        del_dia = [f for f in universo if f["fecha"] == d and f["piezas_total"] is not None]
        filas.append(_renglon_produccion(del_dia, por_caja, por_extra, d, desglose_minimo))
    total = _renglon_produccion([f for f in universo if f["piezas_total"] is not None],
                                por_caja, por_extra, None, desglose_minimo)
    return filas, total


def _renglon_produccion(filas, por_caja, por_extra, fecha, desglose_minimo=0):
    r = {"fecha": fecha, "con_hoja": len({f["unidad_id"] for f in filas}),
         "secciones": sorted({f["unidad_id"] for f in filas})}
    if not filas:
        r.update({"sin_hoja": True, "piezas": None, "cajas": None, "aves": None, "pct": None,
                  "casetas": 0, "casetas_con_aves": 0,
                  "tipos": {k: None for k, _ in TIPOS}, "tipos_pct": {k: None for k, _ in TIPOS},
                  "sin_desglosar": None, "pct_desglosado": None,
                  "pct_linea": None, "pct_segunda": None})
        return r
    piezas = sum(f["piezas_total"] for f in filas)
    tipos = {}
    for k, _ in TIPOS:
        factor = por_extra if k == "extra_piezas" else por_caja
        tipos[k] = _cajas(sum(f[k] or 0 for f in filas), factor)
    sin_desglosar = _cajas(sum(f["sin_desglosar_piezas"] or 0 for f in filas), por_caja)
    desglosadas = round(sum(tipos.values()), 2)
    cajas = round(desglosadas + sin_desglosar, 2)
    con_aves = [f for f in filas if f["ex_final"]]
    aves = sum(f["ex_final"] for f in con_aves)
    pct_desglosado = _pct(desglosadas, cajas)
    alcanza = pct_desglosado is not None and pct_desglosado >= float(desglose_minimo or 0)
    r.update({
        "sin_hoja": False, "piezas": piezas, "cajas": cajas, "aves": aves or None,
        # piezas y aves de las MISMAS casetas: el % no se puede rehacer dividiendo las dos columnas
        # si alguna caseta trae piezas y no aves; por eso la fila dice de cuántas casetas es cada cifra
        "casetas": len(filas), "casetas_con_aves": len(con_aves),
        "piezas_con_aves": sum(f["piezas_total"] for f in con_aves),
        "pct": _pct(sum(f["piezas_total"] for f in con_aves), aves),
        # todos los % de cajas sobre lo desglosado, para que se comparen entre sí
        "tipos": tipos, "tipos_pct": {k: _pct(v, desglosadas) for k, v in tipos.items()},
        "sin_desglosar": sin_desglosar, "pct_desglosado": pct_desglosado,
        "pct_linea": _pct(sum(v for k, v in tipos.items() if k in PRIMERA), desglosadas) if alcanza else None,
        "pct_segunda": _pct(sum(v for k, v in tipos.items() if k not in PRIMERA), desglosadas) if alcanza else None})
    return r


def resumen_por_semana(universo, inicio_semana, n_semanas, hasta, por_caja, por_extra,
                       secciones_posibles, desglose_minimo=0):
    """Una fila por semana, de la más vieja a la consultada, con su cobertura."""
    filas = []
    for i in range(n_semanas - 1, -1, -1):
        d1 = inicio_semana - timedelta(days=7 * i)
        d2 = d1 + timedelta(days=6)
        toda = [f for f in universo if d1 <= f["fecha"] <= d2]
        sem = [f for f in toda if f["piezas_total"] is not None]
        r = _renglon_produccion(sem, por_caja, por_extra, d1, desglose_minimo)
        r["desde"], r["hasta"] = d1, d2
        r["dias_seccion"] = cobertura(toda)
        r["posibles"] = secciones_posibles * 7
        r["aves_promedio"] = (round(r["aves"] / len({f["fecha"] for f in sem if f["ex_final"]}))
                              if r["aves"] else None)
        r["es_la_consultada"] = (i == 0)
        filas.append(r)
    return filas


# ------------------------------------------------------------ contra el estándar
def contra_estandar(universo, dias, por_caja, banda, nombres, postura_max=0):
    """
    Faltante de cajas contra el estándar, por sección y caseta: por día y en la semana.
    faltante = cajas que daría el estándar con las aves del día − cajas reales, nunca negativo.
    Un % de postura por encima de postura_max (una hoja mal leída: 482 % en S03 el 20-nov-2026) es
    una celda dudosa: se imprime como tal, no entra a la semana ni decide el estado.
    """
    tope = float(postura_max or 0)
    secciones = {}
    for f in universo:
        s = secciones.setdefault(f["unidad_id"], {"unidad_id": f["unidad_id"],
                                                  "nombre": nombres.get(f["unidad_id"], f["unidad_id"]),
                                                  "casetas": {}})
        c = s["casetas"].setdefault(f["parvada"], {
            "parvada": f["parvada"], "raza": f["raza"], "edad": None, "dias": {},
            "piezas": 0, "aves": 0, "std_x_aves": 0.0, "aves_con_std": 0, "faltante": 0.0,
            "sin_referencia": 0, "dudosas": 0})
        pct, std, aves, piezas = f["pct_prod_calculado"], f["estandar_pct_postura"], f["ex_final"], f["piezas_total"]
        dudosa = bool(tope and pct is not None and float(pct) > tope)
        dia = {"pct": pct, "std": std, "faltante": None, "dudosa": dudosa,
               "estado": "sin_referencia" if dudosa else comparar(pct, std, banda),
               "piezas": piezas if (piezas is not None and aves and not dudosa) else 0,
               "aves": aves if (piezas is not None and aves and not dudosa) else 0}
        if not dudosa and pct is not None and std is not None and aves:
            dia["faltante"] = round(max(0.0, float(std) / 100 * aves - (piezas or 0)) / por_caja, 1)
        if dudosa:
            c["dudosas"] += 1
        elif std is None or pct is None:
            c["sin_referencia"] += 1
        c["dias"][f["fecha"]] = dia
        if f["edad_semanas"] is not None:
            c["edad"] = f["edad_semanas"]
        if not dudosa and piezas is not None and aves:
            c["piezas"] += piezas
            c["aves"] += aves
            if std is not None:
                c["std_x_aves"] += float(std) * aves
                c["aves_con_std"] += aves
                c["faltante"] += dia["faltante"] or 0
    salida = []
    total = {"piezas": 0, "aves": 0, "std_x_aves": 0.0, "aves_con_std": 0, "faltante": 0.0, "casetas": 0,
             "sin_raza": 0, "dudosas": 0}
    for uid in sorted(secciones):
        s = secciones[uid]
        st = {"piezas": 0, "aves": 0, "std_x_aves": 0.0, "aves_con_std": 0, "faltante": 0.0, "dudosas": 0,
              "dias": {d: {"faltante": 0.0, "piezas": 0, "aves": 0, "dudosas": 0} for d in dias}}
        casetas = []
        for k in sorted(s["casetas"], key=_orden_parvada):
            c = s["casetas"][k]
            c["pct"] = _pct(c["piezas"], c["aves"])
            c["std"] = round(c["std_x_aves"] / c["aves_con_std"], 2) if c["aves_con_std"] else None
            c["estado"] = comparar(c["pct"], c["std"], banda)
            c["faltante"] = round(c["faltante"], 1) if c["aves_con_std"] else None
            if c["raza"] is None:
                total["sin_raza"] += 1
            for d, x in c["dias"].items():
                if d in st["dias"]:
                    st["dias"][d]["faltante"] += x["faltante"] or 0
                    st["dias"][d]["piezas"] += x["piezas"] or 0
                    st["dias"][d]["aves"] += x["aves"] or 0
                    st["dias"][d]["dudosas"] += 1 if x["dudosa"] else 0
            for kk in ("piezas", "aves", "std_x_aves", "aves_con_std", "dudosas"):
                st[kk] += c[kk]
                total[kk] += c[kk]
            st["faltante"] += c["faltante"] or 0
            total["faltante"] += c["faltante"] or 0
            casetas.append(c)
        total["casetas"] += len(casetas)
        for d in dias:
            x = st["dias"][d]
            x["pct"] = _pct(x["piezas"], x["aves"])
            x["faltante"] = round(x["faltante"], 1)
        st["pct"] = _pct(st["piezas"], st["aves"])
        st["std"] = round(st["std_x_aves"] / st["aves_con_std"], 2) if st["aves_con_std"] else None
        st["estado"] = comparar(st["pct"], st["std"], banda)
        st["faltante"] = round(st["faltante"], 1)
        salida.append({**s, "casetas": casetas, "total": st})
    total["pct"] = _pct(total["piezas"], total["aves"])
    total["std"] = round(total["std_x_aves"] / total["aves_con_std"], 2) if total["aves_con_std"] else None
    total["estado"] = comparar(total["pct"], total["std"], banda)
    total["faltante"] = round(total["faltante"], 1)
    return salida, total


# ------------------------------------------------------------------ mortalidad
def mortalidad(universo, dias, nombres, mort_max_pct=0):
    """
    Mortalidad de postura por sección, caseta y día; aves al inicio de la semana y %.
    Una celda con más mortalidad que mort_max_pct (% de las aves del día) se marca «alta»: la hoja
    puede traer ahí una despoblación o una salida (S09 caseta 2, nov-2026, 1,680 / 1,330 / 3,392 con
    98 semanas). No se descarta: se marca, y el total se da con y sin esas celdas. Una caseta sin aves
    al inicio legibles no entra al % de su sección (sus muertas sí se listan).
    """
    tope = float(mort_max_pct or 0)
    secciones = {}
    for f in universo:
        s = secciones.setdefault(f["unidad_id"], {"unidad_id": f["unidad_id"],
                                                  "nombre": nombres.get(f["unidad_id"], f["unidad_id"]),
                                                  "casetas": {}})
        c = s["casetas"].setdefault(f["parvada"], {"parvada": f["parvada"], "dias": {},
                                                   "total": 0, "total_sin_altas": 0, "altas": 0,
                                                   "aves_inicio": None, "primer_dia": None})
        m = f["mortalidad"]
        alta = bool(tope and m and f["ex_inicial"] and m / f["ex_inicial"] * 100 > tope)
        c["dias"][f["fecha"]] = {"n": m, "alta": alta}
        c["total"] += m or 0
        if alta:
            c["altas"] += 1
        else:
            c["total_sin_altas"] += m or 0
        if c["primer_dia"] is None or f["fecha"] < c["primer_dia"]:
            c["primer_dia"] = f["fecha"]
        # aves al inicio: la primera existencia inicial legible de la semana
        if f["ex_inicial"] and (c.get("dia_aves") is None or f["fecha"] < c["dia_aves"]):
            c["aves_inicio"], c["dia_aves"] = f["ex_inicial"], f["fecha"]
    salida = []
    llaves = ("total", "total_sin_altas", "altas", "aves_inicio", "total_con_aves",
              "sin_altas_con_aves", "casetas", "casetas_con_aves")
    total = {"dias": {d: 0 for d in dias}, **{k: 0 for k in llaves}}
    for uid in sorted(secciones):
        s = secciones[uid]
        st = {"dias": {d: 0 for d in dias}, **{k: 0 for k in llaves}}
        casetas = []
        for k in sorted(s["casetas"], key=_orden_parvada):
            c = s["casetas"][k]
            c["sin_aves"] = not c["aves_inicio"]
            c["pct"] = _pct(c["total"], c["aves_inicio"], 2)
            c["pct_sin_altas"] = _pct(c["total_sin_altas"], c["aves_inicio"], 2)
            for d in dias:
                st["dias"][d] += (c["dias"].get(d) or {}).get("n") or 0
            for kk in ("total", "total_sin_altas", "altas"):
                st[kk] += c[kk]
            st["casetas"] += 1
            if not c["sin_aves"]:
                st["aves_inicio"] += c["aves_inicio"]
                st["total_con_aves"] += c["total"]
                st["sin_altas_con_aves"] += c["total_sin_altas"]
                st["casetas_con_aves"] += 1
            casetas.append(c)
        # el % de la sección va sobre las casetas que traen aves: mismo numerador y denominador
        st["pct"] = _pct(st["total_con_aves"], st["aves_inicio"], 2)
        st["pct_sin_altas"] = _pct(st["sin_altas_con_aves"], st["aves_inicio"], 2)
        for d in dias:
            total["dias"][d] += st["dias"][d]
        for kk in llaves:
            total[kk] += st[kk]
        salida.append({**s, "casetas": casetas, "total": st})
    total["pct"] = _pct(total["total_con_aves"], total["aves_inicio"], 2)
    total["pct_sin_altas"] = _pct(total["sin_altas_con_aves"], total["aves_inicio"], 2)
    return salida, total


# ------------------------------------------------------------------ existencia
def existencia(universo, nombres):
    """Existencia al cierre: la final del último día con dato de cada caseta. Sin dato no es cero."""
    secciones = {}
    for f in universo:
        s = secciones.setdefault(f["unidad_id"], {"unidad_id": f["unidad_id"],
                                                  "nombre": nombres.get(f["unidad_id"], f["unidad_id"]),
                                                  "casetas": {}})
        c = s["casetas"].get(f["parvada"])
        if c is None:
            c = s["casetas"][f["parvada"]] = {"parvada": f["parvada"], "raza": f["raza"], "fecha": None,
                                              "edad": None, "aves": None, "ultimo_dia": f["fecha"]}
        c["ultimo_dia"] = max(c["ultimo_dia"], f["fecha"])
        if f["ex_final"] is not None and (c["fecha"] is None or f["fecha"] > c["fecha"]):
            c.update({"fecha": f["fecha"], "edad": f["edad_semanas"], "aves": f["ex_final"], "raza": f["raza"]})
        elif c["edad"] is None and f["edad_semanas"] is not None:
            c["edad"] = f["edad_semanas"]
    salida, total, sin_dato_total = [], 0, 0
    for uid in sorted(secciones):
        s = secciones[uid]
        casetas = [s["casetas"][k] for k in sorted(s["casetas"], key=_orden_parvada)]
        con = [c for c in casetas if c["aves"] is not None]
        st = sum(c["aves"] for c in con)
        sin_dato = len(casetas) - len(con)
        total += st
        sin_dato_total += sin_dato
        salida.append({**s, "casetas": casetas, "total": st if con else None, "sin_dato": sin_dato})
    return salida, {"aves": total, "sin_dato": sin_dato_total}


def lo_que_falta(universo, dias, secciones, nombres):
    """Por sección, los días sin hoja; y las secciones sin una sola hoja en la semana."""
    con = {(f["unidad_id"], f["fecha"]) for f in universo}
    salida = []
    for uid in secciones:
        sin = [d for d in dias if (uid, d) not in con]
        if sin:
            salida.append({"unidad_id": uid, "nombre": nombres.get(uid, uid), "dias": sin,
                           "toda": len(sin) == len(dias)})
    return salida


def _orden_parvada(etiqueta):
    try:
        return (0, float(str(etiqueta).replace(",", ".")), "")
    except ValueError:
        return (1, 0.0, str(etiqueta))


def armar(universo, universo_historico, rango, parametros, nombres, secciones_posibles, secciones=None):
    """Todo el cierre en un diccionario, listo para la plantilla y para el Excel."""
    dias = [rango["desde"] + timedelta(days=i) for i in range(rango["dias"])]
    por_caja, por_extra = parametros["por_caja"], parametros["por_extra"]
    desglose = parametros.get("desglose_minimo", 0)
    prod, prod_total = produccion_por_dia(universo, dias, por_caja, por_extra, desglose)
    semanas = resumen_por_semana(universo_historico, rango["desde"], parametros["n_semanas"],
                                 rango["hasta"], por_caja, por_extra, secciones_posibles, desglose)
    estandar, estandar_total = contra_estandar(universo, dias, por_caja, parametros["banda"], nombres,
                                               parametros.get("postura_max", 0))
    mort, mort_total = mortalidad(universo, dias, nombres, parametros.get("mort_max", 0))
    exist, exist_total = existencia(universo, nombres)
    faltan = lo_que_falta(universo, dias, secciones or [], nombres)
    return {
        "dias": dias, "tipos": TIPOS, "estados": ESTADOS,
        "produccion": prod, "produccion_total": prod_total,
        "semanas": semanas,
        "estandar": estandar, "estandar_total": estandar_total,
        "mortalidad": mort, "mortalidad_total": mort_total,
        "existencia": exist, "existencia_total": exist_total,
        "faltan": faltan, "sin_hoja_toda": [x for x in faltan if x["toda"]],
        "renglones": len(universo),
        "firmados": sum(1 for f in universo if f["firmado"]),
        "con_hoja": cobertura(universo),
        "posibles": secciones_posibles * rango["dias"],
        "parametros": parametros,
    }
