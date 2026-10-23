"""
Corrige la carga:
  A. Completa dim_caseta mostrando el error real de cada fila rechazada
  B. parvada.raza admite NULL -> semaforo 'sin_referencia' (regla D8 del proyecto)
  C. caseta_id se resuelve contra el CATALOGO, no partiendo el parvada_id
  D. validacion.nivel admite 'no_verificable'
  E. raw_alimento gana la columna es_silo
Se ejecuta DENTRO de la VM.
"""
import csv
import os
import psycopg

BASE = "/opt/avicola/carga"
DSN = next(l.split("=", 1)[1].strip() for l in open("/opt/avicola/.env", encoding="utf-8")
           if l.startswith("AVICOLA_DB_DSN="))


def leer(nombre):
    ruta = os.path.join(BASE, nombre)
    if not os.path.exists(ruta):
        return []
    with open(ruta, encoding="utf-8-sig", newline="") as fh:
        return [{k: (v.strip() if v else None) or None for k, v in f.items()}
                for f in csv.DictReader(fh)]


def log(m):
    print(m, flush=True)


with psycopg.connect(DSN, autocommit=True) as cx:

    # ---------------------------------------------------------------- A
    log("A. dim_caseta")
    filas = leer("dim_caseta.csv")
    ya = {r[0] for r in cx.execute("SELECT caseta_id FROM alze.dim_caseta").fetchall()}
    log(f"   en la base: {len(ya)} de {len(filas)} del CSV")
    nuevas, errores = 0, []
    for f in filas:
        if f["caseta_id"] in ya:
            continue
        try:
            cx.execute(
                "INSERT INTO alze.dim_caseta (caseta_id,unidad_id,caseta,capacidad_aves) "
                "VALUES (%s,%s,%s,%s)",
                (f["caseta_id"], f["unidad_id"], f["caseta"], f["capacidad_aves"]))
            nuevas += 1
        except Exception as exc:
            errores.append(f"{f['caseta_id']}: {str(exc).splitlines()[0][:110]}")
    log(f"   insertadas ahora: {nuevas}")
    for e in errores[:5]:
        log(f"   ! {e}")
    total = cx.execute("SELECT count(*) FROM alze.dim_caseta").fetchone()[0]
    log(f"   TOTAL dim_caseta: {total}")

    # ---------------------------------------------------------------- B, D, E
    log("\nB/D/E. Ajustes de esquema")
    ajustes = [
        ("parvada.raza admite NULL (sin_referencia)",
         "ALTER TABLE alze.parvada ALTER COLUMN raza DROP NOT NULL"),
        ("comentario de raza",
         "COMMENT ON COLUMN alze.parvada.raza IS "
         "'NULL = sin_referencia. Nunca se asume la raza mayoritaria (regla D8)'"),
        ("validacion.nivel admite no_verificable",
         "ALTER TABLE alze.validacion DROP CONSTRAINT IF EXISTS validacion_nivel_check"),
        ("nuevo check de nivel",
         "ALTER TABLE alze.validacion ADD CONSTRAINT validacion_nivel_check "
         "CHECK (nivel IN ('ok','warn','error','no_verificable'))"),
        ("raw_alimento.es_silo",
         "ALTER TABLE alze.raw_alimento ADD COLUMN IF NOT EXISTS es_silo TEXT"),
    ]
    for desc, sql in ajustes:
        try:
            cx.execute(sql)
            log(f"   ok  {desc}")
        except Exception as exc:
            log(f"   !   {desc}: {str(exc).splitlines()[0][:100]}")

    # ---------------------------------------------------------------- C
    log("\nC. Parvadas — caseta_id resuelto contra el catalogo")
    catalogo = {(u, c): cid for cid, u, c in cx.execute(
        "SELECT caseta_id, unidad_id, caseta FROM alze.dim_caseta").fetchall()}

    filas = leer("parvada.csv")
    ya = {r[0] for r in cx.execute("SELECT parvada_id FROM alze.parvada").fetchall()}
    ok, sin_caseta, otros = 0, [], []

    for f in filas:
        pid = f.get("parvada_id")
        if not pid or pid in ya:
            continue
        unidad = f.get("unidad")
        etiqueta = f.get("caseta") or ""
        base = etiqueta.split(".")[0]          # el decimal es de la parvada
        caseta_id = catalogo.get((unidad, base))
        if not caseta_id:
            sin_caseta.append(f"{pid}  (unidad {unidad}, caseta {etiqueta})")
            continue
        try:
            cx.execute("""
                INSERT INTO alze.parvada
                  (parvada_id, caseta_id, etiqueta_reporte, raza, fecha_nacimiento,
                   fecha_ingreso, aves_alojadas, estado, edad_ref, fecha_edad_ref,
                   aves_existencia_ref, origen, estado_dato, observaciones)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                ON CONFLICT (parvada_id) DO NOTHING""",
                (pid, caseta_id, etiqueta, f.get("raza"), f.get("fecha_nacimiento"),
                 f.get("fecha_ingreso"), f.get("aves_alojadas"),
                 f.get("estado") or "postura", f.get("edad_ref"), f.get("fecha_edad_ref"),
                 f.get("aves_existencia_ref"), f.get("origen"),
                 f.get("estado_dato"), f.get("observaciones")))
            ok += 1
        except Exception as exc:
            otros.append(f"{pid}: {str(exc).splitlines()[0][:110]}")

    log(f"   insertadas ahora: {ok}")
    if otros:
        for o in otros[:5]:
            log(f"   ! {o}")
    if sin_caseta:
        log(f"\n   ATENCION — {len(sin_caseta)} parvadas apuntan a casetas que el catalogo NO tiene:")
        for s in sin_caseta:
            log(f"     {s}")
        log("     Esto es evidencia directa del pendiente P-22 (capacidades de S05/S06/S08).")
        log("     No se inventa capacidad: quedan fuera hasta que Control de Produccion dictamine.")

    tot_p = cx.execute("SELECT count(*) FROM alze.parvada").fetchone()[0]
    sin_raza = cx.execute("SELECT count(*) FROM alze.parvada WHERE raza IS NULL").fetchone()[0]
    log(f"\n   TOTAL parvada: {tot_p}   (sin raza -> sin_referencia: {sin_raza})")

    # ---------------------------------------------------------------- validacion
    log("\nD2. Validaciones faltantes")
    vals = leer("validacion.csv")
    hay = cx.execute("SELECT count(*) FROM alze.validacion").fetchone()[0]
    if hay < len(vals):
        cx.execute("TRUNCATE alze.validacion")
        n = 0
        for v in vals:
            res = str(v.get("resuelta") or "").upper() in ("TRUE", "1", "SI", "T")
            try:
                cx.execute("""INSERT INTO alze.validacion
                    (reporte_id,regla,nivel,entidad,mensaje,valor_esperado,valor_hallado,resuelta)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""",
                    (v.get("reporte_id"), v.get("regla"), v.get("nivel"), v.get("entidad"),
                     v.get("mensaje"), v.get("valor_esperado"), v.get("valor_hallado"), res))
                n += 1
            except Exception as exc:
                log(f"   ! {str(exc).splitlines()[0][:110]}")
        log(f"   recargadas: {n} de {len(vals)}")
    else:
        log(f"   ya estaban completas ({hay})")

    # ---------------------------------------------------------------- raw_alimento es_silo
    log("\nE2. Columna es_silo en raw_alimento")
    ra = leer("raw_alimento.csv")
    if ra and "es_silo" in ra[0]:
        n = 0
        for f in ra:
            if f.get("es_silo"):
                cx.execute("UPDATE alze.raw_alimento SET es_silo=%s "
                           "WHERE reporte_id=%s AND fila=%s",
                           (f["es_silo"], f["reporte_id"], f["fila"]))
                n += cx.rowcount
        log(f"   marcadas {n} filas con es_silo")

    # ---------------------------------------------------------------- Resumen
    log("\n" + "=" * 62)
    log("ESTADO FINAL DE LA BASE")
    log("=" * 62)
    for t, n in cx.execute("""
            SELECT c.relname, (SELECT count(*) FROM alze.dim_unidad WHERE FALSE)
            FROM pg_class c WHERE FALSE""").fetchall():
        pass
    tablas = [r[0] for r in cx.execute(
        "SELECT table_name FROM information_schema.tables "
        "WHERE table_schema='alze' AND table_type='BASE TABLE' ORDER BY table_name").fetchall()]
    for t in tablas:
        n = cx.execute(f"SELECT count(*) FROM alze.{t}").fetchone()[0]
        if n:
            log(f"  {t:26s} {n:6d}")
    vacias = [t for t in tablas
              if cx.execute(f"SELECT count(*) FROM alze.{t}").fetchone()[0] == 0]
    log(f"\n  Tablas con datos: {len(tablas) - len(vacias)} de {len(tablas)}")
    log(f"  Vacias (esperan datos): {', '.join(vacias)}")
