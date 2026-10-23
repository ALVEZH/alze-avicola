import psycopg
DSN = next(l.split("=",1)[1].strip() for l in open("/opt/avicola/.env",encoding="utf-8")
           if l.startswith("AVICOLA_DB_DSN="))
with psycopg.connect(DSN, autocommit=True) as cx:
    cx.execute("ALTER TABLE app.importacion ADD COLUMN IF NOT EXISTS datos JSONB")
    cx.execute("COMMENT ON COLUMN app.importacion.datos IS "
               "'Renglones de la simulacion, para poder aplicarlos sin volver a subir el archivo'")
    print("columna datos lista")
import openpyxl
print("openpyxl", openpyxl.__version__)
