import csv, psycopg
DSN = next(l.split("=",1)[1].strip() for l in open("/opt/avicola/.env",encoding="utf-8")
           if l.startswith("AVICOLA_DB_DSN="))
with psycopg.connect(DSN, autocommit=True) as cx:
    # 1) La columna no admitia ni el 100% de mortalidad, que es un caso real.
    cx.execute("ALTER TABLE alze.fact_existencia ALTER COLUMN pct_mortalidad TYPE NUMERIC(9,4)")
    cx.execute("COMMENT ON COLUMN alze.fact_existencia.pct_mortalidad IS "
               "'NUMERIC(9,4): el 100% es un valor real posible, y una transcripcion mala "
               "puede dar mas. Se guarda y la regla V10 lo marca, en vez de tronar la carga'")
    print("pct_mortalidad ampliada a NUMERIC(9,4)")

    # 2) Restaurar la capa cruda desde el archivo original
    filas = list(csv.DictReader(open("/opt/avicola/carga/raw_existencia.csv", encoding="utf-8-sig")))
    n = 0
    for f in filas:
        cx.execute("""UPDATE alze.raw_existencia SET edad=%s, ex_inicial=%s, entradas=%s,
                      mortalidad=%s, salidas=%s, ex_final=%s, pct_mor=%s
                      WHERE reporte_id=%s AND fila=%s""",
                   (f.get("edad") or None, f.get("ex_inicial") or None, f.get("entradas") or None,
                    f.get("mortalidad") or None, f.get("salidas") or None,
                    f.get("ex_final") or None, f.get("pct_mor") or None,
                    f["reporte_id"], int(f["fila"])))
        n += 1
    print(f"capa cruda restaurada desde el archivo original: {n} renglones")
