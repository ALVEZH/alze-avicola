import psycopg
DSN = next(l.split("=",1)[1].strip() for l in open("/opt/avicola/.env",encoding="utf-8")
           if l.startswith("AVICOLA_DB_DSN="))
with psycopg.connect(DSN, autocommit=True) as cx:
    for r in cx.execute("""SELECT regla, nivel, entidad, left(mensaje,74) m,
                                  valor_esperado, valor_hallado
                           FROM alze.validacion WHERE reporte_id='26-08-05-S03'
                           ORDER BY CASE nivel WHEN 'error' THEN 1 WHEN 'warn' THEN 2
                                    WHEN 'no_verificable' THEN 3 ELSE 4 END, regla""").fetchall():
        extra = ""
        if r[4] is not None or r[5] is not None:
            extra = f"   [esperado {r[4]} / hallado {r[5]}]"
        print(f"  {r[0]:4} {r[1]:15} {(r[2] or '')[:20]:20} {r[3]}{extra}")
