import csv, os, psycopg
BASE = "/opt/avicola/carga"
DSN = next(l.split("=",1)[1].strip() for l in open("/opt/avicola/.env",encoding="utf-8")
           if l.startswith("AVICOLA_DB_DSN="))
def leer(n):
    with open(os.path.join(BASE,n),encoding="utf-8-sig",newline="") as fh:
        return [{k:(v.strip() if v else None) or None for k,v in f.items()}
                for f in csv.DictReader(fh)]
def log(m): print(m, flush=True)

with psycopg.connect(DSN, autocommit=True) as cx:
    log("1. Dominio de parvada.estado -> agrega 'vacia' y 'por_confirmar'")
    cx.execute("ALTER TABLE alze.parvada DROP CONSTRAINT IF EXISTS parvada_estado_check")
    cx.execute("""ALTER TABLE alze.parvada ADD CONSTRAINT parvada_estado_check
                  CHECK (estado IN ('crianza','desarrollo','postura','desechada',
                                    'vacia','por_confirmar'))""")
    log("   ok")

    log("\n2. Parvadas restantes")
    cat = {(u,c):cid for cid,u,c in cx.execute(
        "SELECT caseta_id,unidad_id,caseta FROM alze.dim_caseta").fetchall()}
    ya = {r[0] for r in cx.execute("SELECT parvada_id FROM alze.parvada").fetchall()}
    ok, sin_cas, err = 0, [], []
    for f in leer("parvada.csv"):
        pid = f.get("parvada_id")
        if not pid or pid in ya: continue
        cid = cat.get((f.get("unidad"), (f.get("caseta") or "").split(".")[0]))
        if not cid:
            sin_cas.append(f"{pid} (unidad {f.get('unidad')}, caseta {f.get('caseta')})"); continue
        try:
            cx.execute("""INSERT INTO alze.parvada (parvada_id,caseta_id,etiqueta_reporte,raza,
                fecha_nacimiento,fecha_ingreso,aves_alojadas,estado,edad_ref,fecha_edad_ref,
                aves_existencia_ref,origen,estado_dato,observaciones)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                (pid,cid,f.get("caseta"),f.get("raza"),f.get("fecha_nacimiento"),
                 f.get("fecha_ingreso"),f.get("aves_alojadas"),f.get("estado"),
                 f.get("edad_ref"),f.get("fecha_edad_ref"),f.get("aves_existencia_ref"),
                 f.get("origen"),f.get("estado_dato"),f.get("observaciones")))
            ok += 1
        except Exception as exc:
            err.append(f"{pid}: {str(exc).splitlines()[0][:100]}")
    log(f"   insertadas: {ok}")
    for e in err[:6]: log(f"   ! {e}")

    log("\n3. es_silo en raw_alimento")
    n = 0
    with cx.cursor() as cur:
        for f in leer("raw_alimento.csv"):
            if f.get("es_silo"):
                cur.execute("UPDATE alze.raw_alimento SET es_silo=%s WHERE reporte_id=%s AND fila=%s",
                            (f["es_silo"], f["reporte_id"], f["fila"]))
                n += cur.rowcount
    log(f"   filas marcadas como silo: {n}")

    log("\n" + "="*64)
    log("ESTADO FINAL")
    log("="*64)
    tablas = [r[0] for r in cx.execute("SELECT table_name FROM information_schema.tables "
        "WHERE table_schema='alze' AND table_type='BASE TABLE' ORDER BY 1").fetchall()]
    con, sin = [], []
    for t in tablas:
        c = cx.execute(f"SELECT count(*) FROM alze.{t}").fetchone()[0]
        (con if c else sin).append((t,c))
    for t,c in con: log(f"  {t:26s} {c:6d}")
    log(f"\n  Con datos: {len(con)}/{len(tablas)} tablas")
    log(f"  Vacias:    {', '.join(t for t,_ in sin)}")

    log("\n" + "="*64)
    log("CALIDAD DEL CENSO DE PARVADAS")
    log("="*64)
    for etiqueta, sql in [
        ("total", "SELECT count(*) FROM alze.parvada"),
        ("sin raza (-> sin_referencia)", "SELECT count(*) FROM alze.parvada WHERE raza IS NULL"),
        ("sin fecha_ingreso (P-01b)", "SELECT count(*) FROM alze.parvada WHERE fecha_ingreso IS NULL"),
        ("sin aves_alojadas (P-01b)", "SELECT count(*) FROM alze.parvada WHERE aves_alojadas IS NULL"),
        ("en postura", "SELECT count(*) FROM alze.parvada WHERE estado='postura'"),
    ]:
        log(f"  {etiqueta:32s} {cx.execute(sql).fetchone()[0]:4d}")
    if sin_cas:
        log(f"\n  FUERA por caseta inexistente en catalogo (P-22): {len(sin_cas)}")
        for s in sin_cas: log(f"    {s}")
