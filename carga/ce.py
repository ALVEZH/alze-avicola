import psycopg
env = {l.split("=",1)[0]: l.split("=",1)[1].strip()
       for l in open("/opt/avicola/.env", encoding="utf-8") if "=" in l}
DSN = env["AVICOLA_DB_DSN"]
with psycopg.connect(DSN, autocommit=True) as cx:
    for clave, valor in (("evolution.url", env.get("EVOLUTION_URL")),
                         ("evolution.instancia", env.get("EVOLUTION_INSTANCE_NAME")),
                         ("evolution.api_key", env.get("GLOBAL_EVOLUTION_API_KEY"))):
        if valor:
            cx.execute("UPDATE app.configuracion SET valor=%s WHERE clave=%s AND valor IS NULL",
                       (valor, clave))
    for c, in cx.execute("SELECT clave FROM app.configuracion WHERE clave LIKE 'evolution.%' "
                         "AND valor IS NOT NULL ORDER BY clave").fetchall():
        print("  configurado:", c)
