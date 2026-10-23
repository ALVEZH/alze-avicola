import csv, psycopg
DSN = next(l.split("=",1)[1].strip() for l in open("/opt/avicola/.env",encoding="utf-8")
           if l.startswith("AVICOLA_DB_DSN="))
with psycopg.connect(DSN, autocommit=True) as cx:
    tipo = cx.execute("""SELECT format_type(atttypid,atttypmod) FROM pg_attribute
                         WHERE attrelid='alze.fact_existencia'::regclass
                           AND attname='pct_mortalidad'""").fetchone()[0]
    print("tipo actual:", tipo)
    if "9,4" not in tipo:
        # Las vistas dependen de la columna: se guardan, se sueltan y se recrean.
        defs = {}
        for v in ("v_parvada_dia_oficial", "v_parvada_dia"):
            d = cx.execute("SELECT pg_get_viewdef(%s::regclass, true)", (f"alze.{v}",)).fetchone()
            if d:
                defs[v] = d[0]
        for v in ("v_parvada_dia_oficial", "v_parvada_dia"):
            cx.execute(f"DROP VIEW IF EXISTS alze.{v}")
        cx.execute("ALTER TABLE alze.fact_existencia ALTER COLUMN pct_mortalidad TYPE NUMERIC(9,4)")
        for v in ("v_parvada_dia", "v_parvada_dia_oficial"):
            if v in defs:
                cx.execute(f"CREATE VIEW alze.{v} AS {defs[v]}")
        cx.execute("COMMENT ON COLUMN alze.fact_existencia.pct_mortalidad IS "
                   "'NUMERIC(9,4): el 100% es un valor real posible y una transcripcion mala "
                   "puede dar mas. Se guarda y V10 lo marca, en vez de tronar la carga'")
        print("pct_mortalidad ampliada a NUMERIC(9,4); vistas recreadas:", list(defs))
    nuevo = cx.execute("""SELECT format_type(atttypid,atttypmod) FROM pg_attribute
                          WHERE attrelid='alze.fact_existencia'::regclass
                            AND attname='pct_mortalidad'""").fetchone()[0]
    print("tipo final:", nuevo)

    filas = list(csv.DictReader(open("/opt/avicola/carga/raw_existencia.csv", encoding="utf-8-sig")))
    for f in filas:
        cx.execute("""UPDATE alze.raw_existencia SET edad=%s, ex_inicial=%s, entradas=%s,
                      mortalidad=%s, salidas=%s, ex_final=%s, pct_mor=%s
                      WHERE reporte_id=%s AND fila=%s""",
                   (f.get("edad") or None, f.get("ex_inicial") or None, f.get("entradas") or None,
                    f.get("mortalidad") or None, f.get("salidas") or None,
                    f.get("ex_final") or None, f.get("pct_mor") or None,
                    f["reporte_id"], int(f["fila"])))
    print(f"capa cruda restaurada: {len(filas)} renglones")
    for v in ("v_parvada_dia", "v_parvada_dia_oficial"):
        n = cx.execute(f"SELECT count(*) FROM alze.{v}").fetchone()[0]
        print(f"  {v}: {n} filas")
