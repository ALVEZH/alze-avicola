"""
Prueba que la documentación de uso diga lo que el sistema hace, contra la instancia de ENSAYO.

    /opt/avicola/venv/bin/python -I probar_docs.py ENV_DEL_ENSAYO URL CARPETA_DOCS CODIGO_APP

- CARPETA_DOCS: de dónde leer OPERACION-DIARIA.md y DESPLIEGUE.md (la Wiki lee una ruta fija,
  /opt/avicola/docs, así que el Markdown se convierte aquí con el mismo `_md` de la aplicación,
  sacado de CODIGO_APP/main.py).
- Se niega a correr si el DSN no termina en `_ensayo`. Contraseñas en memoria, no se imprimen.
"""
import ast
import hashlib
import http.client
import os
import secrets
import sys
import urllib.parse

import psycopg
from psycopg.rows import dict_row

ENV, BASE, DOCS, CODIGO = sys.argv[1], sys.argv[2].rstrip("/"), sys.argv[3], sys.argv[4]
DSN = next((l.split("=", 1)[1].strip() for l in open(ENV, encoding="utf-8")
            if l.startswith("AVICOLA_DB_DSN=")), None)
if not DSN or not urllib.parse.urlparse(DSN).path.rstrip("/").endswith("_ensayo"):
    sys.exit("ALTO: el DSN no apunta a una base *_ensayo. No se corre nada.")
HOST = urllib.parse.urlparse(BASE)
resultados = []


def anotar(prueba, ok, obtenido=""):
    resultados.append(("OK" if ok else "FALLA", prueba, str(obtenido)[:140]))


def sql(q, p=()):
    with psycopg.connect(DSN, row_factory=dict_row, autocommit=True) as cx:
        cur = cx.execute(q, p)
        return cur.fetchall() if cur.description else None


def hash_clave(clave):
    sal = secrets.token_bytes(16)
    dk = hashlib.scrypt(clave.encode(), salt=sal, n=16384, r=8, p=1, dklen=32)
    return f"scrypt$16384$8$1${sal.hex()}${dk.hex()}"


def pedir(metodo, ruta, datos=None, cookie=None):
    cx = http.client.HTTPConnection(HOST.hostname, HOST.port, timeout=60)
    cuerpo = urllib.parse.urlencode(datos).encode() if datos is not None else None
    cab = {"Content-Type": "application/x-www-form-urlencoded"} if cuerpo else {}
    if cookie:
        cab["Cookie"] = f"alze_sesion={cookie}"
    cx.request(metodo, ruta, body=cuerpo, headers=cab)
    r = cx.getresponse()
    texto = r.read().decode("utf-8", "replace")
    galleta = next((v.split("=", 1)[1].split(";", 1)[0] for k, v in r.getheaders()
                    if k.lower() == "set-cookie" and v.startswith("alze_sesion=")), None)
    return r.status, texto, galleta


claves = {}
for usuario, rol in (("ensayo_operador", "operador"), ("ensayo_consulta", "consulta")):
    claves[usuario] = "Ens." + secrets.token_urlsafe(12)
    # Si ya existe de una corrida anterior se reutiliza: borrarlo choca con la auditoría
    # que dejó al entrar (llave foránea), y así fallaba la segunda corrida.
    if sql("SELECT 1 FROM app.usuario WHERE usuario=%s", (usuario,)):
        sql("""UPDATE app.usuario SET rol_id=%s, clave_hash=%s, debe_cambiar_clave=false,
                      activo=true, intentos_fallidos=0, bloqueado_hasta=NULL
               WHERE usuario=%s""", (rol, hash_clave(claves[usuario]), usuario))
    else:
        sql("""INSERT INTO app.usuario (usuario,nombre,rol_id,clave_hash,debe_cambiar_clave,activo)
               VALUES (%s,%s,%s,%s,false,true)""", (usuario, usuario, rol, hash_clave(claves[usuario])))
sesion = {u: pedir("POST", "/entrar", {"usuario": u, "clave": c})[2] for u, c in claves.items()}
anotar("entran operador y consulta", all(sesion.values()))
o, c = sesion["ensayo_operador"], sesion["ensayo_consulta"]

# ---- Manual ----
st, h, _ = pedir("GET", "/manual", cookie=o)
anotar("Manual abre", st == 200, st)
anotar("Manual: sin el aviso viejo «bloque D del plan»", "bloque D del plan" not in h)
anotar("Manual: dice qué pasa si el usuario no está ligado a una persona (H3)",
       "no está ligado a ninguna persona" in h)
anotar("Manual: manda a la Guía y a la Wiki", 'href="/guia"' in h and 'href="/wiki"' in h)

# ---- Guía ----
st, h, _ = pedir("GET", "/guia", cookie=o)
anotar("Guía abre", st == 200, st)
anotar("Guía: documenta «Cargar a mano»", "Cargar a mano" in h)
anotar("Guía: las capturas son con perfil Operador, no «de solo lectura»",
       "con perfil Operador" in h and "de solo lectura" not in h)
anotar("Guía: el validador sabe qué pasa sin persona ligada (H3)", "te pide elegirla" in h)

# ---- lo que la documentación afirma de Imágenes, comprobado en la pantalla ----
st, h, _ = pedir("GET", "/imagenes", cookie=o)
anotar("Imágenes (Operador): existe «Cargar a mano»", st == 200 and "Cargar a mano" in h, st)
st, h, _ = pedir("GET", "/imagenes", cookie=c)
anotar("Imágenes (Consulta): no la ve —la doc dice «perfil Operador»—",
       st == 200 and 'action="/imagenes/cargar"' not in h, st)
st, _, _ = pedir("POST", "/imagenes/cargar", {}, cookie=c)
anotar("Consulta: POST /imagenes/cargar escrito a mano → 403", st == 403, st)

# ---- Wiki: el Markdown con el mismo convertidor de la aplicación ----
arbol = ast.parse(open(os.path.join(CODIGO, "main.py"), encoding="utf-8").read())
fuente = next(n for n in arbol.body if isinstance(n, ast.FunctionDef) and n.name == "_md")
espacio = {}
exec(compile(ast.Module(body=[fuente], type_ignores=[]), "_md", "exec"), espacio)
md = espacio["_md"]
op = md(open(os.path.join(DOCS, "OPERACION-DIARIA.md"), encoding="utf-8").read())
anotar("Operación diaria: renglón «Cargar a mano» dentro de la tabla",
       "<td><b>Tienes la foto pero no entró por el grupo</b></td>" in op)
anotar("Operación diaria: el respaldo se revisa en Bitácora, no en Tareas",
       "Respaldo incompleto" in op and "en <i>Tareas</i> que el respaldo" not in op)
anotar("Operación diaria: caso sin persona ligada (H3)", "te pide elegirla" in op)
de = md(open(os.path.join(DOCS, "DESPLIEGUE.md"), encoding="utf-8").read())
anotar("Despliegue: el drop-in de fotos va en un bloque de código (H24)",
       "SupplementaryGroups=avicola" in de and "fotos.conf" in de)

for ok, prueba, obtenido in resultados:
    print(f"{ok:5} | {prueba}" + (f" | {obtenido}" if obtenido and ok == "FALLA" else ""))
fallas = sum(1 for r in resultados if r[0] == "FALLA")
print(f"\n{len(resultados)} pruebas, {fallas} falla(s)")
sys.exit(1 if fallas else 0)
