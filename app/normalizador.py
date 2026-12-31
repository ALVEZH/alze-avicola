"""
ALZE — capa limpia. Convierte raw_* en fact_*.

Reglas confirmadas contra los reportes reales de S03 y S04:

  * La caja es de 360 piezas. La de EXTRA es de 240. Ambas configurables.
  * En un campo de restos, la notacion "a+b" significa a cajas mas b piezas:
    "3+67" = 3*360 + 67 = 1147.
  * El TOTAL declarado de cada caseta suma EXACTO el renglon TOTAL del papel
    (79,267 piezas en S03 del 05-ago). Por eso piezas_total salía del total
    declarado y no de la suma de componentes.
  * En agosto la diferencia entre componentes y total declarado era lo que el
    lector no alcanzaba a leer del bloque derecho (YEMA/B1/EXTRA), y se guarda
    como piezas_sin_desglosar. Eso sigue valiendo cuando un tipo sale ilegible.
    Cuando TODOS los tipos se leyeron y aun así no suman el TOTAL, ya no es
    lectura que falte: el 30-dic-2026, con claude-opus-5-6, el Excel de Control
    de Producción coincidió con la suma de los tipos 35 veces y con el TOTAL
    escrito 4 (107 hojas, 645 casetas). Cuál cuenta lo dice el parámetro
    normalizacion.piezas_si_no_cuadra (ver piezas_caseta), y la regla V14 marca
    cada caseta así para mirarla contra la foto. Un TOTAL que una persona
    corrigió manda siempre.
  * La edad "76.6" es semana 76 dia 6. El dia va de 0 a 6, nunca de 1 a 7.
  * Todo hecho nace 'provisional'. Solo la firma lo vuelve real.
"""
import os
import re
from datetime import date

import psycopg
from psycopg.rows import dict_row

DSN = os.environ.get("AVICOLA_DB_DSN") or next(
    l.split("=", 1)[1].strip() for l in open("/opt/avicola/.env", encoding="utf-8")
    if l.startswith("AVICOLA_DB_DSN="))

TIPOS_HUEVO = ["blanco", "roto1", "roto2", "manchado", "fragil1", "fragil2", "yema", "b1"]
MAPA_FACT = {"blanco": "bueno_piezas", "roto1": "roto1_piezas", "roto2": "roto2_piezas",
             "manchado": "manchado_piezas", "fragil1": "fragil1_piezas",
             "fragil2": "fragil2_piezas", "yema": "yema_piezas", "b1": "b1_piezas"}


# --------------------------------------------------------------------- utiles
def config(cx, clave, defecto):
    r = cx.execute("SELECT COALESCE(valor,valor_default) v FROM app.configuracion "
                   "WHERE clave=%s", (clave,)).fetchone()
    return (r["v"] if r and r["v"] is not None else defecto)


# Los signos que en el papel quieren decir «nada», igual que la casilla vacía. Viven en
# Configuración (lectura.marcas_nada, separados por espacio) y los usan el normalizador y el
# validador: UNA sola lista para guardar y para revisar. Antes había dos copias y ninguna
# traía «=»: la Sección 1 lo escribe donde no hubo sueltas y se tomaba como ilegible, con lo
# que el huevo bueno de toda la caseta quedaba vacío (hoja 26-12-14-S01, casetas 1 y 5:
# 32,760 piezas). La propia hoja lo confirma: en 20 columnas el TOTAL del papel cuadra con
# «=» = 0 y en ninguna con «=» = «igual que arriba» (medido el 20-dic-2026, TODO W29).
# Sólo aplica a casillas de NÚMERO: en el tipo de alimento «=» sí es «igual que arriba», y
# este módulo no lo convierte.
MARCAS_NADA_OMISION = "- -- — – _ ="
RAYAS = set(MARCAS_NADA_OMISION.split())


def cargar_marcas_nada(cx):
    """
    Lee lectura.marcas_nada y la deja en RAYAS (el mismo objeto que importa el
    validador). Si el parámetro no existe o quedó vacío, vale la lista por
    omisión: quedarse sin rayas haría ilegible cada «-» del papel.
    """
    marcas = set(str(config(cx, "lectura.marcas_nada", MARCAS_NADA_OMISION) or "").split())
    RAYAS.clear()
    RAYAS.update(marcas or MARCAS_NADA_OMISION.split())
    return RAYAS


# «a+b» en las piezas sueltas. En agosto (S03 y S04) «3+67» era 3 cajas y 67 piezas, y así se contó siempre. El
# 30-dic-2026, en 151 casetas de octubre y noviembre con «a+b» en un tipo y la a de 10 o más («310+108», «300+120»),
# el Excel de Control de Producción coincidió con a MÁS b piezas en 116 y con a CAJAS más b en ninguna; con la a
# menor de 10 quedó 4 a 3 (7 casetas). En producción había 219 casillas así, 189 con la a de 10 o más: 300 cajas de
# roto en una caseta inflaban el desglose por tipo. Desde qué número la a deja de ser cajas lo dice Configuración
# (lectura.mas_a_es_cajas_si_menor_que). Sin el parámetro, o si no es un entero positivo, la a es cajas siempre: la
# cuenta de antes. Lo carga cargar_notacion(); el validador usa esta misma cuenta (validador._pz), no una copia.
MAS_CAJAS_MENOR_QUE = {"valor": None}


def cargar_notacion(cx):
    """Cómo se lee la notación del papel: los signos que valen «nada» y desde dónde la a de «a+b» ya no es cajas."""
    cargar_marcas_nada(cx)
    try:
        v = int(str(config(cx, "lectura.mas_a_es_cajas_si_menor_que", "") or "").strip())
        MAS_CAJAS_MENOR_QUE["valor"] = v if v > 0 else None
    except ValueError:
        MAS_CAJAS_MENOR_QUE["valor"] = None
    return MAS_CAJAS_MENOR_QUE["valor"]


def _celda(v):
    """
    Una raya en el papel es «nada», igual que la celda vacía. La hoja del
    18-oct-2026 trae rayas en FRÁGIL y en YEMA; con una sola, `float('—')`
    tumbaba la normalización del reporte entero y se quedaba fuera de las
    tablas por semana. Qué cuenta como raya lo dice RAYAS (ver arriba).
    """
    if isinstance(v, str):
        v = v.strip()
        return "" if v in RAYAS else v
    return v


def a_piezas(cajas, restos, por_caja):
    """
    cajas + restos -> piezas. Acepta la notacion 'a+b' en restos: la a es cajas
    si es menor que lectura.mas_a_es_cajas_si_menor_que, y piezas si no (ver
    MAS_CAJAS_MENOR_QUE, arriba).

    Una celda que no es número («L-234 CH-242», escrito así en una hoja de
    octubre, o el «?» de una celda ilegible) da None: no se sabe. Antes tronaba y
    se llevaba la normalización del reporte entero; V2 ya marca cuando la suma
    no reproduce el TOTAL.

    Las dos celdas vacías dan CERO, no None: en este formato una FRÁGIL o una
    YEMA sin nada escrito es que no hubo (Victor, 11-nov-2026). Antes salía None
    y se contaba como «sin desglosar» y como duda.
    """
    try:
        return _a_piezas(cajas, restos, por_caja)
    except ValueError:
        return None


def _a_piezas(cajas, restos, por_caja):
    total = 0
    c = _celda(cajas)
    if c not in (None, ""):
        total += int(float(c)) * por_caja
    r = _celda(restos)
    if r in (None, ""):
        return total
    r = str(r)
    if "+" in r:
        a, b = r.split("+", 1)
        a = int(float(a))
        tope = MAS_CAJAS_MENOR_QUE["valor"]
        return total + (a * por_caja if tope is None or a < tope else a) + int(float(b))
    return total + int(float(r))


# «CASETA 1», «Caseta 1», «CAS. 1», «Cas 1» son la caseta 1 del censo. Sólo se
# quita la palabra cuando le sigue un número: «C1», «2R» o «D2» son etiquetas
# reales y se quedan como están. La hoja 26-10-08-S08 escribe «CAS. 1» y sus
# tres casetas se quedaban sin parvada, fuera de toda tabla.
PREFIJO_CASETA = re.compile(r"^CAS(?:ETA)?\.?\s*(?=\d)", re.IGNORECASE)


def etiqueta_caseta(etiqueta):
    """La etiqueta del papel tal como la nombra el censo (`parvada.etiqueta_reporte`)."""
    t = re.sub(r"\s+", " ", str(etiqueta or "")).strip()
    return PREFIJO_CASETA.sub("", t).strip()


def partir_edad(txt):
    """'76.6' -> (76, 6). El dia va de 0 a 6. '30+1' también: así la escribe S08."""
    if not txt:
        return None, None
    m = re.match(r"^\s*(\d+)(?:\s*[.,+]\s*(\d))?\s*$", str(txt))
    if not m:
        return None, None
    semana = int(m.group(1))
    dia = int(m.group(2)) if m.group(2) is not None else 0
    if not (0 <= semana <= 130) or not (0 <= dia <= 6):
        return None, None
    return semana, dia


def a_entero(v):
    v = _celda(v)
    if v in (None, ""):
        return None
    try:
        return int(float(str(v).replace(",", "")))
    except ValueError:
        return None


def a_decimal(v):
    v = _celda(v)
    if v in (None, ""):
        return None
    try:
        return float(str(v).replace(",", ""))
    except ValueError:
        return None


# ------------------------------------------------- piezas de una caseta
# Qué cuenta cuando el TOTAL escrito de una caseta no es la suma de sus tipos. Vive en Configuración
# (normalizacion.piezas_si_no_cuadra). Sólo el valor exacto «suma_de_tipos» cambia el comportamiento: vacío, mal
# escrito o sin sembrar deja el de siempre, el TOTAL escrito. Y aun así la suma vale sólo para las hojas que leyó un
# modelo de normalizacion.suma_solo_con_lector (regla_de_la_hoja, abajo): la regla depende del lector.
REGLA_SUMA = "suma_de_tipos"
REGLA_TOTAL = "total_escrito"


def regla_de_la_hoja(cx, reporte_id):
    """
    Qué cuenta en ESTA hoja cuando los tipos de una caseta no suman su TOTAL: «suma_de_tipos» o «total_escrito».

    Medido el 30-dic-2026 contra el Excel de Control de Producción (107 hojas, 645 casetas), con el código del sistema
    (_AGENT/herramientas/medir_con_codigo.py): con lo que lee claude-opus-5-6 la suma sube las casetas exactas de 543
    a 560 y las hojas de control de 97 a 99 de 99; con lo que leía claude-opus-5-5 las BAJA de 515 a 503. Y volver a
    normalizar con la suma las 639 hojas guardadas (leídas por claude-opus-5 y 5-5) bajaba lo guardado de 632 a 592
    casetas iguales al Excel: esos lectores leían bien el TOTAL y erraban un tipo por 2 o 6 piezas. Por eso la suma
    vale sólo si la ÚLTIMA lectura de la hoja la hizo un modelo de normalizacion.suma_solo_con_lector (separados por
    espacio o «|»). Lista vacía, hoja sin lectura registrada o leída por otro modelo: el TOTAL escrito, como siempre.
    """
    regla = str(config(cx, "normalizacion.piezas_si_no_cuadra", REGLA_TOTAL) or "").strip()
    if regla != REGLA_SUMA:
        return REGLA_TOTAL
    lectores = set(str(config(cx, "normalizacion.suma_solo_con_lector", "") or "").replace("|", " ").split())
    if not lectores:
        return REGLA_TOTAL
    ultima = cx.execute("""SELECT modelo FROM alze.interpretacion WHERE reporte_id = %s
                           ORDER BY corrida_en DESC NULLS LAST, interpretacion_id DESC LIMIT 1""",
                        (reporte_id,)).fetchone()
    return REGLA_SUMA if ultima and ultima["modelo"] in lectores else REGLA_TOTAL


def piezas_caseta(declarado, comp, regla, total_corregido=False):
    """
    (TOTAL escrito en piezas o None, {tipo: piezas o None}, regla, ¿una persona corrigió el TOTAL?)
        -> (piezas_total, piezas_sin_desglosar)

      * Sin TOTAL escrito: la suma de los tipos; con un tipo ilegible, None (no se sabe; W30, 21-dic-2026: la
        suma parcial es un total más chico que el real).
      * Con un tipo ilegible: manda el TOTAL, y no hay «sin desglosar» que medir.
      * Todos los tipos leídos y la suma no da el TOTAL: con la regla «suma_de_tipos» cuenta la suma, salvo que una
        persona haya corregido ese TOTAL. Las 292 casillas de TOTAL que se corrigieron con el Excel de Control de
        Producción (13 y 28-nov-2026) son la cifra buena: si la suma de tipos (leída por la máquina) las pisara, se
        perdería la corrección sin que nadie la deshiciera.
    """
    suma_comp = sum(v for v in comp.values() if v)
    hay_ilegible = any(v is None for v in comp.values())
    if declarado is None:
        return (None if hay_ilegible else suma_comp), 0
    if hay_ilegible:
        return declarado, 0
    if regla == REGLA_SUMA and declarado != suma_comp and not total_corregido:
        return suma_comp, 0
    return declarado, declarado - suma_comp


def totales_corregidos(cx, reporte_id):
    """Renglones (fila) de raw_produccion de esta hoja cuyo TOTAL corrigió una persona, con cualquier origen."""
    filas = cx.execute("""
        SELECT DISTINCT split_part(llave, '|', 2) AS fila FROM alze.correccion
        WHERE tabla = 'alze.raw_produccion' AND llave LIKE %s AND campo IN ('total_cajas', 'total_restos')
    """, (f"{reporte_id}|%",)).fetchall()
    return {int(f["fila"]) for f in filas if str(f["fila"]).isdigit()}


# ------------------------------------------------------------ resolver parvada
def resolver_parvada(cx, unidad_id, etiqueta, fecha):
    """
    (unidad, etiqueta del papel, fecha) -> parvada_id

    Conservador a proposito: mientras 'fecha_ingreso' este vacio en el censo
    (pendiente P-01b) solo se acepta la coincidencia cuando hay UNA sola
    parvada posible. Con dos candidatas se devuelve None y se levanta V12,
    en vez de elegir la mas probable.
    """
    filas = cx.execute("""
        SELECT p.parvada_id, p.fecha_ingreso, p.fecha_salida
        FROM alze.parvada p JOIN alze.dim_caseta c ON c.caseta_id = p.caseta_id
        WHERE c.unidad_id = %s AND p.etiqueta_reporte = %s
    """, (unidad_id, etiqueta)).fetchall()
    if not filas:
        return None, "no hay parvada con esa etiqueta en el censo"
    vigentes = [f for f in filas
                if (f["fecha_ingreso"] is None or f["fecha_ingreso"] <= fecha)
                and (f["fecha_salida"] is None or f["fecha_salida"] >= fecha)]
    if len(vigentes) == 1:
        return vigentes[0]["parvada_id"], None
    if not vigentes:
        return None, "ninguna parvada vigente en esa fecha"
    return None, f"{len(vigentes)} parvadas posibles: hace falta fecha_ingreso (P-01b)"


# ----------------------------------------------------------------- normalizar
def normalizar_reporte(cx, reporte_id, por_caja, por_caja_extra):
    rep = cx.execute("SELECT * FROM alze.reporte WHERE reporte_id=%s", (reporte_id,)).fetchone()
    if not rep:
        return {"reporte_id": reporte_id, "error": "no existe"}
    if rep["estado"] == "validado":
        # W44 (20-dic-2026): volver a normalizar la hoja firmada 26-12-14-S01 en el ensayo le cambió el bueno de la
        # caseta 1 de vacío a 14,760 y la dejó «validado». Lo firmado no lo pisa la máquina: para cambiarlo se reabre
        # (otra persona que quien firmó, con motivo) y la bitácora guarda las cifras firmadas antes.
        return {"reporte_id": reporte_id, "omitido": "firmada: no se vuelve a normalizar"}
    unidad, fecha = rep["unidad_id"], rep["fecha"]
    res = {"reporte_id": reporte_id, "produccion": 0, "existencia": 0,
           "alimento_caseta": 0, "alimento_silo": 0, "envases": 0,
           "sin_parvada": [], "piezas_total": 0, "piezas_sin_desglosar": 0}

    # ---- existencia primero: da las aves para calcular el % de postura ----
    aves = {}
    for f in cx.execute("SELECT * FROM alze.raw_existencia WHERE reporte_id=%s ORDER BY fila",
                        (reporte_id,)).fetchall():
        etiqueta = etiqueta_caseta(f["etiqueta_caseta"])
        if not etiqueta or etiqueta.upper() == "TOTAL":
            continue
        pid, motivo = resolver_parvada(cx, unidad, etiqueta, fecha)
        if not pid:
            res["sin_parvada"].append((etiqueta, motivo))
            continue
        sem, dia = partir_edad(f["edad"])
        ini, mor = a_entero(f["ex_inicial"]), a_entero(f["mortalidad"])
        ent, sal = a_entero(f["entradas"]) or 0, a_entero(f["salidas"]) or 0
        fin = a_entero(f["ex_final"])
        pct_mor = round(mor / ini * 100, 4) if (ini and mor is not None) else None
        aves[etiqueta] = fin
        cx.execute("""
            INSERT INTO alze.fact_existencia
              (fecha,parvada_id,reporte_id,edad_semanas,edad_dia,ex_inicial,entradas,
               mortalidad,salidas,ex_final,pct_mortalidad)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
            ON CONFLICT (fecha,parvada_id,version) DO UPDATE SET
              edad_semanas=EXCLUDED.edad_semanas, edad_dia=EXCLUDED.edad_dia,
              ex_inicial=EXCLUDED.ex_inicial, entradas=EXCLUDED.entradas,
              mortalidad=EXCLUDED.mortalidad, salidas=EXCLUDED.salidas,
              ex_final=EXCLUDED.ex_final, pct_mortalidad=EXCLUDED.pct_mortalidad
        """, (fecha, pid, reporte_id, sem, dia, ini, ent, mor, sal, fin, pct_mor))
        res["existencia"] += 1

    # ---- produccion ----
    regla_piezas = regla_de_la_hoja(cx, reporte_id)
    corregidos = totales_corregidos(cx, reporte_id)
    for f in cx.execute("SELECT * FROM alze.raw_produccion WHERE reporte_id=%s ORDER BY fila",
                        (reporte_id,)).fetchall():
        etiqueta = etiqueta_caseta(f["etiqueta_caseta"])
        if not etiqueta or etiqueta.upper() == "TOTAL":
            continue
        pid, motivo = resolver_parvada(cx, unidad, etiqueta, fecha)
        if not pid:
            if (etiqueta, motivo) not in res["sin_parvada"]:
                res["sin_parvada"].append((etiqueta, motivo))
            continue
        comp = {}
        for t in TIPOS_HUEVO:
            comp[MAPA_FACT[t]] = a_piezas(f[f"{t}_cajas"], f[f"{t}_restos"], por_caja)
        comp["extra_piezas"] = a_piezas(f["extra_cajas"], f["extra_restos"], por_caja_extra)

        # El TOTAL sólo vale como declarado si trae sus cajas. Con las cajas en
        # duda (null) y los restos leídos, a_piezas devolvía los puros restos:
        # la caseta 1 de 26-10-18-S09 salía con 74 piezas en vez de ~81 mil, y
        # su % de postura en 0.07. Sin cajas, manda la suma de los tipos.
        declarado = (a_piezas(f["total_cajas"], f["total_restos"], por_caja)
                     if _celda(f["total_cajas"]) not in (None, "") else None)
        # Un tipo ilegible («?», o texto que no es número) da None en a_piezas. Qué cuenta en cada caso lo explica
        # piezas_caseta, arriba: es la única fuente de esa regla.
        total, sin_desglosar = piezas_caseta(declarado, comp, regla_piezas, f["fila"] in corregidos)

        aves_fin = aves.get(etiqueta)
        pct_calc = round(total / aves_fin * 100, 2) if (aves_fin and total) else None
        if pct_calc is not None and pct_calc >= 1000:
            pct_calc = None          # aves imposibles: no cabe en numeric(5,2) ni dice nada
        # Un % de postura declarado fuera de 0–100 no es un %: la hoja S09 del
        # 10-oct lo escribe sin punto («7492» por 74.92) y tronaba la columna
        # numeric(5,2) con todo el reporte. Se deja vacío; el calculado manda.
        pct_dec = a_decimal(f["pct_prod"])
        if pct_dec is not None and not 0 <= pct_dec <= 100:
            pct_dec = None

        cx.execute(f"""
            INSERT INTO alze.fact_produccion
              (fecha,parvada_id,reporte_id,{','.join(comp)},piezas_total,
               pct_prod_declarado,pct_prod_calculado)
            VALUES (%s,%s,%s,{','.join(['%s'] * len(comp))},%s,%s,%s)
            ON CONFLICT (fecha,parvada_id,version) DO UPDATE SET
              {','.join(f'{k}=EXCLUDED.{k}' for k in comp)},
              piezas_total=EXCLUDED.piezas_total,
              pct_prod_declarado=EXCLUDED.pct_prod_declarado,
              pct_prod_calculado=EXCLUDED.pct_prod_calculado
        """, (fecha, pid, reporte_id, *comp.values(), total, pct_dec, pct_calc))
        res["produccion"] += 1
        res["piezas_total"] += total or 0
        res["piezas_sin_desglosar"] += sin_desglosar or 0

    # ---- alimento ----
    consumo_caseta: dict[str, float] = {}
    ilegible_caseta: set = set()
    for f in cx.execute("SELECT * FROM alze.raw_alimento WHERE reporte_id=%s ORDER BY fila",
                        (reporte_id,)).fetchall():
        etiqueta = etiqueta_caseta(f["etiqueta_caseta"])
        if not etiqueta or etiqueta.upper() == "TOTAL":
            continue
        es_silo = (f["es_silo"] or "").lower() in ("si", "sí", "true", "1")
        if es_silo:
            # El silo se identifica por (unidad, numero). Se crea si no existe:
            # el papel lo declara, el catalogo todavia no (P-16/P-17).
            numero = a_entero(re.sub(r"\D", "", etiqueta) or "0") or 1
            silo_id = f"{unidad}-S{numero}"
            cx.execute("""INSERT INTO alze.dim_silo (silo_id,unidad_id,numero)
                          VALUES (%s,%s,%s) ON CONFLICT (silo_id) DO NOTHING""",
                       (silo_id, unidad, numero))
            cx.execute("""
                INSERT INTO alze.fact_alimento_silo
                  (fecha,silo_id,reporte_id,tipo_alimento,ex_inicial_kg,entrada_kg,
                   consumo_kg,ex_final_kg,tinta)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)
                ON CONFLICT (fecha,silo_id,version) DO UPDATE SET
                  ex_inicial_kg=EXCLUDED.ex_inicial_kg, entrada_kg=EXCLUDED.entrada_kg,
                  consumo_kg=EXCLUDED.consumo_kg, ex_final_kg=EXCLUDED.ex_final_kg
            """, (fecha, silo_id, reporte_id, None,
                  a_decimal(f["ex_inicial"]), a_decimal(f["entrada"]),
                  a_decimal(f["consumo"]), a_decimal(f["ex_final"]), f["tinta"]))
            res["alimento_silo"] += 1
        else:
            base = etiqueta.split(".")[0]
            fila_c = cx.execute("""SELECT caseta_id FROM alze.dim_caseta
                                   WHERE unidad_id=%s AND caseta=%s""", (unidad, base)).fetchone()
            if not fila_c:
                continue
            # Las parvadas con decimal (1 y 1.1) comparten caseta fisica, asi que
            # su consumo se acumula EN MEMORIA durante esta corrida. Acumularlo en
            # la base con "consumo + EXCLUDED" haria crecer el dato en cada
            # re-ejecucion, que es justo lo que V5 detecto.
            cid = fila_c["caseta_id"]
            # W30 (21-dic-2026): el «?» se sumaba como 0 y la hoja firmada 26-12-14-S01 quedó con 5,968 kg menos
            # (casetas 4 y 5 en 0 kg). Un consumo ilegible deja la caseta en «no se sabe» aunque otra parvada de la
            # misma caseta sí se lea: medio consumo no es el consumo. La celda vacía sigue contando como nada.
            kg = a_decimal(f["consumo"])
            if kg is None and _celda(f["consumo"]) not in (None, ""):
                ilegible_caseta.add(cid)
            consumo_caseta[cid] = (consumo_caseta.get(cid) or 0) + (kg or 0)
            res["alimento_caseta"] += 1

    for cid, kg in consumo_caseta.items():
        if cid in ilegible_caseta:
            kg = None
        cx.execute("""
            INSERT INTO alze.fact_alimento_caseta (fecha,caseta_id,reporte_id,consumo_kg)
            VALUES (%s,%s,%s,%s)
            ON CONFLICT (fecha,caseta_id,version) DO UPDATE SET
              consumo_kg = EXCLUDED.consumo_kg, reporte_id = EXCLUDED.reporte_id
        """, (fecha, cid, reporte_id, kg))

    # ---- envases ----
    for f in cx.execute("SELECT * FROM alze.raw_envases WHERE reporte_id=%s ORDER BY fila",
                        (reporte_id,)).fetchall():
        tipo = (f["etiqueta_envase"] or "").strip()
        if not tipo:
            continue
        if not cx.execute("SELECT 1 FROM alze.dim_envase WHERE tipo_envase=%s", (tipo,)).fetchone():
            continue
        cx.execute("""
            INSERT INTO alze.fact_envases
              (fecha,unidad_id,tipo_envase,reporte_id,ex_inicial,recibido,consumo,ex_final)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
            ON CONFLICT (fecha,unidad_id,tipo_envase,version) DO UPDATE SET
              ex_inicial=EXCLUDED.ex_inicial, recibido=EXCLUDED.recibido,
              consumo=EXCLUDED.consumo, ex_final=EXCLUDED.ex_final
        """, (fecha, unidad, tipo, reporte_id, a_decimal(f["ex_inicial"]),
              a_decimal(f["recibido"]), a_decimal(f["consumo"]), a_decimal(f["ex_final"])))
        res["envases"] += 1

    # V12: se limpian las del propio motor antes de volver a levantarlas,
    # para que no queden hallazgos de corridas viejas.
    cx.execute("DELETE FROM alze.validacion WHERE reporte_id=%s AND regla='V12' AND NOT resuelta",
               (reporte_id,))
    for etiqueta, motivo in res["sin_parvada"]:
        # Si alguien ya la cerró con su causa y el hallazgo es el mismo, no se vuelve a abrir (plan de alertas, fase 2)
        cx.execute("""INSERT INTO alze.validacion
                      (reporte_id,regla,nivel,entidad,mensaje,valor_hallado,bloque,fila_etiqueta)
                      SELECT %s,'V12','error',%s,%s,%s,'existencia',%s
                      WHERE NOT EXISTS (SELECT 1 FROM alze.validacion
                          WHERE reporte_id=%s AND regla='V12' AND resuelta
                            AND bloque='existencia' AND fila_etiqueta IS NOT DISTINCT FROM %s
                            AND valor_hallado IS NOT DISTINCT FROM %s)""",
                   (reporte_id, f"caseta {etiqueta}",
                    "No se pudo resolver la parvada: el hecho no se escribio", motivo,
                    str(etiqueta), reporte_id, str(etiqueta), motivo))
    return res


def normalizar(reportes=None):
    with psycopg.connect(DSN, row_factory=dict_row, autocommit=True) as cx:
        cargar_notacion(cx)
        por_caja = int(config(cx, "huevo.piezas_por_caja", "360"))
        por_extra = int(config(cx, "huevo.piezas_por_caja_extra", "240"))
        if reportes is None:
            reportes = [r["reporte_id"] for r in cx.execute(
                "SELECT reporte_id FROM alze.reporte ORDER BY fecha, unidad_id").fetchall()]
        return [normalizar_reporte(cx, r, por_caja, por_extra) for r in reportes]


if __name__ == "__main__":
    import sys
    for r in normalizar(sys.argv[1:] or None):
        if r.get("error") or r.get("omitido"):
            print(f"{r['reporte_id']}: {r.get('error') or r.get('omitido')}")
            continue
        print(f"{r['reporte_id']}: produccion={r['produccion']} existencia={r['existencia']} "
              f"alim_caseta={r['alimento_caseta']} alim_silo={r['alimento_silo']} "
              f"envases={r['envases']} piezas={r['piezas_total']:,}"
              + (f" sin_desglosar={r['piezas_sin_desglosar']:,}" if r["piezas_sin_desglosar"] else "")
              + (f"  SIN PARVADA: {r['sin_parvada']}" if r["sin_parvada"] else ""))
