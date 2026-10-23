"""
Carga en dbavicola el esquema alze y los datos que ya existen en CSV.
Se ejecuta DENTRO de la VM. Idempotente: se puede volver a correr.
"""
import csv
import os
import sys
import psycopg

BASE = "/opt/avicola/carga"
DSN = None
for linea in open("/opt/avicola/.env", encoding="utf-8"):
    if linea.startswith("AVICOLA_DB_DSN="):
        DSN = linea.split("=", 1)[1].strip()
assert DSN, "No se encontro AVICOLA_DB_DSN"


def log(msg):
    print(msg, flush=True)


def leer(nombre):
    ruta = os.path.join(BASE, nombre)
    if not os.path.exists(ruta):
        return []
    with open(ruta, encoding="utf-8-sig", newline="") as fh:
        return [{k: (v.strip() if v else None) or None for k, v in fila.items()}
                for fila in csv.DictReader(fh)]


def columnas_de(cx, tabla):
    q = ("SELECT column_name FROM information_schema.columns "
         "WHERE table_schema='alze' AND table_name=%s "
         "AND is_generated='NEVER'")
    return {r[0] for r in cx.execute(q, (tabla,)).fetchall()}


def insertar(cx, tabla, filas, pk, mapear=None):
    """Inserta solo las columnas que existen en la tabla. ON CONFLICT DO NOTHING."""
    if not filas:
        log(f"  {tabla:24s} sin datos de origen")
        return 0
    cols_tabla = columnas_de(cx, tabla)
    listas = [mapear(f) if mapear else f for f in filas]
    listas = [f for f in listas if f is not None]
    if not listas:
        log(f"  {tabla:24s} 0 filas tras el mapeo")
        return 0
    cols = [c for c in listas[0].keys() if c in cols_tabla]
    faltan = [c for c in listas[0].keys() if c not in cols_tabla]
    sql = (f"INSERT INTO alze.{tabla} ({','.join(cols)}) "
           f"VALUES ({','.join(['%s'] * len(cols))}) "
           f"ON CONFLICT ({pk}) DO NOTHING")
    n = 0
    for f in listas:
        try:
            cx.execute(sql, [f.get(c) for c in cols])
            n += cx.cursor_factory is None and 1 or 1
        except Exception as exc:
            log(f"    ! fila rechazada en {tabla}: {str(exc)[:150]}")
    extra = f"  (ignoradas: {', '.join(faltan)})" if faltan else ""
    log(f"  {tabla:24s} {n:5d} filas{extra}")
    return n


# ===========================================================================
with psycopg.connect(DSN, autocommit=True) as cx:

    # --- 1. Esquema --------------------------------------------------------
    ya = cx.execute("SELECT to_regclass('alze.dim_unidad')").fetchone()[0]
    if ya:
        log("1. El esquema alze ya existe, no se recrea")
    else:
        log("1. Creando esquema alze desde schema_postgres.sql")
        ddl = open(os.path.join(BASE, "schema_postgres.sql"), encoding="utf-8").read()
        cx.execute(ddl)
        log("   esquema creado")

    # --- 2. Ajuste del censo de parvadas (P-01b sigue abierto) -------------
    log("\n2. Ajustando 'parvada' al censo provisional que existe hoy")
    for sentencia in [
        "ALTER TABLE alze.parvada ALTER COLUMN fecha_ingreso DROP NOT NULL",
        "ALTER TABLE alze.parvada ALTER COLUMN aves_alojadas DROP NOT NULL",
        "ALTER TABLE alze.parvada ADD COLUMN IF NOT EXISTS edad_ref TEXT",
        "ALTER TABLE alze.parvada ADD COLUMN IF NOT EXISTS fecha_edad_ref DATE",
        "ALTER TABLE alze.parvada ADD COLUMN IF NOT EXISTS aves_existencia_ref INTEGER",
        "ALTER TABLE alze.parvada ADD COLUMN IF NOT EXISTS origen TEXT",
        "ALTER TABLE alze.parvada ADD COLUMN IF NOT EXISTS estado_dato TEXT DEFAULT 'provisional'",
        "ALTER TABLE alze.parvada ADD COLUMN IF NOT EXISTS observaciones TEXT",
        "COMMENT ON COLUMN alze.parvada.fecha_ingreso IS "
        "'NULL permitido a proposito: P-01b abierto. Un null explicito vale mas que una fecha inventada'",
    ]:
        try:
            cx.execute(sentencia)
        except Exception as exc:
            log(f"   ! {str(exc)[:120]}")
    log("   fecha_ingreso y aves_alojadas ahora admiten NULL (P-01b abierto)")

    # --- 3. Catalogos ------------------------------------------------------
    log("\n3. Catalogos")
    insertar(cx, "dim_unidad", leer("dim_unidad.csv"), "unidad_id")
    insertar(cx, "dim_caseta", leer("dim_caseta.csv"), "caseta_id")
    insertar(cx, "dim_raza", leer("dim_raza.csv"), "raza")
    insertar(cx, "dim_tipo_alimento", leer("dim_tipo_alimento.csv"), "tipo_alimento")
    insertar(cx, "dim_envase", leer("dim_envase.csv"), "tipo_envase")

    # --- 4. Encargados derivados de los reportes ---------------------------
    log("\n4. Encargados (derivados de los reportes — P-09)")
    reportes = leer("reporte.csv")
    vistos = {}
    for r in reportes:
        nom = r.get("encargado")
        if nom:
            eid = nom.lower().replace(" ", "_").replace(".", "")
            vistos[eid] = {"encargado_id": eid, "nombre": nom, "unidad_id": r.get("unidad_id")}
    insertar(cx, "dim_encargado", list(vistos.values()), "encargado_id")

    # --- 5. Parvadas -------------------------------------------------------
    log("\n5. Censo de parvadas")

    def map_parvada(f):
        pid = f.get("parvada_id")
        if not pid:
            return None
        partes = pid.split("-")
        caseta_id = "-".join(partes[:2]) if len(partes) >= 2 else None
        return {
            "parvada_id": pid,
            "caseta_id": caseta_id,
            "etiqueta_reporte": f.get("caseta"),
            "raza": f.get("raza"),
            "fecha_nacimiento": f.get("fecha_nacimiento"),
            "fecha_ingreso": f.get("fecha_ingreso"),
            "aves_alojadas": f.get("aves_alojadas"),
            "estado": f.get("estado") or "postura",
            "edad_ref": f.get("edad_ref"),
            "fecha_edad_ref": f.get("fecha_edad_ref"),
            "aves_existencia_ref": f.get("aves_existencia_ref"),
            "origen": f.get("origen"),
            "estado_dato": f.get("estado_dato"),
            "observaciones": f.get("observaciones"),
        }

    insertar(cx, "parvada", leer("parvada.csv"), "parvada_id", map_parvada)

    # --- 6. Reportes -------------------------------------------------------
    log("\n6. Reportes transcritos")

    def map_reporte(f):
        nom = f.get("encargado")
        return {**f, "encargado_id": nom.lower().replace(" ", "_").replace(".", "") if nom else None}

    insertar(cx, "reporte", reportes, "reporte_id", map_reporte)

    # --- 7. Capa cruda -----------------------------------------------------
    log("\n7. Capa cruda (literal del papel)")
    for tabla, arch in [
        ("raw_produccion", "raw_produccion.csv"),
        ("raw_existencia", "raw_existencia.csv"),
        ("raw_alimento", "raw_alimento.csv"),
        ("raw_envases", "raw_envases.csv"),
    ]:
        insertar(cx, tabla, leer(arch), "reporte_id, fila")

    # --- 8. Validaciones ---------------------------------------------------
    log("\n8. Resultados de validacion")
    vals = leer("validacion.csv")
    for v in vals:
        if v.get("resuelta") is not None:
            v["resuelta"] = str(v["resuelta"]).strip().upper() in ("TRUE", "1", "SI", "T")
    cols_val = columnas_de(cx, "validacion")
    n = 0
    cx.execute("SELECT count(*) FROM alze.validacion")
    if cx.execute("SELECT count(*) FROM alze.validacion").fetchone()[0] == 0:
        for v in vals:
            usar = {k: val for k, val in v.items() if k in cols_val}
            try:
                cx.execute(
                    f"INSERT INTO alze.validacion ({','.join(usar)}) "
                    f"VALUES ({','.join(['%s'] * len(usar))})",
                    list(usar.values()))
                n += 1
            except Exception as exc:
                log(f"    ! {str(exc)[:140]}")
        log(f"  validacion               {n:5d} filas")
    else:
        log("  validacion               ya tenia datos, no se duplica")

    # --- 9. Resumen --------------------------------------------------------
    log("\n" + "=" * 62)
    log("RESUMEN DE LA BASE")
    log("=" * 62)
    q = """SELECT relname, n_live_tup FROM pg_stat_user_tables
           WHERE schemaname='alze' AND n_live_tup > 0 ORDER BY relname"""
    for tabla, filas in cx.execute(q).fetchall():
        log(f"  {tabla:28s} {filas:6d}")

    total_tablas = cx.execute(
        "SELECT count(*) FROM information_schema.tables WHERE table_schema='alze' "
        "AND table_type='BASE TABLE'").fetchone()[0]
    total_vistas = cx.execute(
        "SELECT count(*) FROM information_schema.views WHERE table_schema='alze'").fetchone()[0]
    log(f"\n  Tablas creadas: {total_tablas}   Vistas: {total_vistas}")
