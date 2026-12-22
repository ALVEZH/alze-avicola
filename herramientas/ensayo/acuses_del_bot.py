"""¿El bot guarda acuses (entregado/leído)? Cuenta estados de los últimos mensajes propios. Sin textos ni llave."""
import collections
import httpx, psycopg
dsn = next(l.split("=", 1)[1].strip() for l in open("/opt/avicola/.env", encoding="utf-8") if l.startswith("AVICOLA_DB_DSN="))
with psycopg.connect(dsn) as cx:
    c = dict(cx.execute("SELECT clave, coalesce(valor, valor_default) FROM app.configuracion "
                        "WHERE clave IN ('evolution.url','evolution.instancia','evolution.api_key')").fetchall())
url, inst, h = c["evolution.url"].rstrip("/"), c["evolution.instancia"], {"apikey": c["evolution.api_key"]}
r = httpx.post(f"{url}/chat/findStatusMessage/{inst}", headers=h, json={"where": {}, "limit": 200}, timeout=60)
j = r.json()
recs = j if isinstance(j, list) else j.get("records", j.get("messages", []))
print("findStatusMessage:", r.status_code, "renglones:", len(recs) if isinstance(recs, list) else type(recs))
if isinstance(recs, list):
    print(collections.Counter(x.get("status") for x in recs))
for mid in ("3EB09A64075FC04EE967FD", "3EB0AA76BD143B75853A5C"):
    j = httpx.post(f"{url}/chat/findMessages/{inst}", headers=h, json={"where": {"key": {"id": mid}}}, timeout=30).json()
    recs = j.get("messages", {}).get("records", [])
    print(mid, "MessageUpdate:", [u.get("status") for u in (recs[0].get("MessageUpdate") or [])] if recs else "sin registro")
