import psycopg
DSN = next(l.split("=",1)[1].strip() for l in open("/opt/avicola/.env",encoding="utf-8")
           if l.startswith("AVICOLA_DB_DSN="))
with psycopg.connect(DSN, autocommit=True) as cx:
    cx.execute(open("/opt/avicola/carga/sql_b4.sql", encoding="utf-8").read())
    print("tabla alze.imagen:", cx.execute("SELECT count(*) FROM alze.imagen").fetchone()[0], "filas")
    print("config nueva:", cx.execute("SELECT count(*) FROM app.configuracion "
          "WHERE clave LIKE 'evolution.%'").fetchone()[0], "claves de WhatsApp")
