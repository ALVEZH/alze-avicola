import psycopg
from psycopg.rows import dict_row
dsn = next(l.split("=",1)[1].strip() for l in open("/opt/avicola/.env") if l.startswith("AVICOLA_DB_DSN="))
cx = psycopg.connect(dsn, row_factory=dict_row, autocommit=True)
def q(t, sql):
    print(f"\n=== {t} ===")
    for r in cx.execute(sql).fetchall():
        print("  " + " | ".join(f"{k}={v}" for k, v in r.items()))
q("Las 20 sin raza: quienes son", """
  SELECT c.unidad_id, p.etiqueta_reporte, p.estado, p.origen, p.estado_dato,
         p.fecha_ingreso, p.aves_alojadas
  FROM alze.parvada p JOIN alze.dim_caseta c ON c.caseta_id=p.caseta_id
  WHERE p.raza IS NULL ORDER BY c.unidad_id, p.etiqueta_reporte""")
q("Resumen por estado", """
  SELECT p.estado, (p.raza IS NULL) sin_raza, count(*) n
  FROM alze.parvada p GROUP BY 1,2 ORDER BY 1,2""")
q("Valores de origen y estado_dato en uso", """
  SELECT origen, estado_dato, count(*) n FROM alze.parvada GROUP BY 1,2 ORDER BY 3 DESC""")
q("Las que SI tienen raza: de donde salieron", """
  SELECT raza, origen, estado_dato, count(*) n FROM alze.parvada
  WHERE raza IS NOT NULL GROUP BY 1,2,3 ORDER BY 4 DESC""")
