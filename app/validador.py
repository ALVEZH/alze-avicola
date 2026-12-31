"""
ALZE — motor de validaciones.

Las reglas NO estan cableadas: viven en app.regla_validacion y de ahi salen
su nivel, si estan activas y sus tolerancias. Apagar V6 o cambiar la
tolerancia de V3 es configuracion, no un cambio de codigo.

Cada resultado apunta a la celda sospechosa, no solo a la regla: cuando la
columna de una sección no cuadra, el mensaje dice qué columna y por cuánto.
"""
import os
from datetime import timedelta

import psycopg
from psycopg.rows import dict_row

DSN = os.environ.get("AVICOLA_DB_DSN") or next(
    l.split("=", 1)[1].strip() for l in open("/opt/avicola/.env", encoding="utf-8")
    if l.startswith("AVICOLA_DB_DSN="))

TIPOS = ["blanco", "roto1", "roto2", "manchado", "fragil1", "fragil2", "yema", "b1", "extra"]


ILEGIBLE = "?"          # la misma marca que deja el intérprete

# Los signos que valen «nada» son los del normalizador (lectura.marcas_nada): el mismo objeto,
# no una copia. Con dos listas, el normalizador guardaba una casilla y el validador la
# llamaba ilegible, o al revés (el «=» de la Sección 1, 20-dic-2026).
from normalizador import RAYAS, a_piezas, cargar_marcas_nada, cargar_notacion  # noqa: E402


def _limpia(v):
    v = "" if v is None else str(v).strip()
    return "" if v in RAYAS else v


def _pz(cajas, restos, por_caja):
    """
    Cajas y restos a piezas. Vacío es cero. Lo ilegible («?») o lo que no es
    número da None: no se sabe, y una suma con un None no se puede comprobar.
    Es la cuenta del normalizador, no una copia: hasta el 30-dic-2026 había dos, y
    las dos leían «310+108» como 310 cajas (ver normalizador.MAS_CAJAS_MENOR_QUE).
    """
    return a_piezas(cajas, restos, por_caja)


def _declarado(cajas, restos, por_caja):
    """El TOTAL del papel: None si no lo escribieron; si lo escribieron, sus piezas."""
    if not _limpia(cajas) and not _limpia(restos):
        return None
    return _pz(cajas, restos, por_caja)


def tipos_contra_total(f, por_caja, por_extra):
    """
    Renglón crudo de producción -> (suma de sus tipos, TOTAL escrito) si se pueden comparar; None si no.
    Igual que el normalizador: el TOTAL sólo cuenta si trae sus cajas, y con un tipo ilegible no hay qué comparar
    (esa casilla ya lleva su propia marca de lectura).
    """
    if not _limpia(f.get("total_cajas")):
        return None
    dec = _pz(f.get("total_cajas"), f.get("total_restos"), por_caja)
    piezas = [_pz(f.get(f"{t}_cajas"), f.get(f"{t}_restos"), por_extra if t == "extra" else por_caja)
              for t in TIPOS]
    if dec is None or any(v is None for v in piezas):
        return None
    return sum(piezas), dec


def _num(v):
    if v in (None, ""):
        return None
    try:
        return float(str(v).replace(",", ""))
    except ValueError:
        return None


class Motor:
    def __init__(self, cx):
        self.cx = cx
        cargar_notacion(cx)
        self.reglas = {r["codigo"]: r for r in cx.execute(
            "SELECT * FROM app.regla_validacion WHERE activa ORDER BY orden").fetchall()}
        self.por_caja = int(self._cfg("huevo.piezas_por_caja", 360))
        self.por_extra = int(self._cfg("huevo.piezas_por_caja_extra", 240))
        self.resultados = []

    def _cfg(self, clave, defecto):
        r = self.cx.execute("SELECT COALESCE(valor,valor_default) v FROM app.configuracion "
                            "WHERE clave=%s", (clave,)).fetchone()
        return r["v"] if r and r["v"] is not None else defecto

    def _param(self, codigo, nombre, defecto):
        p = (self.reglas.get(codigo) or {}).get("parametros") or {}
        return p.get(nombre, defecto)

    def anota(self, codigo, nivel, entidad, mensaje, esperado=None, hallado=None,
              bloque=None, fila=None, campo=None):
        """
        esperado = lo que da la cuenta; hallado = lo que dice el papel. El globito de la hoja dice
        «La cuenta da {esperado}; el papel dice {hallado}». V2 y V3 los guardaban al revés hasta el
        21-dic-2026 y el globito decía «la cuenta da 83.58» cuando 83.58 era lo escrito a mano.
        El nivel de la regla manda salvo que el hallazgo sea 'ok'. bloque/fila/campo dicen
        a qué celda de la hoja apunta la duda, para que la pantalla de cotejo la marque ahí
        (F17): fila es la etiqueta del renglón crudo; sin campo, es el renglón; sin fila, el
        bloque; sin bloque, el reporte entero.
        """
        regla = self.reglas.get(codigo)
        if not regla:
            return
        final = nivel if nivel in ("ok", "no_verificable") else regla["nivel"]
        self.resultados.append({
            "regla": codigo, "nivel": final, "entidad": entidad, "mensaje": mensaje,
            "valor_esperado": None if esperado is None else str(esperado),
            "valor_hallado": None if hallado is None else str(hallado),
            "bloque": bloque, "fila_etiqueta": None if fila is None else str(fila),
            "campo": campo})

    # ------------------------------------------------------------------ V1
    def v1_balance_aves(self, rep):
        filas = self.cx.execute("""
            SELECT p.etiqueta_reporte e, f.ex_inicial, f.entradas, f.mortalidad,
                   f.salidas, f.ex_final
            FROM alze.fact_existencia f JOIN alze.parvada p ON p.parvada_id=f.parvada_id
            WHERE f.reporte_id=%s AND f.vigente ORDER BY p.etiqueta_reporte""", (rep,)).fetchall()
        malas = 0
        for f in filas:
            if f["ex_inicial"] is None or f["ex_final"] is None:
                continue
            calc = f["ex_inicial"] + (f["entradas"] or 0) - (f["mortalidad"] or 0) - (f["salidas"] or 0)
            if calc != f["ex_final"]:
                malas += 1
                self.anota("V1", "error", f"caseta {f['e']}",
                           "El balance de aves no cierra", calc, f["ex_final"],
                           bloque="existencia", fila=f["e"])
        if filas and not malas:
            self.anota("V1", "ok", "todas",
                       f"Balance de aves correcto en las {len(filas)} casetas")

    # ------------------------------------------------------------------ V2
    def v2_suma_contra_total(self, rep):
        filas = self.cx.execute("SELECT * FROM alze.raw_produccion WHERE reporte_id=%s",
                                (rep,)).fetchall()
        casetas = [f for f in filas if (f["etiqueta_caseta"] or "").upper() != "TOTAL"]
        totales = [f for f in filas if (f["etiqueta_caseta"] or "").upper() == "TOTAL"]
        if not totales:
            self.anota("V2", "no_verificable", "TOTAL", "El reporte no trae renglón TOTAL")
            return
        tot = totales[0]
        problemas = 0
        for t in TIPOS:
            factor = self.por_extra if t == "extra" else self.por_caja
            if not _limpia(tot[f"{t}_cajas"]) and not _limpia(tot[f"{t}_restos"]):
                continue                       # el papel no declara TOTAL de esa columna
            dec = _declarado(tot[f"{t}_cajas"], tot[f"{t}_restos"], factor)
            piezas = [(c["etiqueta_caseta"] or "?", _pz(c[f"{t}_cajas"], c[f"{t}_restos"], factor))
                      for c in casetas]
            ilegibles = [e for e, v in piezas if v is None]
            if dec is None or ilegibles:
                donde = "el TOTAL" if dec is None else ", ".join(ilegibles)
                self.anota("V2", "no_verificable", f"columna {t}",
                           f"No se puede comprobar la columna «{t}»: hay una celda ilegible "
                           f"(«?») en {donde}. Corrígela contra la foto y se recalcula",
                           bloque="produccion", fila="TOTAL", campo=f"{t}_cajas")
                continue
            suma = sum(v for _, v in piezas)
            if suma != dec:
                problemas += 1
                self.anota("V2", "error", f"columna {t}",
                           f"La suma de las casetas no reproduce el TOTAL de «{t}»", suma, dec,
                           bloque="produccion", fila="TOTAL", campo=f"{t}_cajas")
        # el gran total
        dec_tot = _declarado(tot["total_cajas"], tot["total_restos"], self.por_caja)
        piezas_tot = [_pz(c["total_cajas"], c["total_restos"], self.por_caja) for c in casetas]
        suma_tot = sum(v or 0 for v in piezas_tot)
        if dec_tot is not None and any(v is None for v in piezas_tot):
            self.anota("V2", "no_verificable", "TOTAL piezas",
                       "No se puede comprobar el TOTAL: hay una celda ilegible («?») en la "
                       "columna TOTAL de alguna caseta",
                       bloque="produccion", fila="TOTAL", campo="total_cajas")
        elif dec_tot is not None:
            if suma_tot == dec_tot:
                self.anota("V2", "ok", "TOTAL piezas",
                           f"La suma de las casetas reproduce el TOTAL del papel: "
                           f"{dec_tot:,} piezas", suma_tot, dec_tot)
            else:
                self.anota("V2", "error", "TOTAL piezas",
                           "El TOTAL del papel no coincide con la suma de casetas",
                           suma_tot, dec_tot, bloque="produccion", fila="TOTAL", campo="total_cajas")
        if not problemas:
            self.anota("V2", "ok", "columnas", "Todas las columnas legibles cuadran con su TOTAL")

    # ------------------------------------------------------------------ V3
    def v3_pct_declarado(self, rep):
        tol = float(self._param("V3", "tolerancia_puntos", 0.02))
        filas = self.cx.execute("""
            SELECT p.etiqueta_reporte e, f.pct_prod_declarado d, f.pct_prod_calculado c
            FROM alze.fact_produccion f JOIN alze.parvada p ON p.parvada_id=f.parvada_id
            WHERE f.reporte_id=%s AND f.vigente""", (rep,)).fetchall()
        revisados = malos = 0
        for f in filas:
            if f["d"] is None or f["c"] is None:
                continue
            revisados += 1
            if abs(float(f["d"]) - float(f["c"])) > tol:
                malos += 1
                self.anota("V3", "warn", f"caseta {f['e']}",
                           f"El % escrito a mano no reproduce las piezas leídas "
                           f"(tolerancia {tol})", f["c"], f["d"],
                           bloque="produccion", fila=f["e"], campo="pct_prod")
        if revisados and not malos:
            self.anota("V3", "ok", "todas",
                       f"El % declarado coincide con el calculado en {revisados} caseta(s)")

    # ------------------------------------------------------------------ V4
    def v4_balance_silo(self, rep):
        filas = self.cx.execute("""SELECT silo_id, ex_inicial_kg i, entrada_kg e,
                                          consumo_kg c, ex_final_kg f
                                   FROM alze.fact_alimento_silo
                                   WHERE reporte_id=%s AND vigente""", (rep,)).fetchall()
        for s in filas:
            if s["i"] is None or s["f"] is None:
                continue
            calc = float(s["i"]) + float(s["e"] or 0) - float(s["c"] or 0)
            if abs(calc - float(s["f"])) > 0.01:
                self.anota("V4", "error", f"silo {s['silo_id']}",
                           "El balance del silo no cierra", round(calc, 2), s["f"],
                           bloque="alimento")
            else:
                self.anota("V4", "ok", f"silo {s['silo_id']}",
                           f"{s['i']} + {s['e'] or 0} - {s['c'] or 0} = {s['f']}")

    # ------------------------------------------------------------------ V5
    def v5_casetas_contra_silos(self, rep):
        tol = float(self._param("V5", "tolerancia_kg", 1))
        c = self.cx.execute("""SELECT COALESCE(sum(consumo_kg),0) s
                               FROM alze.fact_alimento_caseta
                               WHERE reporte_id=%s AND vigente""", (rep,)).fetchone()["s"]
        s = self.cx.execute("""SELECT COALESCE(sum(consumo_kg),0) s
                               FROM alze.fact_alimento_silo
                               WHERE reporte_id=%s AND vigente""", (rep,)).fetchone()["s"]
        if not s:
            self.anota("V5", "no_verificable", "alimento",
                       "No hay balance de silo con el cual comparar")
            return
        if abs(float(c) - float(s)) > tol:
            self.anota("V5", "warn", "alimento sección",
                       "El consumo de las casetas difiere de la suma de TODOS los silos",
                       float(s), float(c), bloque="alimento")
        else:
            self.anota("V5", "ok", "alimento sección",
                       f"Consumo de casetas y silos cuadra dentro de {tol} kg")

    # ------------------------------------------------------------------ V6
    def v6_envases(self, rep):
        filas = self.cx.execute("""SELECT tipo_envase t, ex_inicial i, recibido r,
                                          consumo c, ex_final f
                                   FROM alze.fact_envases
                                   WHERE reporte_id=%s AND vigente""", (rep,)).fetchall()
        malos = 0
        for e in filas:
            if e["i"] is None or e["f"] is None:
                continue
            calc = float(e["i"]) + float(e["r"] or 0) - float(e["c"] or 0)
            if abs(calc - float(e["f"])) > 0.001:
                malos += 1
                self.anota("V6", "warn", e["t"], "El balance del envase no cierra",
                           round(calc, 3), e["f"], bloque="envases", fila=e["t"], campo="ex_final")
        if filas and not malos:
            self.anota("V6", "ok", "envases", f"Los {len(filas)} renglones de envase cuadran")

    # ------------------------------------------------------------------ V7
    def v7_arrastre(self, rep):
        r = self.cx.execute("SELECT unidad_id, fecha FROM alze.reporte WHERE reporte_id=%s",
                            (rep,)).fetchone()
        ayer = r["fecha"] - timedelta(days=1)
        previo = self.cx.execute("""SELECT reporte_id FROM alze.reporte
                                    WHERE unidad_id=%s AND fecha=%s""",
                                 (r["unidad_id"], ayer)).fetchone()
        if not previo:
            self.anota("V7", "no_verificable", "todas",
                       f"No hay reporte del {ayer} con el cual comparar el arrastre")
            return
        filas = self.cx.execute("""
            SELECT p.etiqueta_reporte e, hoy.ex_inicial, ayer.ex_final
            FROM alze.fact_existencia hoy
            JOIN alze.parvada p ON p.parvada_id=hoy.parvada_id
            JOIN alze.fact_existencia ayer ON ayer.parvada_id=hoy.parvada_id
                 AND ayer.fecha=%s AND ayer.vigente
            WHERE hoy.reporte_id=%s AND hoy.vigente""", (ayer, rep)).fetchall()
        malas = 0
        for f in filas:
            if f["ex_inicial"] != f["ex_final"]:
                malas += 1
                self.anota("V7", "error", f"caseta {f['e']}",
                           "La existencia inicial de hoy no es la final de ayer",
                           f["ex_final"], f["ex_inicial"],
                           bloque="existencia", fila=f["e"], campo="ex_inicial")
        if filas and not malas:
            self.anota("V7", "ok", "todas",
                       f"El arrastre desde {ayer} empata exacto en las {len(filas)} casetas")

    # ------------------------------------------------------------------ V8
    def v8_edad(self, rep):
        r = self.cx.execute("SELECT unidad_id, fecha FROM alze.reporte WHERE reporte_id=%s",
                            (rep,)).fetchone()
        filas = self.cx.execute("""
            SELECT p.etiqueta_reporte e, hoy.edad_dias_total h, ant.edad_dias_total a,
                   (hoy.fecha - ant.fecha) dias
            FROM alze.fact_existencia hoy
            JOIN alze.parvada p ON p.parvada_id=hoy.parvada_id
            JOIN alze.fact_existencia ant ON ant.parvada_id=hoy.parvada_id
                 AND ant.fecha < hoy.fecha AND ant.vigente
            WHERE hoy.reporte_id=%s AND hoy.vigente
              AND ant.fecha = (SELECT max(fecha) FROM alze.fact_existencia x
                               WHERE x.parvada_id=hoy.parvada_id AND x.fecha<hoy.fecha AND x.vigente)
        """, (rep,)).fetchall()
        if not filas:
            self.anota("V8", "no_verificable", "todas", "No hay un reporte anterior de estas parvadas")
            return
        malas = 0
        for f in filas:
            if f["h"] is None or f["a"] is None:
                continue
            if f["h"] - f["a"] != f["dias"]:
                malas += 1
                self.anota("V8", "error", f"caseta {f['e']}",
                           f"La edad no avanzó los {f['dias']} día(s) transcurridos",
                           f["a"] + f["dias"], f["h"], bloque="existencia", fila=f["e"], campo="edad")
        if not malas:
            self.anota("V8", "ok", "todas",
                       f"La edad avanza exacto en las {len(filas)} casetas")

    # ----------------------------------------------------------------- V8b
    def v8b_nacimiento(self, rep):
        filas = self.cx.execute("""
            SELECT p.etiqueta_reporte e,
                   count(DISTINCT f.fecha - (f.edad_dias_total || ' days')::interval) n
            FROM alze.fact_existencia f JOIN alze.parvada p ON p.parvada_id=f.parvada_id
            WHERE f.parvada_id IN (SELECT parvada_id FROM alze.fact_existencia WHERE reporte_id=%s)
              AND f.vigente AND f.edad_dias_total IS NOT NULL
            GROUP BY p.etiqueta_reporte HAVING count(*) > 1""", (rep,)).fetchall()
        malas = [f for f in filas if f["n"] > 1]
        for f in malas:
            self.anota("V8b", "warn", f"caseta {f['e']}",
                       "La fecha de nacimiento derivada cambia entre reportes", 1, f["n"],
                       bloque="existencia", fila=f["e"], campo="edad")
        if filas and not malas:
            self.anota("V8b", "ok", "todas",
                       "La fecha de nacimiento derivada es la misma desde todos los reportes")

    # ------------------------------------------------------------------ V9
    def v9_capacidad(self, rep):
        filas = self.cx.execute("""
            SELECT c.caseta_id, c.capacidad_aves cap, sum(f.ex_final) aves,
                   string_agg(DISTINCT p.etiqueta_reporte, ',') etiquetas
            FROM alze.fact_existencia f
            JOIN alze.parvada p ON p.parvada_id=f.parvada_id
            JOIN alze.dim_caseta c ON c.caseta_id=p.caseta_id
            WHERE f.reporte_id=%s AND f.vigente
            GROUP BY c.caseta_id, c.capacidad_aves""", (rep,)).fetchall()
        malas = 0
        for f in filas:
            if f["aves"] and f["aves"] > f["cap"]:
                malas += 1
                for et in (f["etiquetas"] or "").split(","):
                    self.anota("V9", "warn", f["caseta_id"],
                               "Hay más aves que la capacidad registrada de la caseta física",
                               f["cap"], f["aves"], bloque="existencia", fila=et, campo="ex_final")
        if filas and not malas:
            self.anota("V9", "ok", "todas", "Ninguna caseta excede su capacidad")

    # ----------------------------------------------------------- V10 y V11
    def v10_v11_coherencia(self, rep):
        mal10 = self.cx.execute("""SELECT count(*) n FROM alze.fact_existencia
                                   WHERE reporte_id=%s AND vigente
                                     AND ex_inicial=0 AND pct_mortalidad IS NOT NULL""",
                                (rep,)).fetchone()["n"]
        self.anota("V10", "error" if mal10 else "ok", "todas",
                   "Hay % de mortalidad calculado sobre cero aves" if mal10
                   else "Sin división por cero en el % de mortalidad", 0, mal10,
                   bloque="existencia")
        absurdo = self.cx.execute("""SELECT count(*) n FROM alze.fact_existencia
                                     WHERE reporte_id=%s AND vigente AND pct_mortalidad > 100""",
                                  (rep,)).fetchone()["n"]
        if absurdo:
            self.anota("V10", "error", "todas",
                       "Hay % de mortalidad mayor a 100: revisar la transcripción", "<=100", absurdo,
                       bloque="existencia")
        mal11 = self.cx.execute("""SELECT count(*) n FROM alze.fact_existencia
                                   WHERE reporte_id=%s AND vigente AND ex_final < 0""",
                                (rep,)).fetchone()["n"]
        self.anota("V11", "error" if mal11 else "ok", "todas",
                   "Hay existencia final negativa" if mal11
                   else "Ninguna existencia final es negativa", 0, mal11, bloque="existencia")

    # ----------------------------------------------------------------- V13
    def v13_cajas_verosimiles(self, rep):
        """
        Una caseta no trae en un tipo más cajas que el tope ni restos de más de una caja
        sin la forma «a+b». La hoja 26-11-04-S01 (foto borrosa, TOTAL ilegible) metió los
        restos en la columna de cajas y dio 2.2 millones de piezas en un día: ninguna
        regla lo vio porque todas comparan contra el papel, y el papel no traía TOTAL.
        """
        # El tope de cualquier tipo es físico: una caseta no pone más piezas que aves tiene
        # (con holgura_aves_pct). Sin aves conocidas, cajas_max_tipo para los tipos chicos y
        # cinco veces eso para el bueno y el TOTAL. Un tope fijo acusaba a S09 y S11 (220 cajas
        # de bueno, 70 de B1, legítimas con 107 mil aves; medido el 13-nov-2026).
        # Los restos sólo son error si pasan de restos_max_cajas cajas sin la forma «a+b»:
        # S11 escribe 500 piezas sueltas de bueno a diario y eso es real.
        from normalizador import etiqueta_caseta
        tope_chico = int(self._param("V13", "cajas_max_tipo", 60))
        holgura = 1 + float(self._param("V13", "holgura_aves_pct", 10)) / 100
        restos_max = float(self._param("V13", "restos_max_cajas", 3))
        filas = self.cx.execute("SELECT * FROM alze.raw_produccion WHERE reporte_id=%s",
                                (rep,)).fetchall()
        aves = {}
        for e in self.cx.execute("SELECT etiqueta_caseta, ex_inicial, ex_final FROM alze.raw_existencia "
                                 "WHERE reporte_id=%s", (rep,)).fetchall():
            try:
                k = etiqueta_caseta(e["etiqueta_caseta"] or "")
                # una etiqueta repetida (S10 trae dos «4») se queda con la caseta más grande
                aves[k] = max(aves.get(k, 0), float(_limpia(e["ex_inicial"]) or 0),
                              float(_limpia(e["ex_final"]) or 0))
            except ValueError:
                continue
        aves = {k: v for k, v in aves.items() if v}
        casetas = [f for f in filas if (f["etiqueta_caseta"] or "").upper() != "TOTAL"]
        malas = 0
        for f in casetas:
            # Si el renglón de existencia no trae etiqueta (pasa en S09 y S11), vale la caseta
            # más grande de la hoja: sigue siendo un tope físico, sólo más holgado.
            n_aves = aves.get(etiqueta_caseta(f["etiqueta_caseta"] or "")) or max(aves.values(), default=None)
            for t in TIPOS + ["total"]:
                factor = self.por_extra if t == "extra" else self.por_caja
                if n_aves:
                    tope = int(n_aves * holgura / factor) + 1
                elif not aves:
                    tope = tope_chico * 5          # la hoja no trae existencia legible: holgado
                else:
                    tope = tope_chico * 5 if t in ("blanco", "total") else tope_chico
                c, r = _limpia(f[f"{t}_cajas"]), _limpia(f[f"{t}_restos"])
                try:
                    if c and c != ILEGIBLE and float(c) > tope:
                        malas += 1
                        self.anota("V13", "error", f"caseta {f['etiqueta_caseta']} · {t}_cajas",
                                   f"{c} cajas de «{t}» no es verosímil (tope {tope}): parece el "
                                   f"resto metido en la columna de cajas. Corrígelo contra la foto",
                                   tope, c, bloque="produccion", fila=f["etiqueta_caseta"],
                                   campo=f"{t}_cajas")
                    if r and r != ILEGIBLE and "+" not in r and float(r) >= factor * restos_max:
                        malas += 1
                        self.anota("V13", "error", f"caseta {f['etiqueta_caseta']} · {t}_restos",
                                   f"{r} restos de «{t}» son más de {restos_max:g} cajas: o es «a+b» "
                                   f"o está mal leído. Corrígelo contra la foto", int(factor * restos_max), r,
                                   bloque="produccion", fila=f["etiqueta_caseta"], campo=f"{t}_restos")
                except ValueError:
                    continue
        if casetas and not malas:
            self.anota("V13", "ok", "todas", "Cajas y restos verosímiles en todas las casetas")

    # ------------------------------------------------------------------ V14
    def v14_tipos_contra_total(self, rep):
        """
        Cada caseta: la suma de sus tipos contra el TOTAL que escribió la granja en ese renglón.

        Hasta el 30-dic-2026 nadie lo revisaba por caseta: V2 compara cada columna contra el renglón TOTAL y R4 mira
        el día entero, así que una caseta cuyo TOTAL no era la suma de sus tipos pasaba sin marca. Ese día, contra el
        Excel de Control de Producción (107 hojas, 645 casetas, lector claude-opus-5-6), donde no cuadraban y todo se
        había leído, el Excel coincidió con la suma 35 veces y con el TOTAL escrito 4.

        La marca acompaña a la suma: sale sólo en las hojas donde la producción cuenta la suma en vez del TOTAL que
        escribió la granja (normalizador.regla_de_la_hoja), para que una persona lo vea en la foto. Donde cuenta el
        TOTAL escrito no se marca: la diferencia ya queda como «sin desglosar», como siempre, y marcar las 181 hojas
        guardadas que no cuadran por 2 o 6 piezas (300 marcas, medido en el ensayo del 31-dic-2026) les habría
        detenido la firma por una duda que el TOTAL ya resuelve.
        """
        from normalizador import REGLA_SUMA, regla_de_la_hoja, totales_corregidos
        if regla_de_la_hoja(self.cx, rep) != REGLA_SUMA:
            return
        cuenta = "la suma de los tipos"
        filas = self.cx.execute("SELECT * FROM alze.raw_produccion WHERE reporte_id=%s ORDER BY fila",
                                (rep,)).fetchall()
        casetas = [f for f in filas if (f["etiqueta_caseta"] or "").strip().upper() not in ("", "TOTAL")]
        # Un TOTAL que corrigió una persona (a mano o con el Excel de Control de Producción) ya no es lo que escribió
        # la granja, y es el que cuenta: alguien ya miró esa caseta. No se le vuelve a marcar.
        corregidos = totales_corregidos(self.cx, rep)
        comparadas = malas = 0
        for f in casetas:
            if f["fila"] in corregidos:
                continue
            par = tipos_contra_total(f, self.por_caja, self.por_extra)
            if par is None:
                continue
            comparadas += 1
            suma, dec = par
            if suma != dec:
                malas += 1
                self.anota("V14", "error", f"caseta {f['etiqueta_caseta']}",
                           f"Los tipos de esta caseta suman {suma:,} piezas y su TOTAL escrito dice {dec:,}. "
                           f"Para la producción cuenta {cuenta}. Mira la foto: si una casilla se leyó mal, "
                           f"corrígela; si así lo escribió la granja, cierra la marca con esa causa",
                           suma, dec, bloque="produccion", fila=f["etiqueta_caseta"], campo="total_cajas")
        if comparadas and not malas:
            self.anota("V14", "ok", "todas",
                       f"En las {comparadas} casetas que se pueden comparar, los tipos suman su TOTAL")

    # ------------------------------------------------------------------ R4
    def r4_bloque_derecho(self, rep):
        f = self.cx.execute("""
            SELECT count(*) n,
                   count(*) FILTER (WHERE b1_piezas IS NULL AND extra_piezas IS NULL
                                      AND yema_piezas IS NULL) ilegibles,
                   count(*) FILTER (WHERE b1_piezas IS NULL OR extra_piezas IS NULL
                                      OR yema_piezas IS NULL) alguno_ilegible,
                   COALESCE(sum(piezas_total),0) total
            FROM alze.fact_produccion WHERE reporte_id=%s AND vigente""", (rep,)).fetchone()
        if not f["n"]:
            return
        comp = self.cx.execute("""
            SELECT COALESCE(sum(COALESCE(bueno_piezas,0)+COALESCE(b1_piezas,0)
                   +COALESCE(extra_piezas,0)+COALESCE(roto1_piezas,0)+COALESCE(roto2_piezas,0)
                   +COALESCE(manchado_piezas,0)+COALESCE(fragil1_piezas,0)
                   +COALESCE(fragil2_piezas,0)+COALESCE(yema_piezas,0)),0) s
            FROM alze.fact_produccion WHERE reporte_id=%s AND vigente""", (rep,)).fetchone()["s"]
        falta = int(f["total"]) - int(comp)
        if f["ilegibles"] == f["n"]:
            pct = falta / f["total"] * 100 if f["total"] else 0
            self.anota("R4", "warn", "YEMA · B1 · EXTRA",
                       f"El bloque derecho no se pudo leer en ninguna caseta. "
                       f"Quedan {falta:,} piezas sin desglosar ({pct:.1f}% del día), "
                       f"y el B1 es huevo de primera", 0, falta, bloque="produccion")
        elif falta > 0 and f["alguno_ilegible"]:
            self.anota("R4", "warn", "YEMA · B1 · EXTRA",
                       f"Bloque derecho parcialmente ilegible: {falta:,} piezas sin desglosar",
                       0, falta, bloque="produccion")
        elif falta > 0:
            # Desde F11 una columna vacía es cero: si aun así el TOTAL trae más que la
            # suma de las columnas, no es ilegibilidad, es que el papel no cuadra.
            self.anota("R4", "warn", "YEMA · B1 · EXTRA",
                       f"El TOTAL del papel trae {falta:,} piezas más que la suma de sus "
                       f"columnas: quedan sin desglosar", 0, falta, bloque="produccion")
        else:
            self.anota("R4", "ok", "YEMA · B1 · EXTRA",
                       "El bloque derecho se leyó completo")


ORDEN = [("V1", "v1_balance_aves"), ("V2", "v2_suma_contra_total"), ("V3", "v3_pct_declarado"),
         ("V4", "v4_balance_silo"), ("V5", "v5_casetas_contra_silos"), ("V6", "v6_envases"),
         ("V7", "v7_arrastre"), ("V8", "v8_edad"), ("V8b", "v8b_nacimiento"),
         ("V9", "v9_capacidad"), ("V10", "v10_v11_coherencia"), ("V13", "v13_cajas_verosimiles"),
         ("V14", "v14_tipos_contra_total"), ("R4", "r4_bloque_derecho")]


def validar(reportes=None):
    with psycopg.connect(DSN, row_factory=dict_row, autocommit=True) as cx:
        if reportes is None:
            reportes = [r["reporte_id"] for r in cx.execute(
                "SELECT reporte_id FROM alze.reporte ORDER BY fecha, unidad_id").fetchall()]
        salida = []
        for rep in reportes:
            est = cx.execute("SELECT estado FROM alze.reporte WHERE reporte_id=%s", (rep,)).fetchone()
            if est and est["estado"] == "validado":
                # Lo firmado no cambia solo (W44, plan de alertas fase 2): ni sus cifras ni sus marcas. Si hay que
                # cambiarlo se reabre, y al reabrir se vuelve a validar.
                salida.append({"reporte_id": rep, "ok": 0, "warn": 0, "error": 0, "no_verificable": 0,
                               "total": 0, "omitido": "firmada"})
                continue
            m = Motor(cx)
            for codigo, metodo in ORDEN:
                if codigo not in m.reglas:
                    continue          # regla desactivada desde la configuracion
                try:
                    getattr(m, metodo)(rep)
                except Exception as exc:
                    m.anota(codigo, "error", "motor",
                            f"La regla falló al ejecutarse: {str(exc)[:120]}")
            # V12 lo levanta el normalizador, R5 la doble lectura y CC el cotejo a ciegas; aqui solo se
            # conservan. Borrar R5 aqui escondia las celdas en duda en cuanto la
            # lectura se normalizaba (pasó con la hoja 26-10-18-S09: 19 marcas, 0 en pantalla).
            cx.execute("""DELETE FROM alze.validacion
                          WHERE reporte_id=%s AND NOT resuelta
                            AND regla NOT IN ('V12','R5','CC')""", (rep,))
            for r in m.resultados:
                # Una marca que alguien ya cerró con su causa no se vuelve a abrir si el hallazgo es EL MISMO
                # (misma regla, mismo lugar, mismas cifras). Si las cifras cambiaron, sí: es otro hallazgo. Antes
                # cada recálculo la volvía a abrir y la causa elegida se perdía de vista (plan de alertas, fase 2).
                cx.execute("""INSERT INTO alze.validacion
                    (reporte_id,regla,nivel,entidad,mensaje,valor_esperado,valor_hallado,
                     bloque,fila_etiqueta,campo)
                    SELECT %s,%s,%s,%s,%s,%s,%s,%s,%s,%s
                    WHERE NOT EXISTS (SELECT 1 FROM alze.validacion v
                        WHERE v.reporte_id=%s AND v.resuelta AND v.regla=%s
                          AND v.bloque IS NOT DISTINCT FROM %s AND v.fila_etiqueta IS NOT DISTINCT FROM %s
                          AND v.campo IS NOT DISTINCT FROM %s
                          AND v.valor_esperado IS NOT DISTINCT FROM %s AND v.valor_hallado IS NOT DISTINCT FROM %s)""",
                    (rep, r["regla"], r["nivel"], r["entidad"], r["mensaje"],
                     r["valor_esperado"], r["valor_hallado"],
                     r["bloque"], r["fila_etiqueta"], r["campo"],
                     rep, r["regla"], r["bloque"], r["fila_etiqueta"], r["campo"],
                     r["valor_esperado"], r["valor_hallado"]))
            conteo = {n: sum(1 for x in m.resultados if x["nivel"] == n)
                      for n in ("ok", "warn", "error", "no_verificable")}
            salida.append({"reporte_id": rep, **conteo, "total": len(m.resultados)})
        return salida


if __name__ == "__main__":
    import sys
    for r in validar(sys.argv[1:] or None):
        print(f"{r['reporte_id']}: ok={r['ok']} avisos={r['warn']} errores={r['error']} "
              f"no_verificables={r['no_verificable']}")
