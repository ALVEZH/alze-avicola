"""
Recorrido del cotejo, el cierre del día y el Laboratorio contra una instancia de
ensayo de AVI-001, sobre una COPIA desechable de la base.

    /opt/avicola/venv/bin/python -I probar_ensayo.py ENV_DEL_ENSAYO URL CARPETA_SALIDA

- Se niega a correr si el DSN no termina en `_ensayo`: nunca toca dbavicola.
- Las contraseñas de los usuarios de prueba nacen aquí, en memoria, y no se
  imprimen ni se guardan.
- Imprime una tabla prueba | esperado | obtenido | OK/FALLA y sale con 1 si
  falla alguna.
"""
import hashlib
import http.client
import json
import os
import secrets
import sys
import urllib.parse

import psycopg
from psycopg.rows import dict_row

ENV, BASE, SALIDA = sys.argv[1], sys.argv[2].rstrip("/"), sys.argv[3]
LEER_REAL = os.environ.get("LEER_REAL", "si") == "si"

DSN = None
with open(ENV, encoding="utf-8") as fh:
    for linea in fh:
        if linea.startswith("AVICOLA_DB_DSN="):
            DSN = linea.split("=", 1)[1].strip()
if not DSN or not urllib.parse.urlparse(DSN).path.rstrip("/").endswith("_ensayo"):
    sys.exit("ALTO: el DSN no apunta a una base *_ensayo. No se corre nada.")

os.makedirs(SALIDA, exist_ok=True)
HOST = urllib.parse.urlparse(BASE)
resultados = []


def anotar(prueba, esperado, obtenido, ok):
    resultados.append((prueba, esperado, str(obtenido)[:160], "OK" if ok else "FALLA"))


def sql(consulta, params=()):
    with psycopg.connect(DSN, row_factory=dict_row, autocommit=True) as cx:
        cur = cx.execute(consulta, params)
        return cur.fetchall() if cur.description else None


def hash_clave(clave):
    # Mismo formato que app/main.py: hash_clave()
    sal = secrets.token_bytes(16)
    n, r, p = 16384, 8, 1
    dk = hashlib.scrypt(clave.encode(), salt=sal, n=n, r=r, p=p, dklen=32)
    return f"scrypt${n}${r}${p}${sal.hex()}${dk.hex()}"


def pedir(metodo, ruta, datos=None, cookie=None, timeout=60):
    cx = http.client.HTTPConnection(HOST.hostname, HOST.port, timeout=timeout)
    cuerpo = urllib.parse.urlencode(datos).encode() if datos is not None else None
    cab = {}
    if cuerpo is not None:
        cab["Content-Type"] = "application/x-www-form-urlencoded"
    if cookie:
        cab["Cookie"] = f"alze_sesion={cookie}"
    cx.request(metodo, ruta, body=cuerpo, headers=cab)
    r = cx.getresponse()
    texto = r.read().decode("utf-8", "replace")
    destino = urllib.parse.unquote(r.getheader("Location") or "")
    galleta = None
    for k, v in r.getheaders():
        if k.lower() == "set-cookie" and v.startswith("alze_sesion="):
            galleta = v.split("=", 1)[1].split(";", 1)[0]
    cx.close()
    return r.status, destino, texto, galleta


# ------------------------------------------------------------ usuarios de prueba
roles = {x["rol_id"] for x in sql("SELECT rol_id FROM app.rol")}
assert {"consulta", "operador", "root"} <= roles, roles
claves = {}
for usuario, rol, persona in (("ensayo_consulta", "consulta", None),
                              ("ensayo_operador", "operador", None),
                              ("ensayo_ligado", "operador", 1),
                              ("ensayo_root", "root", None)):
    claves[usuario] = "Ens." + secrets.token_urlsafe(12)
    # Se reutiliza si ya existe: borrarlo choca con la auditoría de la corrida anterior.
    if sql("SELECT 1 FROM app.usuario WHERE usuario=%s", (usuario,)):
        sql("""UPDATE app.usuario SET rol_id=%s, persona_id=%s, clave_hash=%s,
                      debe_cambiar_clave=false, activo=true, intentos_fallidos=0,
                      bloqueado_hasta=NULL WHERE usuario=%s""",
            (rol, persona, hash_clave(claves[usuario]), usuario))
    else:
        sql("""INSERT INTO app.usuario (usuario,nombre,rol_id,persona_id,clave_hash,
                                        debe_cambiar_clave,activo)
               VALUES (%s,%s,%s,%s,%s,false,true)""",
            (usuario, usuario.replace("_", " ").title(), rol, persona, hash_clave(claves[usuario])))


def entrar(usuario):
    st, dst, _, galleta = pedir("POST", "/entrar", {"usuario": usuario, "clave": claves[usuario]})
    anotar(f"entrar {usuario}", "303 + sesión", f"{st} {dst} {'con' if galleta else 'sin'} sesión",
           st == 303 and bool(galleta))
    return galleta


DIA, S03, S06 = "2026-08-07", "26-08-07-S03", "26-08-07-S06"
DIA2, S03B = "2026-08-08", "26-08-08-S03"
OK_S03 = f'action="/dia/{DIA}/ok/{S03}"'

# ------------------------------------------------------------ 1. sin sesión
st, dst, _, _ = pedir("GET", "/salud")
anotar("GET /salud", "200", st, st == 200)
st, dst, _, _ = pedir("GET", f"/dia/{DIA}")
anotar("GET /dia sin sesión", "303 -> /entrar", f"{st} {dst}", st == 303 and dst.endswith("/entrar"))
st, dst, _, _ = pedir("POST", f"/dia/{DIA}/cerrar", {"persona_id": ""})
anotar("POST cerrar sin sesión", "303 -> /entrar", f"{st} {dst}", st == 303 and dst.endswith("/entrar"))

# ------------------------------------------------------------ 2. perfil consulta
c = entrar("ensayo_consulta")
st, _, html, _ = pedir("GET", f"/validacion/{S03}?dia={DIA}", cookie=c)
anotar("consulta: ve la validación", "200 sin formulario Doy OK", f"{st} form={'sí' if OK_S03 in html else 'no'}",
       st == 200 and OK_S03 not in html)
st, _, _, _ = pedir("POST", f"/dia/{DIA}/ok/{S03}", {"nota": "x"}, cookie=c)
anotar("consulta: POST Doy OK escrito a mano", "403", st, st == 403)
st, _, _, _ = pedir("POST", f"/dia/{DIA}/cerrar", {"persona_id": "1"}, cookie=c)
anotar("consulta: POST cerrar escrito a mano", "403", st, st == 403)

# ------------------------------------------------------------ 3. operador sin persona
o = entrar("ensayo_operador")
st, _, html, _ = pedir("GET", f"/validacion/{S03}?dia={DIA}", cookie=o)
with open(os.path.join(SALIDA, "validacion-operador.html"), "w", encoding="utf-8") as fh:
    fh.write(html.replace("<head>", f'<head><base href="{BASE}/">', 1))
anotar("H2 operador: botón Doy OK en reporte sin dictamen", "200 con formulario",
       f"{st} form={'sí' if OK_S03 in html else 'no'} boton={'sí' if 'Doy OK' in html else 'no'}",
       st == 200 and OK_S03 in html and "Doy OK" in html)
st, _, _, _ = pedir("GET", "/laboratorio", cookie=o)
anotar("operador: /laboratorio (es de root)", "403", st, st == 403)

st, dst, _, _ = pedir("POST", f"/dia/{DIA}/cerrar", {"persona_id": ""}, cookie=o)
anotar("operador: cerrar antes de cotejar", "303 'Faltan 2'", f"{st} {dst}", st == 303 and "Faltan 2" in dst)

for rep in (S03, S06):
    st, dst, _, _ = pedir("POST", f"/dia/{DIA}/ok/{rep}",
                          {"nota": "ensayo", "aun_con_errores": "1"}, cookie=o)
    fila = sql("SELECT cotejado_por FROM alze.reporte WHERE reporte_id=%s", (rep,))[0]
    anotar(f"operador: Doy OK {rep}", "303 y cotejado_en", f"{st} {dst} por={fila['cotejado_por']}",
           st == 303 and fila["cotejado_por"] == "ensayo_operador")

st, dst, _, _ = pedir("POST", f"/dia/{DIA}/cerrar", {"persona_id": "", "nota": ""}, cookie=o)
n = sql("SELECT count(*) n FROM alze.cierre_dia WHERE fecha=%s", (DIA,))[0]["n"]
anotar("H3 operador SIN persona: cerrar con la opción por omisión", "303 'Falta decir quién firma', 0 cierres",
       f"{st} {dst} cierres={n}", st == 303 and "Falta decir quién firma" in dst and n == 0)

# ------------------------------------------------------------ 4. operador ligado a persona 1
l = entrar("ensayo_ligado")
st, dst, _, _ = pedir("POST", f"/dia/{DIA}/cerrar", {"persona_id": "", "nota": "ensayo"}, cookie=l)
cierre = sql("""SELECT c.persona_id, u.usuario FROM alze.cierre_dia c
                LEFT JOIN app.usuario u ON u.usuario_id=c.usuario_id WHERE c.fecha=%s""", (DIA,))
firmas = sql("""SELECT v.reporte_id, v.persona_id, v.validado_por, u.usuario
                FROM alze.validacion_control v LEFT JOIN app.usuario u ON u.usuario_id=v.usuario_id
                WHERE v.reporte_id IN (%s,%s) ORDER BY 1""", (S03, S06))
estados = sql("SELECT reporte_id, estado FROM alze.reporte WHERE reporte_id IN (%s,%s) ORDER BY 1", (S03, S06))
anotar("H3 operador LIGADO: cerrar con la opción por omisión", "303 'Día cerrado', cierre persona 1",
       f"{st} {dst} cierre={cierre}", st == 303 and "Día cerrado" in dst
       and len(cierre) == 1 and cierre[0]["persona_id"] == 1 and cierre[0]["usuario"] == "ensayo_ligado")
anotar("doble rastro en las firmas", "2 firmas: usuario ensayo_ligado + persona 1",
       firmas, len(firmas) == 2 and all(f["persona_id"] == 1 and f["usuario"] == "ensayo_ligado" for f in firmas))
anotar("reportes del día validados", "validado x2", estados, all(e["estado"] == "validado" for e in estados))

# ------------------------------------------------------------ 5. operador sin persona elige a mano
st, dst, _, _ = pedir("POST", f"/dia/{DIA2}/ok/{S03B}", {"nota": "ensayo", "aun_con_errores": "1"}, cookie=o)
st, dst, _, _ = pedir("POST", f"/dia/{DIA2}/cerrar", {"persona_id": "2", "nota": ""}, cookie=o)
cierre = sql("SELECT persona_id FROM alze.cierre_dia WHERE fecha=%s", (DIA2,))
anotar("operador SIN persona eligiendo persona 2", "303 'Día cerrado', cierre persona 2",
       f"{st} {dst} cierre={cierre}", st == 303 and "Día cerrado" in dst and cierre == [{"persona_id": 2}])

# ------------------------------------------------------------ 6. Laboratorio, lectura real
r = entrar("ensayo_root")
st, _, html, _ = pedir("GET", "/laboratorio/990", cookie=r)
anotar("root: /laboratorio/990", "200", st, st == 200)
if LEER_REAL:
    candado = sql("""SELECT COALESCE(valor, valor_default) v FROM app.configuracion
                     WHERE clave='modelo.solo_suscripcion'""")[0]["v"]
    st, dst, _, _ = pedir("POST", "/laboratorio/990/leer",
                          {"modo": "real", "bloque": "envases", "doble": "no"}, cookie=r, timeout=900)
    ultimo = sql("""SELECT paso, simulado, segundos, resumen,
                           salida::jsonb->'bloques' ? 'envases' trae_bloque,
                           left(salida::jsonb->>'motivo',200) motivo
                    FROM app.laboratorio ORDER BY corrida_en DESC LIMIT 1""")
    u = ultimo[0] if ultimo else {}
    # Con el candado en true, ClienteAnthropic se niega a nacer: una lectura real
    # que sale bien y no es simulada sólo pudo ir por la suscripción.
    anotar("H4 root: lectura real de un bloque con el candado puesto",
           "candado true; 303 'Lectura hecha'; no simulada; trae envases",
           f"candado={candado} {st} {dst} | {u}", candado == "true" and st == 303
           and "Lectura hecha" in dst and u.get("simulado") is False and u.get("trae_bloque") is True)
else:
    anotar("H4 root: lectura real", "omitida (LEER_REAL=no)", "-", True)

# ------------------------------------------------------------ resultado
ancho = max(len(x[0]) for x in resultados)
for prueba, esperado, obtenido, ok in resultados:
    print(f"{ok:5} | {prueba:<{ancho}} | esperado: {esperado} | obtenido: {obtenido}")
fallas = sum(1 for x in resultados if x[3] == "FALLA")
print(f"\n{len(resultados)} pruebas, {fallas} falla(s)")
with open(os.path.join(SALIDA, "resultado.json"), "w", encoding="utf-8") as fh:
    json.dump(resultados, fh, ensure_ascii=False, indent=1)
sys.exit(1 if fallas else 0)
