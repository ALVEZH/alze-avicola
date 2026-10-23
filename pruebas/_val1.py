import psycopg
from psycopg.rows import dict_row
dsn = next(l.split("=",1)[1].strip() for l in open("/opt/avicola/.env") if l.startswith("AVICOLA_DB_DSN="))
cx = psycopg.connect(dsn, row_factory=dict_row, autocommit=True)
def q(t, sql):
    print(f"\n=== {t} ===")
    for r in cx.execute(sql).fetchall():
        print("  " + " | ".join(f"{k}={v}" for k, v in r.items()))
q("UNIDADES", "SELECT unidad_id, tipo, activa FROM alze.dim_unidad ORDER BY unidad_id")
q("RAZAS", "SELECT raza, color_huevo, en_operacion FROM alze.dim_raza ORDER BY raza")
q("ESTANDAR: llave y filas", "SELECT count(*) filas, count(DISTINCT raza) razas FROM alze.estandar")
q("PARVADA: raza obligatoria?", """SELECT a.attnotnull raza_obligatoria,
     (SELECT count(*) FROM alze.parvada WHERE raza IS NULL) sin_raza,
     (SELECT count(*) FROM alze.parvada) total
   FROM pg_attribute a WHERE a.attrelid='alze.parvada'::regclass AND a.attname='raza'""")
q("CASETAS con decimal", """SELECT c.unidad_id, c.caseta, c.capacidad_aves,
     (SELECT count(*) FROM alze.parvada p WHERE p.caseta_id=c.caseta_id) parvadas
   FROM alze.dim_caseta c WHERE c.unidad_id='S03' ORDER BY c.caseta""")
q("ETIQUETAS con decimal en parvada", """SELECT etiqueta_reporte, count(*) n FROM alze.parvada
   WHERE etiqueta_reporte LIKE '%.%' GROUP BY 1 ORDER BY 1 LIMIT 8""")
q("CAJA", "SELECT clave, COALESCE(valor,valor_default) v FROM app.configuracion WHERE clave LIKE 'huevo%'")
q("ENVASES rinde", "SELECT tipo_envase, nombre, rinde_cajas FROM alze.dim_envase ORDER BY tipo_envase")
