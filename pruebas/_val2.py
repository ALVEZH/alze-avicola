import psycopg
from psycopg.rows import dict_row
dsn = next(l.split("=",1)[1].strip() for l in open("/opt/avicola/.env") if l.startswith("AVICOLA_DB_DSN="))
cx = psycopg.connect(dsn, row_factory=dict_row, autocommit=True)
def q(t, sql):
    print(f"\n=== {t} ===")
    for r in cx.execute(sql).fetchall():
        print("  " + " | ".join(f"{k}={v}" for k, v in r.items()))
q("REGLAS DE VALIDACION", "SELECT codigo, bloque, nivel, nombre FROM app.regla_validacion ORDER BY codigo")
q("ESTANDAR: columnas y llave", """SELECT string_agg(a.attname,', ' ORDER BY a.attnum) columnas
   FROM pg_attribute a WHERE a.attrelid='alze.estandar'::regclass AND a.attnum>0 AND NOT a.attisdropped""")
q("ESTANDAR: llave primaria", """SELECT pg_get_constraintdef(oid) def FROM pg_constraint
   WHERE conrelid='alze.estandar'::regclass AND contype='p'""")
q("PRIMERA vs SEGUNDA en v_parvada_dia", """SELECT pg_get_viewdef('alze.v_parvada_dia'::regclass,true) d""")
