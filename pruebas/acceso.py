"""
Deja lista una contraseña nueva para entrar e imprime la clave ANTES de
tocar nada más, para que una falla posterior no deje la cuenta con una
contraseña que nadie conoce.
"""
import hashlib
import secrets
import sys

sys.path.insert(0, "/opt/avicola/app")

import psycopg
from psycopg.rows import dict_row

DSN = next(l.split("=", 1)[1].strip() for l in open("/opt/avicola/.env", encoding="utf-8")
           if l.startswith("AVICOLA_DB_DSN="))
cx = psycopg.connect(DSN, row_factory=dict_row, autocommit=True)


def hash_clave(clave, n=16384, r=8, p=1):
    sal = secrets.token_bytes(16)
    dk = hashlib.scrypt(clave.encode(), salt=sal, n=n, r=r, p=p, dklen=32)
    return f"scrypt${n}${r}${p}${sal.hex()}${dk.hex()}"


nueva = "Alze." + secrets.token_urlsafe(9)
print("=== ACCESO ===")
print("  usuario: victor")
print(f"  clave:   {nueva}")
print()

cx.execute("""UPDATE app.usuario
              SET clave_hash=%s, debe_cambiar_clave=TRUE, activo=TRUE,
                  intentos_fallidos=0, bloqueado_hasta=NULL
              WHERE usuario='victor'""", (hash_clave(nueva),))

# La sesion se identifica por la llave numerica del usuario, no por su nombre.
cols = {r["column_name"] for r in cx.execute(
    "SELECT column_name FROM information_schema.columns "
    "WHERE table_schema='app' AND table_name='sesion'")}
try:
    if "usuario_id" in cols:
        cx.execute("""DELETE FROM app.sesion WHERE usuario_id IN
                      (SELECT usuario_id FROM app.usuario WHERE usuario='victor')""")
    print("  sesiones anteriores cerradas")
except Exception as exc:
    print(f"  (no se pudieron cerrar las sesiones anteriores: {str(exc)[:120]})")

print()
print("=== USUARIOS ===")
for u in cx.execute("""SELECT usuario, nombre, rol_id, activo, debe_cambiar_clave, ultimo_acceso
                       FROM app.usuario ORDER BY usuario"""):
    print(f"  {u['usuario']:12s} {u['rol_id']:9s} activo={u['activo']} "
          f"cambiar={u['debe_cambiar_clave']} ultimo={u['ultimo_acceso']}")

print()
print("=== ESTADO ===")
print("  reportes:", cx.execute("SELECT count(*) n FROM alze.reporte").fetchone()["n"])
print("  imagenes:", cx.execute("SELECT count(*) n FROM alze.imagen").fetchone()["n"])
print("  faltan por configurar (requeridos y vacios):")
vacios = cx.execute("""SELECT clave, etiqueta FROM app.configuracion
                       WHERE requerido AND COALESCE(valor, valor_default) IS NULL
                       ORDER BY grupo, orden""").fetchall()
for f in vacios:
    print(f"    - {f['clave']}: {f['etiqueta']}")
if not vacios:
    print("    (ninguno)")
