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


def produccion_por_dia(universo, dias, por_caja, por_extra):
    """Producción general de huevo: un renglón por día con cajas y % por tipo, y el total."""
    filas = []
    for d in dias:
        del_dia = [f for f in universo if f["fecha"] == d and f["piezas_total"] is not None]
        filas.append(_renglon_produccion(del_dia, por_caja, por_extra, fecha=d))
    total = _renglon_produccion([f for f in universo if f["piezas_total"] is not None],
                                por_caja, por_extra, fecha=None)
    return filas, total


def _renglon_produccion(filas, por_caja, por_extra, fecha):
    r = {"fecha": fecha, "con_hoja": len({f["unidad_id"] for f in filas}),
         "secciones": sorted({f["unidad_id"] for f in filas})}
    if not filas:
        r.update({"sin_hoja": True, "piezas": None, "cajas": None, "aves": None, "pct": None,
                  "tipos": {k: None for k, _ in TIPOS}, "tipos_pct": {k: None for k, _ in TIPOS},
                  "sin_desglosar": None, "pct_linea": None, "pct_segunda": None})
        return r
    piezas = sum(f["piezas_total"] for f in filas)
    tipos = {}
    for k, _ in TIPOS:
        factor = por_extra if k == "extra_piezas" else por_caja
        tipos[k] = _cajas(sum(f[k] or 0 for f in filas), factor)
    sin_desglosar = _cajas(sum(f["sin_desglosar_piezas"] or 0 for f in filas), por_caja)
    cajas = round(sum(tipos.values()) + sin_desglosar, 2)
    con_aves = [f for f in filas if f["ex_final"]]
    aves = sum(f["ex_final"] for f in con_aves)
    r.update({
        "sin_hoja": False, "piezas": piezas, "cajas": cajas, "aves": aves or None,
        "pct": _pct(sum(f["piezas_total"] for f in con_aves), aves),
        "tipos": tipos, "tipos_pct": {k: _pct(v, cajas) for k, v in tipos.items()},
        "sin_desglosar": sin_desglosar,
        "pct_linea": _pct(sum(v for k, v in tipos.items() if k in PRIMERA), cajas),
        "pct_segunda": _pct(sum(v for k, v in tipos.items() if k not in PRIMERA), cajas)})
    return r


def resumen_por_semana(universo, inicio_semana, n_semanas, hasta, por_caja, por_extra,
                       secciones_posibles):
    """Una fila por semana, de la más vieja a la consultada, con su cobertura."""
    filas = []
    for i in range(n_semanas - 1, -1, -1):
        d1 = inicio_semana - timedelta(days=7 * i)
        d2 = d1 + timedelta(days=6)
        sem = [f for f in universo if d1 <= f["fecha"] <= d2 and f["piezas_total"] is not None]
        r = _renglon_produccion(sem, por_caja, por_extra, fecha=d1)
        r["desde"], r["hasta"] = d1, d2
        r["dias_seccion"] = len({(f["unidad_id"], f["fecha"]) for f in sem})
        r["posibles"] = secciones_posibles * 7
        r["aves_promedio"] = (round(r["aves"] / len({f["fecha"] for f in sem if f["ex_final"]}))
                              if r["aves"] else None)
        r["es_la_consultada"] = (i == 0)
        filas.append(r)
    return filas


def contra_estandar(universo, dias, por_caja, banda, nombres):
    """
    Faltante de cajas contra el estándar, por sección y caseta: por día y en la semana.
    faltante = cajas que daría el estándar con las aves del día − cajas reales, nunca negativo.
    """
    secciones = {}
    for f in universo:
        s = secciones.setdefault(f["unidad_id"], {"unidad_id": f["unidad_id"],
                                                  "nombre": nombres.get(f["unidad_id"], f["unidad_id"]),
                                                  "casetas": {}})
        c = s["casetas"].setdefault(f["parvada"], {
            "parvada": f["parvada"], "raza": f["raza"], "edad": None, "dias": {},
            "piezas": 0, "aves": 0, "std_x_aves": 0.0, "aves_con_std": 0, "faltante": 0.0,
            "sin_referencia": 0})
        pct, std, aves, piezas = f["pct_prod_calculado"], f["estandar_pct_postura"], f["ex_final"], f["piezas_total"]
        dia = {"pct": pct, "std": std, "faltante": None, "estado": comparar(pct, std, banda),
               "piezas": piezas if (piezas is not None and aves) else 0,
               "aves": aves if (piezas is not None and aves) else 0}
        if pct is not None and std is not None and aves:
            dia["faltante"] = round(max(0.0, float(std) / 100 * aves - (piezas or 0)) / por_caja, 1)
        if std is None or pct is None:
            c["sin_referencia"] += 1
        c["dias"][f["fecha"]] = dia
        if f["edad_semanas"] is not None:
            c["edad"] = f["edad_semanas"]
        if piezas is not None and aves:
            c["piezas"] += piezas
            c["aves"] += aves
            if std is not None:
                c["std_x_aves"] += float(std) * aves
                c["aves_con_std"] += aves
                c["faltante"] += dia["faltante"] or 0
    salida = []
    total = {"piezas": 0, "aves": 0, "std_x_aves": 0.0, "aves_con_std": 0, "faltante": 0.0, "casetas": 0,
             "sin_raza": 0}
    for uid in sorted(secciones):
        s = secciones[uid]
        st = {"piezas": 0, "aves": 0, "std_x_aves": 0.0, "aves_con_std": 0, "faltante": 0.0,
              "dias": {d: {"faltante": 0.0, "piezas": 0, "aves": 0} for d in dias}}
        casetas = []
        for k in sorted(s["casetas"], key=_orden_parvada):
            c = s["casetas"][k]
            c["pct"] = _pct(c["piezas"], c["aves"])
            c["std"] = round(c["std_x_aves"] / c["aves_con_std"], 2) if c["aves_con_std"] else None
            c["estado"] = comparar(c["pct"], c["std"], banda)
            c["faltante"] = round(c["faltante"], 1)
            if c["raza"] is None:
                total["sin_raza"] += 1
            for d, x in c["dias"].items():
                if d in st["dias"]:
                    st["dias"][d]["faltante"] += x["faltante"] or 0
                    st["dias"][d]["piezas"] += x["piezas"] or 0
                    st["dias"][d]["aves"] += x["aves"] or 0
            for kk in ("piezas", "aves", "std_x_aves", "aves_con_std", "faltante"):
                st[kk] += c[kk]
                total[kk] += c[kk]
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


def mortalidad(universo, dias, nombres):
    """Mortalidad de postura por sección, caseta y día; aves al inicio de la semana y %."""
    secciones = {}
    for f in universo:
        s = secciones.setdefault(f["unidad_id"], {"unidad_id": f["unidad_id"],
                                                  "nombre": nombres.get(f["unidad_id"], f["unidad_id"]),
                                                  "casetas": {}})
        c = s["casetas"].setdefault(f["parvada"], {"parvada": f["parvada"], "dias": {},
                                                   "total": 0, "aves_inicio": None, "primer_dia": None})
        c["dias"][f["fecha"]] = f["mortalidad"]
        c["total"] += f["mortalidad"] or 0
        if c["primer_dia"] is None or f["fecha"] < c["primer_dia"]:
            c["primer_dia"], c["aves_inicio"] = f["fecha"], f["ex_inicial"]
    salida = []
    total = {"dias": {d: 0 for d in dias}, "total": 0, "aves_inicio": 0}
    for uid in sorted(secciones):
        s = secciones[uid]
        st = {"dias": {d: 0 for d in dias}, "total": 0, "aves_inicio": 0}
        casetas = []
        for k in sorted(s["casetas"], key=_orden_parvada):
            c = s["casetas"][k]
            c["pct"] = _pct(c["total"], c["aves_inicio"], 2)
            for d in dias:
                st["dias"][d] += c["dias"].get(d) or 0
            st["total"] += c["total"]
            st["aves_inicio"] += c["aves_inicio"] or 0
            casetas.append(c)
        st["pct"] = _pct(st["total"], st["aves_inicio"], 2)
        for d in dias:
            total["dias"][d] += st["dias"][d]
        total["total"] += st["total"]
        total["aves_inicio"] += st["aves_inicio"]
        salida.append({**s, "casetas": casetas, "total": st})
    total["pct"] = _pct(total["total"], total["aves_inicio"], 2)
    return salida, total


def existencia(universo, nombres):
    """Existencia al cierre: la final del último día con hoja de cada caseta."""
    secciones = {}
    for f in universo:
        s = secciones.setdefault(f["unidad_id"], {"unidad_id": f["unidad_id"],
                                                  "nombre": nombres.get(f["unidad_id"], f["unidad_id"]),
                                                  "casetas": {}})
        c = s["casetas"].get(f["parvada"])
        if c is None or f["fecha"] > c["fecha"]:
            s["casetas"][f["parvada"]] = {"parvada": f["parvada"], "raza": f["raza"],
                                          "fecha": f["fecha"], "edad": f["edad_semanas"],
                                          "aves": f["ex_final"]}
    salida, total = [], 0
    for uid in sorted(secciones):
        s = secciones[uid]
        casetas = [s["casetas"][k] for k in sorted(s["casetas"], key=_orden_parvada)]
        st = sum(c["aves"] or 0 for c in casetas)
        total += st
        salida.append({**s, "casetas": casetas, "total": st})
    return salida, total


def _orden_parvada(etiqueta):
    try:
        return (0, float(str(etiqueta).replace(",", ".")), "")
    except ValueError:
        return (1, 0.0, str(etiqueta))


def armar(universo, universo_historico, rango, parametros, nombres, secciones_posibles):
    """Todo el cierre en un diccionario, listo para la plantilla y para el Excel."""
    dias = [rango["desde"] + timedelta(days=i) for i in range(rango["dias"])]
    por_caja, por_extra = parametros["por_caja"], parametros["por_extra"]
    prod, prod_total = produccion_por_dia(universo, dias, por_caja, por_extra)
    semanas = resumen_por_semana(universo_historico, rango["desde"], parametros["n_semanas"],
                                 rango["hasta"], por_caja, por_extra, secciones_posibles)
    estandar, estandar_total = contra_estandar(universo, dias, por_caja, parametros["banda"], nombres)
    mort, mort_total = mortalidad(universo, dias, nombres)
    exist, exist_total = existencia(universo, nombres)
    return {
        "dias": dias, "tipos": TIPOS, "estados": ESTADOS,
        "produccion": prod, "produccion_total": prod_total,
        "semanas": semanas,
        "estandar": estandar, "estandar_total": estandar_total,
        "mortalidad": mort, "mortalidad_total": mort_total,
        "existencia": exist, "existencia_total": exist_total,
        "renglones": len(universo),
        "firmados": sum(1 for f in universo if f["firmado"]),
        "con_hoja": len({(f["unidad_id"], f["fecha"]) for f in universo}),
        "posibles": secciones_posibles * rango["dias"],
        "parametros": parametros,
    }
