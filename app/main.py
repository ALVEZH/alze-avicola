"""
ALZE Avicola — aplicacion web.
Bloque A: autenticacion, autorizacion, configuracion, usuarios, roles y personas.
"""
import hashlib
import hmac
import ipaddress
import json
import os
import secrets
from datetime import datetime, timedelta, timezone

import psycopg
from fastapi import Depends, FastAPI, Form, HTTPException, Request, status
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from psycopg.rows import dict_row

RAIZ = os.path.dirname(os.path.abspath(__file__))
DSN = os.environ["AVICOLA_DB_DSN"]
COOKIE = "alze_sesion"

app = FastAPI(title="ALZE Avicola", docs_url=None, redoc_url=None)
app.mount("/estaticos", StaticFiles(directory=os.path.join(RAIZ, "estaticos")), name="estaticos")
plantillas = Jinja2Templates(directory=os.path.join(RAIZ, "plantillas"))

# Los nombres de mes van en la aplicacion, no en el locale del servidor:
# depender del locale hace que la fecha cambie de idioma segun la maquina.
MESES_ES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
            "agosto", "septiembre", "octubre", "noviembre", "diciembre"]


def fecha_larga(d):
    return f"{d.day} de {MESES_ES[d.month - 1]} de {d.year}" if d else ""


plantillas.env.filters["fecha_larga"] = fecha_larga


def hora_mx(ts, formato="%d/%m/%Y %H:%M"):
    """Una hora guardada (UTC en la base y en el servidor) en hora de México, para cualquier pantalla. Antes cada
    plantilla hacía strftime de la hora del servidor: la misma corrección salía a las 16:53 en una tabla y a las 10:53
    en la historia (21-dic-2026). Lo que viene sin zona se toma como UTC, que es como lo guardan la base y el
    servidor."""
    if not ts:
        return ""
    if not isinstance(ts, datetime):
        return ts.strftime(formato)
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)
    return ts.astimezone(zona_mx()).strftime(formato)


_ZONA = {"z": None, "hasta": 0.0}


def zona_mx():
    """La zona de sistema.zona_horaria, leída a lo más una vez por minuto: una tabla de la bitácora pinta cientos de
    horas y no debe abrir una conexión por cada una. Si el parámetro no se lee o no es una zona, México."""
    import time
    from zoneinfo import ZoneInfo
    if _ZONA["z"] is None or time.monotonic() > _ZONA["hasta"]:
        try:
            z = ZoneInfo(config("sistema.zona_horaria", "America/Mexico_City"))
        except Exception:
            z = ZoneInfo("America/Mexico_City")
        _ZONA.update(z=z, hasta=time.monotonic() + 60)
    return _ZONA["z"]


plantillas.env.filters["hora_mx"] = hora_mx


# ---------------------------------------------------------------- base de datos
def cx():
    return psycopg.connect(DSN, row_factory=dict_row, autocommit=True)


def uno(sql, args=()):
    with cx() as c:
        return c.execute(sql, args).fetchone()


def todos(sql, args=()):
    with cx() as c:
        return c.execute(sql, args).fetchall()


def ejecutar(sql, args=()):
    with cx() as c:
        c.execute(sql, args)


def config(clave, defecto=None):
    r = uno("SELECT COALESCE(valor, valor_default) v FROM app.configuracion WHERE clave=%s", (clave,))
    return r["v"] if r and r["v"] is not None else defecto


def config_int(clave, defecto):
    try:
        return int(config(clave, defecto))
    except (TypeError, ValueError):
        return defecto


# ---------------------------------------------------------------- contrasenas
def hash_clave(clave: str) -> str:
    sal = secrets.token_bytes(16)
    n, r, p = 16384, 8, 1
    dk = hashlib.scrypt(clave.encode(), salt=sal, n=n, r=r, p=p, dklen=32)
    return f"scrypt${n}${r}${p}${sal.hex()}${dk.hex()}"


def verificar_clave(clave: str, guardado: str) -> bool:
    try:
        alg, n, r, p, sal, esperado = guardado.split("$")
        if alg != "scrypt":
            return False
        dk = hashlib.scrypt(clave.encode(), salt=bytes.fromhex(sal),
                            n=int(n), r=int(r), p=int(p), dklen=32)
        return hmac.compare_digest(dk.hex(), esperado)
    except Exception:
        return False


def fuerza_suficiente(clave: str) -> str | None:
    if len(clave) < 10:
        return "La contraseña debe tener al menos 10 caracteres."
    if clave.isdigit() or clave.isalpha():
        return "Combina letras y números."
    return None


# ---------------------------------------------------------------- auditoria
def auditar(usuario, accion, entidad, llave=None, antes=None, despues=None, ip=None, nota=None):
    ejecutar("""INSERT INTO app.auditoria
                (usuario_id,usuario_txt,accion,entidad,llave,antes,despues,ip,nota)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
             (usuario["usuario_id"] if usuario else None,
              usuario["usuario"] if usuario else "sistema",
              accion, entidad, llave,
              json.dumps(antes) if antes is not None else None,
              json.dumps(despues) if despues is not None else None,
              ip, nota))


# ---------------------------------------------------------------- sesiones
def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def crear_sesion(usuario_id: int, ip: str, agente: str) -> str:
    token = secrets.token_urlsafe(32)
    minutos = config_int("seguridad.minutos_sesion", 480)
    ejecutar("""INSERT INTO app.sesion (token_hash,usuario_id,expira_en,ip,agente)
                VALUES (%s,%s,%s,%s,%s)""",
             (hash_token(token), usuario_id,
              datetime.now(timezone.utc) + timedelta(minutes=minutos), ip, agente[:300]))
    return token


def usuario_de_sesion(request: Request):
    token = request.cookies.get(COOKIE)
    if not token:
        return None
    r = uno("""SELECT u.usuario_id,u.usuario,u.nombre,u.correo,u.rol_id,u.unidad_id,
                      u.activo,u.debe_cambiar_clave, ro.nombre AS rol_nombre
               FROM app.sesion s
               JOIN app.usuario u ON u.usuario_id = s.usuario_id
               JOIN app.rol ro ON ro.rol_id = u.rol_id
               WHERE s.token_hash=%s AND s.revocada_en IS NULL
                 AND s.expira_en > now() AND u.activo""", (hash_token(token),))
    if not r:
        return None
    r["permisos"] = {x["permiso"] for x in todos(
        "SELECT permiso FROM app.rol_permiso WHERE rol_id=%s", (r["rol_id"],))}
    return r


def ip_de(request: Request) -> str:
    ip = request.headers.get("x-forwarded-for", "").split(",")[0].strip() \
         or (request.client.host if request.client else "")
    try:
        ipaddress.ip_address(ip)
        return ip
    except ValueError:
        return ""


# ---------------------------------------------------------------- dependencias
def sesion_requerida(request: Request):
    u = usuario_de_sesion(request)
    if not u:
        raise HTTPException(status.HTTP_303_SEE_OTHER, headers={"Location": "/entrar"})
    return u


def requiere(permiso: str):
    def _dep(request: Request):
        u = usuario_de_sesion(request)
        if not u:
            raise HTTPException(status.HTTP_303_SEE_OTHER, headers={"Location": "/entrar"})
        if permiso not in u["permisos"]:
            raise HTTPException(status.HTTP_403_FORBIDDEN,
                                detail=f"Tu rol «{u['rol_nombre']}» no tiene el permiso «{permiso}».")
        return u
    # Se deja anotado para poder comprobar, desde las pruebas, que todo
    # permiso que una ruta exige existe de verdad en el catalogo: uno que no
    # exista no se puede otorgar desde la interfaz, y nadie se enteraria.
    _dep.permiso_exigido = permiso
    return _dep


@app.exception_handler(HTTPException)
async def manejar_http(request: Request, exc: HTTPException):
    if exc.status_code == status.HTTP_303_SEE_OTHER:
        return RedirectResponse(exc.headers.get("Location", "/entrar"), status_code=303)
    if exc.status_code == status.HTTP_403_FORBIDDEN:
        u = usuario_de_sesion(request)
        return plantillas.TemplateResponse(request, "error.html", {
            "request": request, "u": u, "codigo": 403,
            "titulo": "No tienes permiso",
            "mensaje": exc.detail,
            "menu": menu_de(u)}, status_code=403)
    return JSONResponse({"error": exc.detail}, status_code=exc.status_code)


# ---------------------------------------------------------------- menu
# El menú sigue el proceso —Semana · Fotos · Lectura · Dudas · Reporte—
# y vive en app.menu_entrada (Catálogos → Menú), no aquí. Victor, 5-nov-2026:
# «son muchos menús y como que muy revuelto». Esto es sólo el respaldo para
# cuando la tabla no existe o quedó vacía: lo mínimo para moverse y
# arreglarla, y la pantalla avisa que es el de respaldo.
MENU_RESPALDO = [
    ("Semana",         "Semana",               "/semana",        "reportes.ver"),
    ("Reporte",        "Reporte de la semana", "/reporte",       "reportes.ver"),
    ("Administración", "Catálogos",            "/catalogos",     "catalogos.ver"),
    ("Administración", "Configuración",        "/configuracion", "config.ver"),
    ("Ayuda",          "Manual",               "/manual",        None),
]


def _entradas_menu():
    """Las entradas activas de la tabla, o el respaldo. Devuelve (entradas, es_respaldo)."""
    try:
        filas = todos("""SELECT grupo, texto, ruta, permiso FROM app.menu_entrada
                         WHERE activa ORDER BY grupo_orden, orden, clave""")
        if filas:
            return [(f["grupo"], f["texto"], f["ruta"], f["permiso"]) for f in filas], False
    except Exception:
        pass
    return MENU_RESPALDO, True


def _armar_menu(entradas, u, ruta=None):
    """
    Agrupa las entradas que el usuario puede ver y marca la activa: la de la
    ruta más larga que sea prefijo de la pantalla actual. Las pantallas de un
    día (/dia/2026-11-03) cuelgan de Semana, que es donde se llega a ellas.
    """
    grupos = []
    for grupo, texto, url, permiso in entradas:
        if permiso and permiso not in u["permisos"]:
            continue
        g = next((x for x in grupos if x["grupo"] == grupo), None)
        if not g:
            g = {"grupo": grupo, "url": url, "entradas": [], "on": False}
            grupos.append(g)
        g["entradas"].append({"url": url, "texto": texto, "on": False})
    if ruta:
        if ruta.startswith("/dia/"):
            ruta = "/semana"
        # El día (qué dijo el papel / cómo vamos) cuelga de Reporte desde que el
        # tablero dejó de ser entrada del menú (9-nov-2026): es una pestaña del día.
        if ruta == "/tablero" or ruta.startswith("/reporte/dia/"):
            ruta = "/reporte"
        mejor = None
        for g in grupos:
            for e in g["entradas"]:
                base = e["url"].rstrip("/")
                if (ruta == base or ruta.startswith(base + "/")) and (
                        not mejor or len(base) > len(mejor[1]["url"].rstrip("/"))):
                    mejor = (g, e)
        if mejor:
            mejor[0]["on"] = mejor[1]["on"] = True
    return grupos


def menu_de(u, ruta=None):
    if not u:
        return []
    entradas, _ = _entradas_menu()
    return _armar_menu(entradas, u, ruta)


def ambito(u):
    """
    La unidad a la que está limitado el usuario, o None si ve todo.

    El campo existía desde el bloque A pero las consultas no lo respetaban.
    Un ámbito que no filtra es peor que no tener ámbito: promete algo que
    no cumple.
    """
    return (u or {}).get("unidad_id") or None


def ctx(request, u, **extra):
    ruta = request.url.path
    entradas, respaldo = _entradas_menu() if u else ([], False)
    menu = _armar_menu(entradas, u, ruta) if u else []
    activo = next((g for g in menu if g["on"]), None)
    d = {"request": request, "u": u, "menu": menu, "ruta": ruta,
         # las entradas del grupo activo, como pestañas bajo la barra; en el
         # celular es la única forma de verlas, porque ahí no hay «hover»
         "submenu": activo["entradas"] if activo and len(activo["entradas"]) > 1 else [],
         "menu_respaldo": respaldo,
         "empresa": config("empresa.nombre", "ALZE")}
    d["marcas_cat"], d["marcas_respaldo"] = _catalogo_marcas()
    d["marcas_js"] = {k: {"nombre": m.get("nombre"), "simbolo": m.get("simbolo")} for k, m in d["marcas_cat"].items()}
    if u and "reportes.ver" in u["permisos"]:
        _globito_menu(menu, u)
    if u and "patrones.ver" in u["permisos"]:
        _numero_menu_patrones(menu)
    d.update(extra)
    return d


def _globito_menu(menu, u):
    """
    El globito rojo del menú (plan de alertas, fase 1): cuántas hojas de esta semana siguen sin firmar, en la entrada
    de Dudas y en su grupo. Es aviso, no control: si la cuenta falla, el menú se dibuja sin globito.
    """
    try:
        r = _rango(None, None, None)
        n = uno("""SELECT count(*) n FROM alze.reporte WHERE fecha BETWEEN %s AND %s AND estado <> 'validado'
                   AND (%s::text IS NULL OR unidad_id = %s::text)""",
                (r["desde"], r["hasta"], ambito(u), ambito(u)))["n"]
    except Exception:
        return
    if not n:
        return
    texto = f"{n} hoja(s) de esta semana sin firmar"
    for g in menu:
        for e in g["entradas"]:
            if e["url"] == "/validacion":
                e["globo"], e["globo_txt"] = n, texto
                g["globo"], g["globo_txt"] = n, texto


# ================================================================ RUTAS
@app.get("/salud")
def salud():
    try:
        r = uno("SELECT current_database() b, current_user u")
        n = uno("SELECT count(*) c FROM app.usuario WHERE activo")["c"]
        return {"servicio": "avicola", "ok": True, "base": r["b"],
                "usuarios_activos": n,
                "hora": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    except Exception as e:
        return JSONResponse({"ok": False, "error": str(e)[:200]}, status_code=503)


@app.get("/", response_class=HTMLResponse)
def raiz(request: Request):
    """
    El inicio es la semana, sea quien sea el usuario: qué llegó, qué se leyó,
    qué tiene dudas y qué está listo, de lunes a domingo. Antes era el tablero
    de un día (hasta el 5-nov-2026). Si alguien no tuviera permiso de reportes,
    cae en el estado del sistema en vez de toparse con un 403.
    """
    u = usuario_de_sesion(request)
    if not u:
        return RedirectResponse("/entrar", 303)
    return RedirectResponse("/semana" if "reportes.ver" in u["permisos"] else "/panel", 303)


# ---------------------------------------------------------------- entrar
@app.get("/entrar", response_class=HTMLResponse)
def form_entrar(request: Request):
    if usuario_de_sesion(request):
        return RedirectResponse("/", 303)
    return plantillas.TemplateResponse(request, "entrar.html", {
        "request": request, "error": None, "empresa": config("empresa.nombre", "ALZE")})


@app.post("/entrar", response_class=HTMLResponse)
def hacer_entrar(request: Request, usuario: str = Form(...), clave: str = Form(...)):
    usuario = (usuario or "").strip().lower()
    fila = uno("""SELECT usuario_id,usuario,nombre,clave_hash,activo,
                         intentos_fallidos,bloqueado_hasta,debe_cambiar_clave
                  FROM app.usuario WHERE usuario=%s""", (usuario,))
    err = None
    maximo = config_int("seguridad.intentos_max", 5)

    if not fila or not fila["activo"]:
        err = "Usuario o contraseña incorrectos."
    elif fila["bloqueado_hasta"] and fila["bloqueado_hasta"] > datetime.now(timezone.utc):
        faltan = int((fila["bloqueado_hasta"] - datetime.now(timezone.utc)).total_seconds() // 60) + 1
        err = f"Cuenta bloqueada por intentos fallidos. Vuelve a intentar en {faltan} minutos."
    elif not verificar_clave(clave, fila["clave_hash"]):
        n = fila["intentos_fallidos"] + 1
        if n >= maximo:
            ejecutar("""UPDATE app.usuario SET intentos_fallidos=0,
                        bloqueado_hasta = now() + interval '15 minutes'
                        WHERE usuario_id=%s""", (fila["usuario_id"],))
            err = "Demasiados intentos fallidos. Cuenta bloqueada 15 minutos."
        else:
            ejecutar("UPDATE app.usuario SET intentos_fallidos=%s WHERE usuario_id=%s",
                     (n, fila["usuario_id"]))
            err = f"Usuario o contraseña incorrectos. Intento {n} de {maximo}."
        auditar(None, "acceso_fallido", "usuario", usuario, ip=ip_de(request))

    if err:
        return plantillas.TemplateResponse(request, "entrar.html", {
            "request": request, "error": err, "usuario": usuario,
            "empresa": config("empresa.nombre", "ALZE")}, status_code=401)

    ejecutar("""UPDATE app.usuario SET intentos_fallidos=0, bloqueado_hasta=NULL,
                ultimo_acceso=now() WHERE usuario_id=%s""", (fila["usuario_id"],))
    token = crear_sesion(fila["usuario_id"], ip_de(request),
                         request.headers.get("user-agent", ""))
    # Al entrar se llega al inicio («/» decide: Semana para quien ve reportes), no al
    # estado del sistema: el inicio es la semana desde el 5-nov-2026.
    destino = "/cambiar-clave" if fila["debe_cambiar_clave"] else "/"
    resp = RedirectResponse(destino, 303)
    resp.set_cookie(COOKIE, token, httponly=True, samesite="lax",
                    max_age=config_int("seguridad.minutos_sesion", 480) * 60, path="/")
    auditar({"usuario_id": fila["usuario_id"], "usuario": fila["usuario"]},
            "acceso", "usuario", fila["usuario"], ip=ip_de(request))
    return resp


@app.post("/salir")
def salir(request: Request):
    token = request.cookies.get(COOKIE)
    if token:
        ejecutar("UPDATE app.sesion SET revocada_en=now() WHERE token_hash=%s", (hash_token(token),))
    resp = RedirectResponse("/entrar", 303)
    resp.delete_cookie(COOKIE, path="/")
    return resp


# ---------------------------------------------------------------- cambiar clave
@app.get("/cambiar-clave", response_class=HTMLResponse)
def form_clave(request: Request, u=Depends(sesion_requerida)):
    return plantillas.TemplateResponse(request, "clave.html", ctx(request, u, error=None, ok=False))


@app.post("/cambiar-clave", response_class=HTMLResponse)
def hacer_clave(request: Request, u=Depends(sesion_requerida),
                actual: str = Form(...), nueva: str = Form(...), repetir: str = Form(...)):
    fila = uno("SELECT clave_hash FROM app.usuario WHERE usuario_id=%s", (u["usuario_id"],))
    error = None
    if not verificar_clave(actual, fila["clave_hash"]):
        error = "La contraseña actual no es correcta."
    elif nueva != repetir:
        error = "Las contraseñas nuevas no coinciden."
    else:
        error = fuerza_suficiente(nueva)
    if error:
        return plantillas.TemplateResponse(request, "clave.html", ctx(request, u, error=error, ok=False),
                                           status_code=400)
    ejecutar("""UPDATE app.usuario SET clave_hash=%s, debe_cambiar_clave=FALSE
                WHERE usuario_id=%s""", (hash_clave(nueva), u["usuario_id"]))
    ejecutar("""UPDATE app.sesion SET revocada_en=now()
                WHERE usuario_id=%s AND token_hash<>%s AND revocada_en IS NULL""",
             (u["usuario_id"], hash_token(request.cookies.get(COOKIE, ""))))
    auditar(u, "cambio_clave", "usuario", u["usuario"], ip=ip_de(request))
    return plantillas.TemplateResponse(request, "clave.html", ctx(request, u, error=None, ok=True))


# ---------------------------------------------------------------- panel
@app.get("/panel", response_class=HTMLResponse)
def panel(request: Request, u=Depends(sesion_requerida)):
    if u["debe_cambiar_clave"]:
        return RedirectResponse("/cambiar-clave", 303)
    resumen = uno("""SELECT
        (SELECT count(*) FROM alze.reporte)                                    AS reportes,
        (SELECT count(*) FROM alze.reporte WHERE estado='validado')            AS validados,
        (SELECT count(*) FROM alze.reporte WHERE estado IN ('transcrito','en_validacion')) AS pendientes,
        (SELECT count(*) FROM alze.parvada)                                    AS parvadas,
        (SELECT count(*) FROM alze.parvada WHERE raza IS NULL)                 AS sin_raza,
        (SELECT count(*) FROM alze.parvada WHERE fecha_ingreso IS NULL)        AS sin_ingreso,
        (SELECT count(*) FROM alze.dim_unidad WHERE activa)                    AS unidades,
        (SELECT count(*) FROM alze.estandar)                                   AS estandares,
        (SELECT count(*) FROM alze.validacion WHERE nivel='error' AND NOT resuelta) AS errores,
        (SELECT count(*) FROM app.usuario WHERE activo)                        AS usuarios""")
    faltantes = []
    if resumen["estandares"] == 0:
        faltantes.append(("Curvas de estándar sin cargar",
                          "Sin ellas el semáforo no enciende para ninguna parvada.", "/catalogos"))
    if resumen["sin_ingreso"]:
        faltantes.append((f"{resumen['sin_ingreso']} parvadas sin fecha de ingreso",
                          "Bloquea mortalidad acumulada y viabilidad.", "/catalogos"))
    if resumen["sin_raza"]:
        faltantes.append((f"{resumen['sin_raza']} parvadas sin raza",
                          "Sus indicadores salen como «sin referencia».", "/catalogos"))
    if not config("evolution.grupo_nombre"):
        faltantes.append(("Grupo de WhatsApp sin configurar",
                          "El receptor no sabe de qué grupo tomar las fotos.", "/configuracion"))
    return plantillas.TemplateResponse(request, "panel.html",
                                       ctx(request, u, r=resumen, faltantes=faltantes))


# ---------------------------------------------------------------- configuracion
@app.get("/configuracion", response_class=HTMLResponse)
def ver_config(request: Request, u=Depends(requiere("config.ver"))):
    filas = todos("""SELECT * FROM app.configuracion ORDER BY orden, clave""")
    grupos = {}
    for f in filas:
        if f["tipo"] == "secreto" and f["valor"]:
            f["valor_visible"] = "••••••••" + f["valor"][-4:]
        else:
            f["valor_visible"] = f["valor"] if f["valor"] is not None else f["valor_default"]
        f["editable"] = ("config.editar_root" in u["permisos"]) if f["nivel_edicion"] == "root" \
                        else ("config.editar" in u["permisos"])
        grupos.setdefault(f["grupo"], []).append(f)
    return plantillas.TemplateResponse(request, "configuracion.html", ctx(request, u, grupos=grupos))


@app.post("/configuracion/restaurar/{clave}")
async def restaurar_config(clave: str, request: Request, u=Depends(requiere("config.ver"))):
    """
    Volver al valor de fábrica. Se hace poniendo `valor` en NULL, no copiando
    el default encima: así, si mañana cambia el default, esta clave lo sigue.
    Copiarlo la habría congelado en el valor de hoy sin que nadie lo note.
    """
    f = uno("SELECT * FROM app.configuracion WHERE clave=%s", (clave,))
    if not f:
        raise HTTPException(404, detail="Esa clave no existe.")
    permiso = "config.editar_root" if f["nivel_edicion"] == "root" else "config.editar"
    if permiso not in u["permisos"]:
        raise HTTPException(403, detail=f"Cambiar «{f['etiqueta']}» requiere «{permiso}».")
    if f["valor"] is None:
        return RedirectResponse(
            f"/configuracion?msg={f['etiqueta']} ya estaba en su valor por omisión.", 303)
    if f["requerido"] and f["valor_default"] is None:
        return RedirectResponse(
            f"/configuracion?msg=«{f['etiqueta']}» es obligatoria y no tiene valor por "
            "omisión: si se borra, el sistema se queda sin ese dato.", 303)
    ejecutar("""UPDATE app.configuracion SET valor=NULL, actualizado_en=now(),
                actualizado_por=%s WHERE clave=%s""", (u["usuario_id"], clave))
    auditar(u, "config_restaurar", "configuracion", clave,
            antes={"valor": "(secreto)" if f["tipo"] == "secreto" else f["valor"]},
            despues={"valor": "(por omisión)"}, ip=ip_de(request))
    return RedirectResponse(
        f"/configuracion?msg=«{f['etiqueta']}» volvió a su valor por omisión"
        + (f": {f['valor_default']}" if f["tipo"] != "secreto" and f["valor_default"] else "")
        + ".", 303)


@app.post("/configuracion")
async def guardar_config(request: Request, u=Depends(requiere("config.ver"))):
    datos = await request.form()
    cambios, rechazos = 0, []
    for clave, valor in datos.items():
        if not clave.startswith("cfg:"):
            continue
        clave = clave[4:]
        f = uno("SELECT * FROM app.configuracion WHERE clave=%s", (clave,))
        if not f:
            continue
        permiso = "config.editar_root" if f["nivel_edicion"] == "root" else "config.editar"
        if permiso not in u["permisos"]:
            rechazos.append(f"{f['etiqueta']}: requiere permiso {permiso}")
            continue
        valor = (valor or "").strip() or None
        if f["tipo"] == "secreto" and valor and valor.startswith("••••"):
            continue
        error = validar_tipo(f, valor)
        if error:
            rechazos.append(f"{f['etiqueta']}: {error}")
            continue
        if valor == f["valor"]:
            continue
        ejecutar("""UPDATE app.configuracion SET valor=%s, actualizado_en=now(),
                    actualizado_por=%s WHERE clave=%s""", (valor, u["usuario_id"], clave))
        auditar(u, "config_editar", "configuracion", clave,
                antes={"valor": "(secreto)" if f["tipo"] == "secreto" else f["valor"]},
                despues={"valor": "(secreto)" if f["tipo"] == "secreto" else valor},
                ip=ip_de(request))
        cambios += 1
    msg = f"{cambios} parámetro(s) actualizados." if cambios else "No hubo cambios."
    if rechazos:
        msg += " Rechazados: " + "; ".join(rechazos)
    return RedirectResponse(f"/configuracion?msg={msg}", 303)


def validar_tipo(f, valor):
    if valor is None:
        return "es obligatorio" if f["requerido"] else None
    t = f["tipo"]
    if t == "entero":
        return None if valor.lstrip("-").isdigit() else "debe ser un número entero"
    if t == "decimal":
        try:
            float(valor); return None
        except ValueError:
            return "debe ser un número"
    if t == "booleano":
        return None if valor in ("true", "false") else "debe ser verdadero o falso"
    if t == "hora":
        try:
            h, m = valor.split(":"); assert 0 <= int(h) <= 23 and 0 <= int(m) <= 59; return None
        except Exception:
            return "debe tener formato HH:MM"
    if t == "opcion":
        ops = (f["opciones"] or "").split("|")
        return None if valor in ops else f"debe ser uno de: {', '.join(ops)}"
    if t == "json":
        try:
            json.loads(valor); return None
        except Exception:
            return "no es JSON válido"
    return None


# ---------------------------------------------------------------- usuarios
@app.get("/usuarios", response_class=HTMLResponse)
def ver_usuarios(request: Request, u=Depends(requiere("usuarios.ver"))):
    us = todos("""SELECT u.*, r.nombre AS rol_nombre, p.nombre AS persona_nombre
                  FROM app.usuario u JOIN app.rol r ON r.rol_id=u.rol_id
                  LEFT JOIN app.persona p ON p.persona_id=u.persona_id
                  ORDER BY u.activo DESC, u.usuario""")
    return plantillas.TemplateResponse(request, "usuarios.html", ctx(
        request, u, usuarios=us,
        roles=todos("SELECT * FROM app.rol ORDER BY orden"),
        unidades=todos("SELECT unidad_id,nombre FROM alze.dim_unidad ORDER BY unidad_id"),
        personas=todos("SELECT persona_id,nombre FROM app.persona WHERE activa ORDER BY nombre"),
        puede_admin="usuarios.administrar" in u["permisos"]))


@app.post("/usuarios")
async def guardar_usuario(request: Request, u=Depends(requiere("usuarios.administrar"))):
    d = await request.form()
    accion = d.get("accion")
    msg = ""
    if accion == "crear":
        usuario = (d.get("usuario") or "").strip().lower()
        if not usuario or not d.get("nombre"):
            msg = "Usuario y nombre son obligatorios."
        elif uno("SELECT 1 FROM app.usuario WHERE usuario=%s", (usuario,)):
            msg = f"El usuario «{usuario}» ya existe."
        else:
            temporal = "Alze." + secrets.token_urlsafe(8)
            ejecutar("""INSERT INTO app.usuario
                (usuario,nombre,correo,rol_id,unidad_id,persona_id,clave_hash,creado_por)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""",
                (usuario, d.get("nombre"), d.get("correo") or None, d.get("rol_id"),
                 d.get("unidad_id") or None, d.get("persona_id") or None,
                 hash_clave(temporal), u["usuario_id"]))
            auditar(u, "usuario_crear", "usuario", usuario,
                    despues={"rol": d.get("rol_id")}, ip=ip_de(request))
            msg = f"Usuario «{usuario}» creado. Contraseña temporal: {temporal}"
    elif accion == "estado":
        uid = int(d.get("usuario_id"))
        activo = d.get("activo") == "true"
        if not activo and es_ultimo_root(uid):
            msg = "No se puede desactivar al último usuario root."
        else:
            ejecutar("UPDATE app.usuario SET activo=%s WHERE usuario_id=%s", (activo, uid))
            if not activo:
                ejecutar("UPDATE app.sesion SET revocada_en=now() WHERE usuario_id=%s AND revocada_en IS NULL", (uid,))
            auditar(u, "usuario_estado", "usuario", str(uid), despues={"activo": activo}, ip=ip_de(request))
            msg = "Usuario " + ("activado." if activo else "desactivado.")
    elif accion == "rol":
        uid = int(d.get("usuario_id"))
        nuevo = d.get("rol_id")
        if nuevo != "root" and es_ultimo_root(uid):
            msg = "No se puede quitar el rol root al último root."
        else:
            ejecutar("UPDATE app.usuario SET rol_id=%s WHERE usuario_id=%s", (nuevo, uid))
            auditar(u, "usuario_rol", "usuario", str(uid), despues={"rol": nuevo}, ip=ip_de(request))
            msg = "Rol actualizado."
    elif accion == "reiniciar_clave":
        uid = int(d.get("usuario_id"))
        temporal = "Alze." + secrets.token_urlsafe(8)
        ejecutar("""UPDATE app.usuario SET clave_hash=%s, debe_cambiar_clave=TRUE,
                    intentos_fallidos=0, bloqueado_hasta=NULL WHERE usuario_id=%s""",
                 (hash_clave(temporal), uid))
        ejecutar("UPDATE app.sesion SET revocada_en=now() WHERE usuario_id=%s AND revocada_en IS NULL", (uid,))
        auditar(u, "usuario_reiniciar_clave", "usuario", str(uid), ip=ip_de(request))
        msg = f"Contraseña temporal: {temporal}"
    return RedirectResponse(f"/usuarios?msg={msg}", 303)


def es_ultimo_root(usuario_id: int) -> bool:
    r = uno("""SELECT count(*) c FROM app.usuario
               WHERE rol_id='root' AND activo AND usuario_id<>%s""", (usuario_id,))
    actual = uno("SELECT rol_id FROM app.usuario WHERE usuario_id=%s", (usuario_id,))
    return actual and actual["rol_id"] == "root" and r["c"] == 0


# ---------------------------------------------------------------- personas
@app.get("/personas", response_class=HTMLResponse)
def ver_personas(request: Request, u=Depends(requiere("usuarios.ver"))):
    ps = todos("""SELECT p.*, un.nombre AS unidad_nombre,
                         (SELECT usuario FROM app.usuario WHERE persona_id=p.persona_id LIMIT 1) AS usuario
                  FROM app.persona p
                  LEFT JOIN alze.dim_unidad un ON un.unidad_id=p.unidad_id
                  ORDER BY p.activa DESC, p.nombre""")
    return plantillas.TemplateResponse(request, "personas.html", ctx(
        request, u, personas=ps,
        unidades=todos("SELECT unidad_id,nombre FROM alze.dim_unidad ORDER BY unidad_id"),
        puede_admin="usuarios.administrar" in u["permisos"]))


@app.post("/personas")
async def guardar_persona(request: Request, u=Depends(requiere("usuarios.administrar"))):
    d = await request.form()
    if d.get("accion") == "crear":
        if not d.get("nombre"):
            return RedirectResponse("/personas?msg=El nombre es obligatorio.", 303)
        ejecutar("""INSERT INTO app.persona (nombre,tipo,unidad_id,telefono,notas)
                    VALUES (%s,%s,%s,%s,%s)""",
                 (d.get("nombre"), d.get("tipo"), d.get("unidad_id") or None,
                  d.get("telefono") or None, d.get("notas") or None))
        auditar(u, "persona_crear", "persona", d.get("nombre"), ip=ip_de(request))
        msg = "Persona registrada."
    else:
        pid = int(d.get("persona_id"))
        activa = d.get("activa") == "true"
        ejecutar("UPDATE app.persona SET activa=%s WHERE persona_id=%s", (activa, pid))
        msg = "Persona actualizada."
    return RedirectResponse(f"/personas?msg={msg}", 303)


# ---------------------------------------------------------------- roles
@app.get("/roles", response_class=HTMLResponse)
def ver_roles(request: Request, u=Depends(requiere("roles.ver"))):
    roles = todos("SELECT * FROM app.rol ORDER BY orden, rol_id")
    permisos = todos("SELECT * FROM app.permiso ORDER BY orden")
    asignados = {(r["rol_id"], r["permiso"]) for r in todos("SELECT * FROM app.rol_permiso")}
    modulos = {}
    for p in permisos:
        modulos.setdefault(p["modulo"], []).append(p)
    conteo = {r["rol_id"]: sum(1 for a in asignados if a[0] == r["rol_id"]) for r in roles}
    return plantillas.TemplateResponse(request, "roles.html", ctx(
        request, u, roles=roles, modulos=modulos, asignados=asignados, conteo=conteo,
        puede_admin="roles.administrar" in u["permisos"]))


@app.post("/roles")
async def guardar_roles(request: Request, u=Depends(requiere("roles.administrar"))):
    d = await request.form()
    rol_id = d.get("rol_id")
    if not rol_id:
        return RedirectResponse("/roles?msg=Rol no indicado.", 303)
    if rol_id == "root":
        return RedirectResponse("/roles?msg=El rol root no se modifica: siempre tiene todo.", 303)
    # Sin esta marca, un formulario incompleto o una peticion suelta vaciaria
    # el rol entero sin que nadie lo pidiera. Paso deliberado, no ceremonia.
    if d.get("guardar") != "1":
        return RedirectResponse("/roles?msg=Petición incompleta: no se cambió nada.", 303)
    nuevos = {k[5:] for k in d.keys() if k.startswith("perm:")}
    if not nuevos and uno("SELECT es_sistema FROM app.rol WHERE rol_id=%s", (rol_id,))["es_sistema"]:
        return RedirectResponse(
            f"/roles?msg=Un rol de sistema no puede quedarse sin permisos. «{rol_id}» no se modificó.", 303)
    antes = {r["permiso"] for r in todos("SELECT permiso FROM app.rol_permiso WHERE rol_id=%s", (rol_id,))}
    with cx() as c:
        c.execute("DELETE FROM app.rol_permiso WHERE rol_id=%s", (rol_id,))
        for p in nuevos:
            c.execute("INSERT INTO app.rol_permiso VALUES (%s,%s) ON CONFLICT DO NOTHING", (rol_id, p))
    auditar(u, "rol_permisos", "rol", rol_id,
            antes={"permisos": sorted(antes)}, despues={"permisos": sorted(nuevos)}, ip=ip_de(request))
    return RedirectResponse(f"/roles?msg=Permisos de «{rol_id}» actualizados "
                            f"({len(antes)} → {len(nuevos)}).", 303)


# ---------------------------------------------------------------- auditoria
@app.get("/auditoria", response_class=HTMLResponse)
def ver_auditoria(request: Request, u=Depends(requiere("auditoria.ver"))):
    filas = todos("""SELECT * FROM app.auditoria ORDER BY momento DESC LIMIT 200""")
    return plantillas.TemplateResponse(request, "auditoria.html", ctx(request, u, filas=filas))


# ---------------------------------------------------------------- placeholders
@app.get("/reportes", response_class=HTMLResponse)
def ver_reportes(request: Request, u=Depends(requiere("reportes.ver"))):
    filas = todos("""SELECT r.*, un.nombre AS unidad_nombre,
                     (SELECT count(*) FROM alze.validacion v
                      WHERE v.reporte_id=r.reporte_id AND v.nivel='error' AND NOT v.resuelta) AS errores
                     FROM alze.reporte r JOIN alze.dim_unidad un ON un.unidad_id=r.unidad_id
                     WHERE (%s::text IS NULL OR r.unidad_id = %s::text)
                     ORDER BY r.fecha DESC, r.unidad_id""", (ambito(u), ambito(u)))
    return plantillas.TemplateResponse(request, "reportes.html", ctx(request, u, filas=filas))


@app.get("/catalogos", response_class=HTMLResponse)
def ver_catalogos(request: Request, u=Depends(requiere("catalogos.ver"))):
    datos = []
    for clave, c in CATALOGOS.items():
        if c.get("permiso_ver", "catalogos.ver") not in u["permisos"]:
            continue
        n = uno(f"SELECT count(*) c FROM {c['tabla']}")["c"]
        datos.append({"clave": clave, "nombre": c["titulo"], "tabla": c["tabla"],
                      "desc": c["desc"][:110], "filas": n})
    # Plan de alertas, fase 1: «la fecha de nacimiento cambia entre hojas» (V8b) no es de la hoja sino de la parvada.
    # Salía en 372 hojas (1,657 marcas al 21-dic) y le pedía a quien coteja arreglar algo que no está en el papel.
    # Aquí se ve UNA vez por sección y caseta, que es donde se arregla (censo de parvadas).
    try:
        nacimiento = todos("""
            SELECT un.nombre unidad, v.fila_etiqueta caseta, count(DISTINCT v.reporte_id) hojas,
                   min(r.fecha) desde, max(r.fecha) hasta
            FROM alze.validacion v JOIN alze.reporte r ON r.reporte_id = v.reporte_id
            JOIN alze.dim_unidad un ON un.unidad_id = r.unidad_id
            WHERE v.regla = 'V8b' AND NOT v.resuelta AND v.nivel <> 'ok'
              AND (%s::text IS NULL OR r.unidad_id = %s::text)
            GROUP BY un.nombre, v.fila_etiqueta ORDER BY un.nombre, v.fila_etiqueta""", (ambito(u), ambito(u)))
    except Exception:
        nacimiento = None
    return plantillas.TemplateResponse(request, "catalogos.html", ctx(request, u, catalogos=datos,
                                                                      nacimiento=nacimiento))


@app.get("/manual", response_class=HTMLResponse)
def ver_manual(request: Request, u=Depends(sesion_requerida)):
    return plantillas.TemplateResponse(request, "manual.html", ctx(request, u))


# ===================================================================== A5
# CATALOGOS ADMINISTRABLES
#
# Un solo editor generico manejado por metadatos, en vez de ocho pantallas
# escritas a mano. Los nombres de tabla y columna salen SIEMPRE de este
# registro —nunca de la peticion— asi que no hay superficie de inyeccion;
# los valores van parametrizados.
# =====================================================================

CATALOGOS = {
    "menu": {
        "tabla": "app.menu_entrada", "pk": ["clave"], "titulo": "Menú de la aplicación",
        "desc": "Qué entradas tiene el menú, en qué grupo y en qué orden. Un grupo con una sola entrada "
                "se muestra como enlace directo. Sin permiso, la ve cualquiera con sesión. Si se desactivan "
                "todas, la aplicación usa un menú de respaldo y lo avisa.",
        "orden": "grupo_orden, orden",
        "permiso_ver": "config.ver", "permiso_editar": "config.editar",
        "cols": [
            ("clave", "Clave", "texto", None, False),
            ("grupo", "Grupo", "texto", None, True),
            ("grupo_orden", "Orden del grupo", "entero", None, True),
            ("texto", "Texto", "texto", None, True),
            ("ruta", "Ruta", "texto", None, True),
            ("permiso", "Permiso", "fk", "app.permiso:permiso:descripcion", True),
            ("orden", "Orden", "entero", None, True),
            ("activa", "Activa", "booleano", None, True),
        ]},
    "unidades": {
        "tabla": "alze.dim_unidad", "pk": ["unidad_id"], "titulo": "Unidades productivas",
        "desc": "Las 13 unidades. La capacidad es de diseño, no inventario real.",
        "orden": "unidad_id",
        "cols": [
            ("unidad_id", "Código", "texto", None, False),
            ("nombre", "Nombre", "texto", None, True),
            ("tipo", "Tipo", "opcion", "produccion|crianza|desarrollo|crianza_desarrollo", True),
            ("ubicacion", "Ubicación", "texto", None, True),
            ("municipio", "Municipio", "texto", None, True),
            ("capacidad_aves", "Capacidad", "entero", None, True),
            ("activa", "Activa", "booleano", None, True),
        ]},
    "casetas": {
        "tabla": "alze.dim_caseta", "pk": ["caseta_id"], "titulo": "Casetas",
        "desc": "Casetas FÍSICAS, sin decimal. Dos parvadas (1 y 1.1) comparten la misma caseta y la misma capacidad. "
                "Aquí se corrigen las capacidades de S06 y S08 que el censo contradice (P-22).",
        "orden": "caseta_id",
        "cols": [
            ("caseta_id", "Código", "texto", None, False),
            ("unidad_id", "Unidad", "fk", "alze.dim_unidad:unidad_id:nombre", True),
            ("caseta", "Caseta", "texto", None, True),
            ("capacidad_aves", "Capacidad", "entero", None, True),
        ]},
    "razas": {
        "tabla": "alze.dim_raza", "pk": ["raza"], "titulo": "Genéticas",
        "desc": "El color del huevo se DERIVA de aquí. Nunca se captura en los reportes.",
        "orden": "raza",
        "cols": [
            ("raza", "Clave", "texto", None, False),
            ("nombre", "Nombre", "texto", None, True),
            ("color_huevo", "Color", "opcion", "blanco|rojo", True),
            ("sistema_guia", "Sistema", "opcion", "jaula|libre_de_jaulas", True),
            ("fuente_estandar", "Fuente del estándar", "texto", None, True),
            ("en_operacion", "En operación", "booleano", None, True),
            ("notas", "Notas", "texto", None, True),
        ]},
    "alimentos": {
        "tabla": "alze.dim_tipo_alimento", "pk": ["tipo_alimento"], "titulo": "Tipos de alimento",
        "desc": "Fases de alimentación. El alias es cómo lo escribe el encargado en el papel.",
        "orden": "orden",
        "cols": [
            ("tipo_alimento", "Clave", "texto", None, False),
            ("nombre", "Nombre", "texto", None, True),
            ("etapa", "Etapa", "opcion", "crianza|desarrollo|postura", True),
            ("orden", "Orden", "entero", None, True),
            ("alias_campo", "Alias en campo", "texto", None, True),
        ]},
    "envases": {
        "tabla": "alze.dim_envase", "pk": ["tipo_envase"], "titulo": "Envases",
        "desc": "«Rinde cajas» es para el cuadre contra producción: cono = 10, cinta = 85.",
        "orden": "tipo_envase",
        "cols": [
            ("tipo_envase", "Clave", "texto", None, False),
            ("nombre", "Nombre", "texto", None, True),
            ("rinde_cajas", "Rinde cajas", "decimal", None, True),
            ("notas", "Notas", "texto", None, True),
        ]},
    "silos": {
        "tabla": "alze.dim_silo", "pk": ["silo_id"], "titulo": "Silos",
        "desc": "El alimento pertenece al silo, no a la caseta. Varias casetas comparten silo (P-16/P-17).",
        "orden": "silo_id",
        "cols": [
            ("silo_id", "Código", "texto", None, False),
            ("unidad_id", "Unidad", "fk", "alze.dim_unidad:unidad_id:nombre", True),
            ("numero", "Número", "entero", None, True),
            ("capacidad_kg", "Capacidad kg", "decimal", None, True),
        ]},
    "parvadas": {
        "tabla": "alze.parvada", "pk": ["parvada_id"], "titulo": "Censo de parvadas",
        "desc": "La unidad de análisis del sistema. Aquí se cierran las fechas de ingreso y las aves alojadas (P-01b). "
                "Sin raza, los indicadores de esa parvada salen como «sin referencia» — nunca se asume la mayoritaria.",
        "orden": "parvada_id", "permiso_ver": "parvadas.ver", "permiso_editar": "parvadas.editar",
        "cols": [
            ("parvada_id", "Parvada", "texto", None, False),
            ("caseta_id", "Caseta", "texto", None, False),
            ("etiqueta_reporte", "En el papel", "texto", None, False),
            ("raza", "Raza", "fk", "alze.dim_raza:raza:nombre", True),
            ("fecha_nacimiento", "Nacimiento", "fecha", None, True),
            ("fecha_ingreso", "Ingreso", "fecha", None, True),
            ("aves_alojadas", "Aves alojadas", "entero", None, True),
            ("estado", "Estado", "opcion", "crianza|desarrollo|postura|desechada|vacia|por_confirmar", True),
            ("origen", "Origen", "opcion", "deducido|confirmado|sin_dato", True),
            ("estado_dato", "Dato", "opcion", "provisional|validado|pendiente", True),
            ("observaciones", "Observaciones", "texto", None, True),
        ]},
    "estandares": {
        "tabla": "alze.estandar", "pk": ["raza", "semana"], "titulo": "Curvas de estándar",
        "desc": "La llave es (raza, semana): una sola curva no sirve para las tres genéticas. "
                "La curva de Hy-Line W-80 cubre el 96.9% de la capacidad de postura (P-03).",
        "orden": "raza, semana", "permiso_ver": "estandares.ver", "permiso_editar": "estandares.editar",
        "cols": [
            ("raza", "Raza", "fk", "alze.dim_raza:raza:nombre", False),
            ("semana", "Semana", "entero", None, False),
            ("pct_postura", "% postura", "decimal", None, True),
            ("pct_postura_min", "% mín", "decimal", None, True),
            ("pct_postura_max", "% máx", "decimal", None, True),
            ("peso_huevo_g", "Peso huevo g", "decimal", None, True),
            ("consumo_g_ave_dia", "Consumo g/ave/día", "decimal", None, True),
            ("conversion_kg_kg", "Conversión", "decimal", None, True),
            ("viabilidad_pct", "% viabilidad", "decimal", None, True),
            ("peso_corporal_g", "Peso corporal g", "entero", None, True),
            ("fuente", "Fuente", "texto", None, True),
        ]},
    "validaciones": {
        "tabla": "app.regla_validacion", "pk": ["codigo"], "titulo": "Validaciones",
        "desc": "Las reglas que revisan cada hoja y el texto que ve quien coteja al pararse en la "
                "celda marcada («qué hacer»). Se apagan y se ajustan aquí, sin tocar código.",
        "orden": "orden, codigo", "permiso_ver": "validaciones.ver",
        "permiso_editar": "validaciones.editar",
        "cols": [
            ("codigo", "Código", "texto", None, False),
            ("nombre", "Nombre", "texto", None, True),
            ("bloque", "Bloque", "texto", None, False),
            ("nivel", "Nivel", "opcion", "error|warn", True),
            ("origen", "Origen (da el color)", "fk", "app.color_marca:clave:nombre", True),
            ("activa", "Activa", "booleano", None, True),
            ("que_hacer", "Qué hacer (lo ve quien coteja)", "texto", None, True),
            ("descripcion", "Descripción", "texto", None, True),
        ]},
    "colores": {
        "tabla": "app.color_marca", "pk": ["clave"], "titulo": "Colores de las marcas",
        "desc": "El color, la figura y el texto de cada marca del cotejo: lectura dudosa, no cuadra, fuera de rango, "
                "lo que no deja firmar. Cada regla dice su origen en Validaciones. Si se cambia un color, hay que "
                "volver a comprobar que se distinga con daltonismo (manual, sección Colores).",
        "orden": "orden, clave", "permiso_ver": "validaciones.ver", "permiso_editar": "validaciones.editar",
        "cols": [
            ("clave", "Clave", "texto", None, False),
            ("nombre", "Nombre en pantalla", "texto", None, True),
            ("color", "Color (#rrggbb)", "texto", None, True),
            ("fondo", "Fondo de la casilla", "texto", None, True),
            ("texto_color", "Color del texto", "texto", None, True),
            ("simbolo", "Símbolo", "texto", None, True),
            ("forma", "Figura", "opcion", "circulo|triangulo|cuadro|candado|serie", True),
            ("orden", "Orden (el menor manda)", "entero", None, True),
            ("detiene_firma", "Detiene la firma", "booleano", None, True),
            ("en_casilla", "Se pinta en la casilla", "booleano", None, True),
            ("descripcion", "Qué quiere decir", "texto", None, True),
        ]},
    "recorrido": {
        "tabla": "app.recorrido_paso", "pk": ["pantalla", "orden"], "titulo": "Recorrido guiado",
        "desc": "Los pasos del botón «¿Cómo se usa?» de la pantalla de cotejo: título, texto y dónde se detiene. "
                "En el texto, {lectura}, {papel}, {rango} y {firma} se pintan con la figura y el nombre de Colores "
                "de las marcas; **así** va en negritas. Al cambiar un texto, el recorrido se vuelve a abrir solo una "
                "vez a cada persona (si ayuda.recorrido_solo está en «sí»).",
        "orden": "pantalla, orden", "permiso_ver": "validaciones.ver", "permiso_editar": "validaciones.editar",
        "cols": [
            ("pantalla", "Pantalla", "opcion", "cotejo", True),
            ("orden", "Orden", "entero", None, True),
            ("donde", "Dónde se detiene", "opcion", "centro|faltan|colores|casilla|foto|historia|firma", True),
            ("titulo", "Título", "texto", None, True),
            ("texto", "Texto", "texto", None, True),
            ("activo", "Activo", "booleano", None, True),
        ]},
    "causas": {
        "tabla": "app.causa_resolucion", "pk": ["clave"], "titulo": "Causas para cerrar una marca",
        "desc": "Por qué se cierra una marca del cotejo. «Sirve para» dice a qué colores aplica (lectura, papel, "
                "rango, separados por espacio). La clave la usa el sistema y no se cambia; el nombre, sí.",
        "orden": "orden, clave", "permiso_ver": "validaciones.ver", "permiso_editar": "validaciones.editar",
        "cols": [
            ("clave", "Clave", "texto", None, False),
            ("nombre", "Nombre en el botón", "texto", None, True),
            ("aplica_a", "Sirve para (lectura papel rango)", "texto", None, True),
            ("exige_nota", "Pide nota", "booleano", None, True),
            ("sirve_ilegible", "Sirve en una casilla «?»", "booleano", None, True),
            ("al_corregir", "Se pone sola al corregir la casilla", "booleano", None, True),
            ("orden", "Orden", "entero", None, True),
            ("activa", "Activa", "booleano", None, True),
            ("descripcion", "Qué quiere decir", "texto", None, True),
        ]},
    "motivos_reapertura": {
        "tabla": "app.motivo_reapertura", "pk": ["clave"], "titulo": "Motivos para reabrir una hoja firmada",
        "desc": "Al reabrir una hoja firmada se elige uno de estos motivos y además se escribe qué pasó.",
        "orden": "orden, clave", "permiso_ver": "validaciones.ver", "permiso_editar": "validaciones.editar",
        "cols": [
            ("clave", "Clave", "texto", None, False),
            ("nombre", "Motivo", "texto", None, True),
            ("orden", "Orden", "entero", None, True),
            ("activa", "Activo", "booleano", None, True),
        ]},
}


def _cat(clave):
    c = CATALOGOS.get(clave)
    if not c:
        raise HTTPException(404, detail="Ese catálogo no existe.")
    return c


def _opciones_fk(spec):
    tabla, col_id, col_txt = spec.split(":")
    return todos(f"SELECT {col_id} AS id, {col_txt} AS txt FROM {tabla} ORDER BY {col_id}")


def _convertir(tipo, valor):
    """Texto del formulario -> valor tipado. Cadena vacia siempre es NULL."""
    v = (valor or "").strip()
    if v == "":
        return None
    if tipo == "entero":
        return int(v)
    if tipo == "decimal":
        return float(v)
    if tipo == "booleano":
        return v in ("true", "1", "on", "si")
    return v


@app.get("/catalogos/{clave}", response_class=HTMLResponse)
def ver_catalogo(clave: str, request: Request, u=Depends(sesion_requerida)):
    c = _cat(clave)
    if c.get("permiso_ver", "catalogos.ver") not in u["permisos"]:
        raise HTTPException(403, detail=f"Requiere el permiso «{c.get('permiso_ver','catalogos.ver')}».")
    cols = [x[0] for x in c["cols"]]
    filas = todos(f"SELECT {','.join(cols)} FROM {c['tabla']} ORDER BY {c['orden']} LIMIT 500")
    total = uno(f"SELECT count(*) n FROM {c['tabla']}")["n"]
    fks = {n: _opciones_fk(op) for n, _, t, op, _ in c["cols"] if t == "fk"}
    return plantillas.TemplateResponse(request, "catalogo.html", ctx(
        request, u, clave=clave, c=c, filas=filas, fks=fks, total=total,
        puede_editar=c.get("permiso_editar", "catalogos.editar") in u["permisos"]))


@app.post("/catalogos/{clave}")
async def guardar_catalogo(clave: str, request: Request, u=Depends(sesion_requerida)):
    c = _cat(clave)
    permiso = c.get("permiso_editar", "catalogos.editar")
    if permiso not in u["permisos"]:
        raise HTTPException(403, detail=f"Requiere el permiso «{permiso}».")
    d = await request.form()
    accion = d.get("accion")
    tabla, pk = c["tabla"], c["pk"]
    editables = {n: (t, op) for n, _, t, op, ed in c["cols"] if ed}
    todas = {n: (t, op) for n, _, t, op, _ in c["cols"]}

    try:
        if accion == "editar":
            llave = {k: d.get(f"pk_{k}") for k in pk}
            antes = uno(f"SELECT * FROM {tabla} WHERE " +
                        " AND ".join(f"{k}=%s" for k in pk), tuple(llave.values()))
            if not antes:
                return RedirectResponse(f"/catalogos/{clave}?msg=No se encontró el registro.", 303)
            sets, vals, despues = [], [], {}
            for campo, (tipo, _) in editables.items():
                if f"campo_{campo}" not in d:
                    continue
                v = _convertir(tipo, d.get(f"campo_{campo}"))
                if v != antes.get(campo):
                    sets.append(f"{campo}=%s"); vals.append(v); despues[campo] = str(v)
            if not sets:
                return RedirectResponse(f"/catalogos/{clave}?msg=No hubo cambios.", 303)
            ejecutar(f"UPDATE {tabla} SET {','.join(sets)} WHERE " +
                     " AND ".join(f"{k}=%s" for k in pk), tuple(vals) + tuple(llave.values()))
            auditar(u, "catalogo_editar", c["tabla"], "|".join(str(x) for x in llave.values()),
                    antes={k: str(antes.get(k)) for k in despues}, despues=despues, ip=ip_de(request))
            msg = f"{len(despues)} campo(s) actualizados."

        elif accion == "crear":
            campos, vals = [], []
            for campo, (tipo, _) in todas.items():
                if f"campo_{campo}" in d:
                    campos.append(campo); vals.append(_convertir(tipo, d.get(f"campo_{campo}")))
            faltan = [k for k in pk if k not in campos or vals[campos.index(k)] in (None, "")]
            if faltan:
                return RedirectResponse(f"/catalogos/{clave}?msg=Falta la llave: {', '.join(faltan)}", 303)
            ejecutar(f"INSERT INTO {tabla} ({','.join(campos)}) "
                     f"VALUES ({','.join(['%s'] * len(campos))})", tuple(vals))
            llave = "|".join(str(vals[campos.index(k)]) for k in pk)
            auditar(u, "catalogo_crear", c["tabla"], llave,
                    despues={k: str(v) for k, v in zip(campos, vals)}, ip=ip_de(request))
            msg = "Registro creado."
        else:
            msg = "Acción no reconocida."
    except psycopg.errors.UniqueViolation:
        msg = "Ya existe un registro con esa llave."
    except psycopg.errors.ForeignKeyViolation as e:
        msg = "Hay una referencia que no existe: " + str(e).splitlines()[0][:120]
    except psycopg.errors.CheckViolation as e:
        msg = "Un valor no cumple las reglas de la tabla: " + str(e).splitlines()[0][:120]
    except (ValueError, TypeError):
        msg = "Un valor no tiene el formato correcto."
    return RedirectResponse(f"/catalogos/{clave}?msg={msg}", 303)


# ===================================================================== A6
# IMPORTADOR DE CATALOGOS
#
# Toda importacion se SIMULA primero. La simulacion no es una revision
# aproximada: corre el INSERT/UPDATE de verdad dentro de una transaccion
# con savepoints y al final hace ROLLBACK. Lo que dice que va a pasar es
# exactamente lo que pasa, restricciones CHECK y llaves foraneas incluidas.
# =====================================================================
import csv as _csv
import io as _io


def _leer_archivo(nombre: str, contenido: bytes) -> tuple[list[dict], str | None]:
    """Devuelve (filas, error). Acepta CSV y XLSX."""
    bajo = (nombre or "").lower()
    if bajo.endswith(".csv") or bajo.endswith(".txt"):
        for codificacion in ("utf-8-sig", "latin-1"):
            try:
                texto = contenido.decode(codificacion)
                break
            except UnicodeDecodeError:
                continue
        else:
            return [], "No se pudo leer el archivo: codificación desconocida."
        muestra = texto[:4096]
        try:
            dialecto = _csv.Sniffer().sniff(muestra, delimiters=",;\t|")
        except _csv.Error:
            dialecto = _csv.excel
        lector = _csv.DictReader(_io.StringIO(texto), dialect=dialecto)
        return [{(k or "").strip(): (v.strip() if isinstance(v, str) else v)
                 for k, v in f.items()} for f in lector], None

    if bajo.endswith(".xlsx"):
        try:
            from openpyxl import load_workbook
        except ImportError:
            return [], "Falta la biblioteca para leer Excel en el servidor."
        try:
            libro = load_workbook(_io.BytesIO(contenido), read_only=True, data_only=True)
        except Exception as exc:
            return [], f"No se pudo abrir el Excel: {str(exc)[:120]}"
        hoja = libro.active
        renglones = hoja.iter_rows(values_only=True)
        try:
            encabezado = [str(x).strip() if x is not None else "" for x in next(renglones)]
        except StopIteration:
            return [], "El archivo está vacío."
        filas = []
        for r in renglones:
            if all(x is None or str(x).strip() == "" for x in r):
                continue
            filas.append({encabezado[i]: (str(v).strip() if v is not None else None)
                          for i, v in enumerate(r) if i < len(encabezado) and encabezado[i]})
        return filas, None

    return [], "Formato no soportado. Usa .csv o .xlsx"


def _procesar_importacion(clave: str, filas: list[dict], aplicar: bool):
    """Corre la importacion de verdad y hace ROLLBACK si es simulacion."""
    c = _cat(clave)
    tabla, pk = c["tabla"], c["pk"]
    tipos = {n: t for n, _, t, _, _ in c["cols"]}
    editables = [n for n, _, _, _, ed in c["cols"] if ed]
    conocidas = set(tipos)

    resumen = {"leidas": len(filas), "insertadas": 0, "actualizadas": 0,
               "sin_cambio": 0, "rechazadas": 0}
    detalle, ignoradas = [], set()

    with psycopg.connect(DSN, row_factory=dict_row) as cn:
        with cn.cursor() as cur:
            for i, fila in enumerate(filas, start=2):
                ignoradas |= {k for k in fila if k and k not in conocidas}
                try:
                    llave = {}
                    for k in pk:
                        v = fila.get(k)
                        if v in (None, ""):
                            raise ValueError(f"falta la llave «{k}»")
                        llave[k] = _convertir(tipos[k], str(v))

                    datos = {}
                    for campo in editables:
                        if campo in fila:
                            datos[campo] = _convertir(tipos[campo], fila[campo])

                    cur.execute("SAVEPOINT sp")
                    cond = " AND ".join(f"{k}=%s" for k in pk)
                    cur.execute(f"SELECT * FROM {tabla} WHERE {cond}", tuple(llave.values()))
                    existente = cur.fetchone()

                    if existente:
                        cambios = {k: v for k, v in datos.items() if v != existente.get(k)}
                        if cambios:
                            cur.execute(
                                f"UPDATE {tabla} SET {','.join(f'{k}=%s' for k in cambios)} "
                                f"WHERE {cond}",
                                tuple(cambios.values()) + tuple(llave.values()))
                            resumen["actualizadas"] += 1
                            detalle.append({"fila": i, "llave": "|".join(map(str, llave.values())),
                                            "accion": "actualiza",
                                            "nota": ", ".join(sorted(cambios))})
                        else:
                            resumen["sin_cambio"] += 1
                    else:
                        completo = {**llave, **datos}
                        cur.execute(
                            f"INSERT INTO {tabla} ({','.join(completo)}) "
                            f"VALUES ({','.join(['%s'] * len(completo))})",
                            tuple(completo.values()))
                        resumen["insertadas"] += 1
                        detalle.append({"fila": i, "llave": "|".join(map(str, llave.values())),
                                        "accion": "inserta", "nota": ""})
                    cur.execute("RELEASE SAVEPOINT sp")

                except Exception as exc:
                    try:
                        cur.execute("ROLLBACK TO SAVEPOINT sp")
                    except Exception:
                        pass
                    resumen["rechazadas"] += 1
                    motivo = str(exc).splitlines()[0]
                    for ruido in ("DETAIL:", "LINE 1:", "CONTEXT:"):
                        motivo = motivo.split(ruido)[0]
                    detalle.append({"fila": i,
                                    "llave": "|".join(str(fila.get(k, "?")) for k in pk),
                                    "accion": "rechaza", "nota": motivo.strip()[:160]})
        if aplicar and resumen["rechazadas"] == 0:
            cn.commit()
            resumen["aplicado"] = True
        else:
            cn.rollback()
            resumen["aplicado"] = False

    resumen["ignoradas"] = sorted(ignoradas)
    return resumen, detalle


@app.get("/catalogos/{clave}/importar", response_class=HTMLResponse)
def form_importar(clave: str, request: Request, u=Depends(sesion_requerida)):
    c = _cat(clave)
    permiso = "estandares.importar" if clave == "estandares" else "catalogos.importar"
    if permiso not in u["permisos"]:
        raise HTTPException(403, detail=f"Requiere el permiso «{permiso}».")
    previas = todos("""SELECT i.*, us.usuario FROM app.importacion i
                       LEFT JOIN app.usuario us ON us.usuario_id=i.usuario_id
                       WHERE i.tabla=%s ORDER BY i.momento DESC LIMIT 10""", (c["tabla"],))
    return plantillas.TemplateResponse(request, "importar.html", ctx(
        request, u, clave=clave, c=c, resumen=None, detalle=None, previas=previas,
        importacion_id=None, columnas=[x[0] for x in c["cols"]]))


@app.post("/catalogos/{clave}/importar", response_class=HTMLResponse)
async def hacer_importar(clave: str, request: Request, u=Depends(sesion_requerida)):
    c = _cat(clave)
    permiso = "estandares.importar" if clave == "estandares" else "catalogos.importar"
    if permiso not in u["permisos"]:
        raise HTTPException(403, detail=f"Requiere el permiso «{permiso}».")
    d = await request.form()
    modo = d.get("modo", "simulacion")
    filas, error = [], None

    if modo == "aplicar" and d.get("importacion_id"):
        prev = uno("SELECT * FROM app.importacion WHERE importacion_id=%s",
                   (int(d["importacion_id"]),))
        if not prev or prev["tabla"] != c["tabla"]:
            error = "No se encontró la simulación previa. Vuelve a subir el archivo."
        else:
            filas = prev["datos"] or []
            nombre = prev["archivo"]
    else:
        modo = "simulacion"
        subido = d.get("archivo")
        if not subido or not getattr(subido, "filename", ""):
            error = "Elige un archivo."
        else:
            nombre = subido.filename
            filas, error = _leer_archivo(nombre, await subido.read())
            if not error and not filas:
                error = "El archivo no tiene renglones de datos."

    if error:
        previas = todos("""SELECT i.*, us.usuario FROM app.importacion i
                           LEFT JOIN app.usuario us ON us.usuario_id=i.usuario_id
                           WHERE i.tabla=%s ORDER BY i.momento DESC LIMIT 10""", (c["tabla"],))
        return plantillas.TemplateResponse(request, "importar.html", ctx(
            request, u, clave=clave, c=c, resumen=None, detalle=None, error=error,
            previas=previas, importacion_id=None,
            columnas=[x[0] for x in c["cols"]]), status_code=400)

    resumen, detalle = _procesar_importacion(clave, filas, aplicar=(modo == "aplicar"))

    fila = uno("""INSERT INTO app.importacion
        (tabla,archivo,filas_leidas,filas_insertadas,filas_actualizadas,filas_rechazadas,
         detalle_rechazos,modo,usuario_id,datos)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING importacion_id""",
        (c["tabla"], nombre, resumen["leidas"], resumen["insertadas"],
         resumen["actualizadas"], resumen["rechazadas"], json.dumps(detalle[:300]),
         modo, u["usuario_id"],
         json.dumps(filas) if modo == "simulacion" else None))

    auditar(u, f"importacion_{modo}", c["tabla"], nombre,
            despues={k: v for k, v in resumen.items() if k != "ignoradas"}, ip=ip_de(request))

    previas = todos("""SELECT i.*, us.usuario FROM app.importacion i
                       LEFT JOIN app.usuario us ON us.usuario_id=i.usuario_id
                       WHERE i.tabla=%s ORDER BY i.momento DESC LIMIT 10""", (c["tabla"],))
    return plantillas.TemplateResponse(request, "importar.html", ctx(
        request, u, clave=clave, c=c, resumen=resumen, detalle=detalle, modo=modo,
        archivo=nombre, previas=previas, importacion_id=fila["importacion_id"],
        columnas=[x[0] for x in c["cols"]]))


# ===================================================================== B3
# PANTALLA DE VALIDACION
#
# Control de Produccion compara la foto contra la captura, corrige lo que
# se leyo mal y dictamina. Solo su firma convierte un dato provisional en
# dato real.
#
# Decision documentada: las correcciones se escriben sobre la capa CRUDA,
# porque lo que se esta corrigiendo es la transcripcion, no el calculo. El
# valor anterior queda en alze.correccion, asi que la cadena de defensa
# indicador -> hecho -> transcripcion -> foto sigue completa. Tras corregir
# se vuelve a normalizar y a validar automaticamente.
# =====================================================================
import sys as _sys

_sys.path.insert(0, RAIZ)
import marcas  # noqa: E402  colores por origen y lo que falta para firmar (plan de alertas, fase 1)

BLOQUES = {
    "produccion": {
        "tabla": "alze.raw_produccion", "etiqueta": "etiqueta_caseta", "titulo": "Producción",
        "cols": [("blanco_cajas", "Bueno cajas"), ("blanco_restos", "Bueno restos"),
                 ("roto1_cajas", "Roto1 cajas"), ("roto1_restos", "Roto1 restos"),
                 ("roto2_cajas", "Roto2 cajas"), ("roto2_restos", "Roto2 restos"),
                 ("manchado_cajas", "Manch. cajas"), ("manchado_restos", "Manch. restos"),
                 ("fragil1_cajas", "Frágil1 cajas"), ("fragil1_restos", "Frágil1 restos"),
                 ("fragil2_cajas", "Frágil2 cajas"), ("fragil2_restos", "Frágil2 restos"),
                 ("yema_cajas", "Yema cajas"), ("yema_restos", "Yema restos"),
                 ("b1_cajas", "B1 cajas"), ("b1_restos", "B1 restos"),
                 ("extra_cajas", "Extra cajas"), ("extra_restos", "Extra restos"),
                 ("total_cajas", "TOTAL cajas"), ("total_restos", "TOTAL restos"),
                 ("pct_prod", "% prod")]},
    "existencia": {
        "tabla": "alze.raw_existencia", "etiqueta": "etiqueta_caseta", "titulo": "Existencia de aves",
        "cols": [("edad", "Edad"), ("ex_inicial", "Ex. inicial"), ("entradas", "Entradas"),
                 ("mortalidad", "Mortalidad"), ("salidas", "Salidas"),
                 ("ex_final", "Ex. final"), ("pct_mor", "% mor")]},
    "alimento": {
        "tabla": "alze.raw_alimento", "etiqueta": "etiqueta_caseta", "titulo": "Alimento",
        "cols": [("ex_inicial", "Ex. inicial"), ("entrada", "Entrada"), ("consumo", "Consumo"),
                 ("ex_final", "Ex. final"), ("tipo_alimento", "Tipo"), ("tinta", "Tinta"),
                 ("es_silo", "¿Es silo?")]},
    "envases": {
        "tabla": "alze.raw_envases", "etiqueta": "etiqueta_envase", "titulo": "Envases",
        "cols": [("ex_inicial", "Ex. inicial"), ("recibido", "Recibido"),
                 ("consumo", "Consumo"), ("ex_final", "Ex. final")]},
}


def _reprocesar(reporte_id):
    """Vuelve a normalizar y validar. Una sola versión: la que usa también la lectura."""
    import interprete
    return interprete.reprocesar(reporte_id)


def _marcas_de_hojas(filas, estricto=False):
    """
    Pone en cada hoja de la bandeja lo que falta para firmar y cuántos puntos hay de cada color, con el MISMO _dudas
    de la grilla: una consulta por tabla para todas las hojas, no una por hoja. Así el globito de la bandeja y el de la
    hoja no pueden decir cosas distintas.
    """
    ids = [f["reporte_id"] for f in filas]
    cat, _ = _catalogo_marcas()
    vacio = {"cuenta": {k: 0 for k in (*marcas.EN_CASILLA, marcas.GRIS)}, "faltan": 0}
    if not ids:
        return
    crudos = {}
    for clave, b in BLOQUES.items():
        cols = [c[0] for c in b["cols"]]
        for r in todos(f"SELECT reporte_id, fila, {b['etiqueta']} etiqueta, {','.join(cols)} "
                       f"FROM {b['tabla']} WHERE reporte_id = ANY(%s) ORDER BY reporte_id, fila", (ids,)):
            crudos.setdefault(r["reporte_id"], {}).setdefault(clave, []).append(r)
    vals = {}
    # las «?» cerradas con su causa también se leen: son las que le dicen a _dudas que esa casilla ya no cuenta
    for v in todos("""SELECT * FROM alze.validacion WHERE reporte_id = ANY(%s) AND nivel <> 'ok'
                        AND (NOT resuelta OR regla = '?')""", (ids,)):
        vals.setdefault(v["reporte_id"], []).append(v)
    origenes = _origenes()
    for f in filas:
        bloques = {clave: {**b, "clave": clave, "filas": crudos.get(f["reporte_id"], {}).get(clave, [])}
                   for clave, b in BLOQUES.items()}
        try:
            d = _dudas(bloques, vals.get(f["reporte_id"], []), {}, "", cat=cat, origenes=origenes)
            f["cuenta"], f["faltan"] = d["cuenta"], d["faltan"]
        except Exception:
            # En la bandeja es presentación (falla abierta). Para firmar se llama con estricto=True: si no se puede
            # contar lo que falta, no se firma (falla cerrada).
            if estricto:
                raise
            f["cuenta"], f["faltan"] = dict(vacio["cuenta"]), 0


def _hojas_de_bandeja(desde, hasta, unidad=None, estricto=False):
    """
    Las hojas de la bandeja entre dos fechas, cada una con lo que falta para firmar («faltan», «cuenta») y si sigue
    pendiente. La usan la bandeja y el resumen de la mañana para quien coteja (alertas.py, fase 5 del plan de
    alertas): una sola consulta y un solo conteo, para que el mensaje y la pantalla no puedan decir cosas distintas.
    estricto=True para el mensaje: si no se puede contar lo que falta, no sale un número inventado (falla cerrada).
    """
    filas = todos("""
        SELECT r.reporte_id, r.unidad_id, un.nombre unidad, r.fecha, r.estado,
               r.n_casetas_leidas, r.cotejado_en, r.cotejado_por,
               COUNT(*) FILTER (WHERE v.nivel='error' AND NOT v.resuelta) errores,
               COUNT(*) FILTER (WHERE v.nivel='warn'  AND NOT v.resuelta) avisos,
               COUNT(*) FILTER (WHERE v.nivel='no_verificable' AND NOT v.resuelta) no_verif
        FROM alze.reporte r
        JOIN alze.dim_unidad un ON un.unidad_id = r.unidad_id
        LEFT JOIN alze.validacion v ON v.reporte_id = r.reporte_id
        WHERE r.fecha BETWEEN %s AND %s
          AND (%s::text IS NULL OR r.unidad_id = %s::text)
        GROUP BY r.reporte_id, r.unidad_id, un.nombre, r.fecha, r.estado,
                 r.n_casetas_leidas, r.cotejado_en, r.cotejado_por
        ORDER BY r.fecha, (r.estado='validado'), errores DESC, r.unidad_id
    """, (desde, hasta, unidad, unidad))
    _marcas_de_hojas(filas, estricto=estricto)
    for f in filas:
        f["pendiente"] = bool(f["estado"] != "validado" or f["faltan"])
    return filas


def _pendientes_fuera_de(desde, hasta, unidad=None):
    """Lo pendiente de otras fechas: se cuenta y se liga, para que nada se quede atrás (bandeja y resumen)."""
    return uno("""
        SELECT count(*) n, min(r.fecha) desde, max(r.fecha) hasta FROM alze.reporte r
        WHERE r.fecha NOT BETWEEN %s AND %s
          AND (%s::text IS NULL OR r.unidad_id = %s::text)
          AND (r.estado <> 'validado' OR EXISTS (
                SELECT 1 FROM alze.validacion v WHERE v.reporte_id = r.reporte_id
                  AND NOT v.resuelta AND v.nivel IN ('error','warn')))""",
        (desde, hasta, unidad, unidad))


@app.get("/validacion", response_class=HTMLResponse)
def cola_validacion(request: Request, semana: str = None, desde: str = None, hasta: str = None,
                    todo: str = "", u=Depends(requiere("reportes.ver"))):
    """
    Las dudas de la semana (desde el 9-nov-2026). Antes era una cola plana con
    todas las hojas de la historia; ahora trabaja con el mismo rango que
    /semana, agrupada por día, y por omisión enseña sólo lo que falta: hojas
    sin cotejar, con dudas abiertas o sin firmar. Lo pendiente de otras fechas
    no se esconde: se cuenta y se liga, para que nada se quede atrás.
    """
    r = _rango(semana, desde, hasta)
    ver_todo = todo == "1"
    filas = _hojas_de_bandeja(r["desde"], r["hasta"], ambito(u))
    por_dia = {x["fecha"]: x for x in todos(
        "SELECT * FROM alze.v_dia WHERE fecha BETWEEN %s AND %s", (r["desde"], r["hasta"]))}
    dias = []
    for i in range(r["dias"]):
        f = r["desde"] + _td(days=i)
        del_dia = [x for x in filas if x["fecha"] == f]
        d = por_dia.get(f) or {}
        if not del_dia and not d.get("sin_leer"):
            continue
        # primero las que no cuadran (ámbar): son las que piden a alguien que mire el papel
        del_dia.sort(key=lambda x: (x["estado"] == "validado", -x["cuenta"]["papel"], -x["faltan"], x["unidad_id"]))
        dias.append({
            "fecha": f, "nombre": DIAS_ES[f.weekday()], "total": len(del_dia),
            "hojas": [x for x in del_dia if ver_todo or x["pendiente"]],
            "pendientes": sum(1 for x in del_dia if x["pendiente"]),
            "sin_cotejar": sum(1 for x in del_dia if not x["cotejado_en"]),
            "dudas": sum(x["faltan"] for x in del_dia),
            "cerrado": bool(d.get("cerrado")), "sin_leer": d.get("sin_leer", 0) or 0,
            "hoy": f == r["hoy"], "futuro": f > r["hoy"]})
    otras = _pendientes_fuera_de(r["desde"], r["hasta"], ambito(u))
    tot = {"hojas": len(filas), "pendientes": sum(1 for x in filas if x["pendiente"]),
           "sin_cotejar": sum(1 for x in filas if not x["cotejado_en"]),
           "dudas": sum(x["faltan"] for x in filas),
           "firmadas": sum(1 for x in filas if x["estado"] == "validado")}
    return plantillas.TemplateResponse(request, "cola.html", ctx(
        request, u, rango=r, dias=dias, tot=tot, ver_todo=ver_todo, otras=otras,
        puede_cotejar="reportes.corregir" in u["permisos"],
        puede_firmar="reportes.validar" in u["permisos"]))


def _etiqueta_normal(texto):
    """«CASETA 1», «CAS. 1» y «1» son el mismo renglón; «TOTAL» y «CONO DF» se comparan tal cual."""
    from normalizador import etiqueta_caseta
    try:
        return (etiqueta_caseta(texto) or "").upper()
    except Exception:
        return str(texto or "").strip().upper()


def _catalogo_marcas():
    """
    Colores, figuras y textos de las marcas (app.color_marca, editable en Catálogos → Colores de las marcas).
    Es presentación: si la tabla no responde, se sigue con los de respaldo de marcas.py y la grilla lo avisa.
    """
    try:
        return marcas.catalogo_de(todos("SELECT * FROM app.color_marca")), False
    except Exception:
        return marcas.catalogo_de([]), True


def _causas():
    """
    app.causa_resolucion → lista de marcas.causas_de. Si la tabla no responde no se ofrece ninguna: sin causa no se
    cierra una marca a mano (falla cerrada); corregir la casilla sigue funcionando.
    """
    try:
        return marcas.causas_de(todos("SELECT * FROM app.causa_resolucion"))
    except Exception:
        return []


def _recorrido(pantalla):
    """
    Pasos del recorrido «¿Cómo se usa?» (app.recorrido_paso, Catálogos → Recorrido guiado) y si se abre solo.
    Es ayuda: si la tabla no responde, la pantalla sigue sin el botón (falla abierta). La versión es la huella de los
    textos, para que el recorrido se vuelva a abrir una vez cuando alguien los cambia.
    """
    try:
        pasos = todos("""SELECT orden, donde, titulo, texto FROM app.recorrido_paso
                         WHERE pantalla=%s AND activo ORDER BY orden""", (pantalla,))
    except Exception:
        return {"pasos": [], "version": "", "solo": False}
    huella = hashlib.sha256("\x1f".join(f"{p['donde']}\x1e{p['titulo']}\x1e{p['texto']}" for p in pasos)
                            .encode("utf-8")).hexdigest()[:12]
    try:
        solo = str(config("ayuda.recorrido_solo", "true") or "true").strip().lower() != "false"
    except Exception:
        solo = False
    return {"pasos": [dict(p) for p in pasos], "version": huella, "solo": solo}


def _exige_resolver():
    """cotejo.firma_exige_resolver. Es un control: sólo un «false» explícito lo apaga; vacío o ilegible, exige."""
    try:
        return str(config("cotejo.firma_exige_resolver", "true") or "true").strip().lower() != "false"
    except Exception:
        return True


def _faltan_hoja(reporte_id):
    """(faltan, cuenta) de una hoja, con el MISMO cálculo de la grilla y la bandeja. Si falla, truena: quien firma
    no puede seguir sin saber qué falta."""
    fila = {"reporte_id": reporte_id}
    _marcas_de_hojas([fila], estricto=True)
    return fila["faltan"], fila["cuenta"]


def _cifras_hoja(reporte_id):
    """Las cifras de la hoja tal como están en la capa cruda, por bloque y renglón: lo que se firma y se congela."""
    out = {}
    for clave, b in BLOQUES.items():
        cols = [c[0] for c in b["cols"]]
        out[clave] = [{k: (None if v is None else str(v)) for k, v in f.items()} for f in todos(
            f"SELECT fila, {b['etiqueta']} etiqueta, {','.join(cols)} FROM {b['tabla']} "
            f"WHERE reporte_id=%s ORDER BY fila", (reporte_id,))]
    return out


def _huella_foto(reporte_id):
    f = uno("SELECT string_agg(huella, ',' ORDER BY imagen_id) h FROM alze.imagen WHERE reporte_id=%s",
            (reporte_id,))
    return (f or {}).get("h")


def _ultima_firma(reporte_id):
    return uno("""SELECT * FROM alze.validacion_control WHERE reporte_id=%s AND resultado <> 'devuelto'
                  ORDER BY validado_en DESC LIMIT 1""", (reporte_id,))


def _origenes():
    """regla → origen (lectura | papel | rango | patron | catalogo), leído de app.regla_validacion.origen."""
    try:
        return {r["codigo"]: r["origen"] for r in todos(
            "SELECT codigo, origen FROM app.regla_validacion WHERE origen IS NOT NULL")}
    except Exception:
        return {}


def _dudas(bloques, validaciones, que_hacer, ayuda_ilegible, cat=None, origenes=None):
    """
    Cada duda abierta se cuelga de su celda, de su renglón o de su bloque, según lo que la regla pudo señalar (F17).
      celda  → "bloque|fila|campo"   fila → "bloque|fila"   bloque → "bloque"   general → []
    Las celdas «?» (ilegibles) también son duda, con el texto del parámetro cotejo.ayuda_ilegible.

    Desde el 21-dic-2026 (plan de alertas, fase 1) el color sale del ORIGEN de la regla y no de su nivel: azul la
    lectura dudosa, ámbar lo que no cuadra en el papel, magenta lo fuera de rango. La primera en ese orden manda
    (marcas.py). Lo que es del catálogo (V8b, fecha de nacimiento) no se pinta en la hoja: se cuenta aparte y se
    atiende en Catálogos. «No se pudo comprobar» queda en gris y no cuenta para firmar.
    """
    cat = cat or marcas.catalogo_de([])
    origenes = origenes if origenes is not None else {}
    renglon = {}
    for clave, b in bloques.items():
        for f in b["filas"]:
            renglon.setdefault((clave, _etiqueta_normal(f["etiqueta"])), f["fila"])
    etiquetas = {c[0]: c[1] for b in bloques.values() for c in b["cols"]}
    out = {"celda": {}, "fila": {}, "bloque": {}, "general": [], "del_catalogo": 0}
    # una casilla «?» que alguien cerró con «No se puede saber» (fase 2) ya no es duda: queda vacía, no en cero
    ilegibles_cerradas = {(v.get("bloque"), _etiqueta_normal(v.get("fila_etiqueta")), v.get("campo"))
                          for v in validaciones if v["regla"] == "?" and v.get("resuelta")}
    for v in validaciones:
        if v["nivel"] == "ok" or v.get("resuelta"):
            continue
        origen = marcas.origen_de(v["regla"], origenes)
        if origen not in marcas.EN_CASILLA:
            # catálogo (V8b) se atiende en Catálogos; un patrón (fase 4) nunca va en la casilla
            out["del_catalogo"] += origen == "catalogo"
            continue
        mensaje = v["mensaje"] or ""
        if v.get("campo") and v["campo"] in etiquetas:
            # la regla habla de la columna como la llama la base; el usuario la ve como la grilla
            mensaje = mensaje.replace(f"«{v['campo']}»", f"«{etiquetas[v['campo']]}»")
        no_corrio = v["nivel"] == "no_verificable"
        # esperado/hallado sólo cuando los dos dicen algo al usuario: R4 trae un 0 que no es un dato,
        # V8 trae días en una celda de semanas, V8b cuenta fechas, y R5 de un renglón trae True/False
        sin_cifras = (no_corrio or v["regla"] in ("R4", "V8", "V8b")
                      or str(v["valor_esperado"]) in ("True", "False") or str(v["valor_hallado"]) in ("True", "False"))
        d = {"id": v.get("validacion_id"), "regla": v["regla"], "nivel": v["nivel"], "mensaje": mensaje,
             "origen": origen, "nombre": "No se pudo comprobar" if no_corrio else cat.get(origen, {}).get("nombre"),
             "esperado": None if sin_cifras else v["valor_esperado"],
             "hallado": None if sin_cifras else v["valor_hallado"],
             # R5 compara dos lecturas, no una cuenta: «faltan/sobran» no tendría sentido ahí
             "dif": None if (sin_cifras or origen == "lectura") else marcas.diferencia(v["valor_esperado"],
                                                                                     v["valor_hallado"]),
             # si la regla no pudo correr no hay nada que hacer en esta hoja
             "que_hacer": None if no_corrio else que_hacer.get(v["regla"]), "entidad": v["entidad"]}
        bloque = v.get("bloque")
        if bloque not in bloques:
            out["general"].append(d)
            continue
        fila = None
        if v.get("fila_etiqueta") is not None:
            fila = renglon.get((bloque, _etiqueta_normal(v["fila_etiqueta"])))
        if fila is None:
            out["bloque"].setdefault(bloque, []).append(d)
        elif v.get("campo") and v["campo"] in [c[0] for c in bloques[bloque]["cols"]]:
            out["celda"].setdefault(f"{bloque}|{fila}|{v['campo']}", []).append(d)
        else:
            out["fila"].setdefault(f"{bloque}|{fila}", []).append(d)
    for clave, b in bloques.items():
        for f in b["filas"]:
            for c in b["cols"]:
                if f[c[0]] == "?" and (clave, _etiqueta_normal(f["etiqueta"]), c[0]) not in ilegibles_cerradas:
                    out["celda"].setdefault(f"{clave}|{f['fila']}|{c[0]}", []).insert(
                        0, {"regla": "?", "nivel": "ilegible", "mensaje": "Celda ilegible", "origen": "lectura",
                            "nombre": cat["lectura"]["nombre"], "esperado": None, "hallado": None, "dif": None,
                            "que_hacer": ayuda_ilegible, "entidad": None})
    clases = {}
    for grupo in ("celda", "fila", "bloque"):
        for k, lista in out[grupo].items():
            lista[:] = marcas.ordenar(lista, cat)
            clases[k] = marcas.clasificar(lista, cat)
    # lo general (sin bloque) también cuenta: cada uno es un punto por resolver
    out["general"] = marcas.ordenar(out["general"], cat)
    for i, d in enumerate(out["general"]):
        clases[f"general|{i}"] = marcas.clasificar([d], cat)
    out["origen"] = clases
    out["clase"] = {k: "m-" + c for k, c in clases.items()}
    r = marcas.resumen(clases, cat)
    out["cuenta"], out["faltan"] = r["cuenta"], r["faltan"]
    # compatibilidad: «abiertas» es lo que falta resolver para firmar
    out["abiertas"] = out["faltan"]
    return out


@app.get("/validacion/{reporte_id}", response_class=HTMLResponse)
def ver_validacion(reporte_id: str, request: Request, dia: str = None,
                  u=Depends(requiere("reportes.ver"))):
    rep = uno("""SELECT r.*, un.nombre unidad FROM alze.reporte r
                 JOIN alze.dim_unidad un ON un.unidad_id=r.unidad_id
                 WHERE r.reporte_id=%s""", (reporte_id,))
    if not rep:
        raise HTTPException(404, detail="Ese reporte no existe.")
    if u["unidad_id"] and rep["unidad_id"] != u["unidad_id"]:
        raise HTTPException(403, detail="Ese reporte es de otra unidad.")

    bloques = {}
    for clave, b in BLOQUES.items():
        cols = [c[0] for c in b["cols"]]
        bloques[clave] = {
            **b, "clave": clave,
            "filas": todos(f"SELECT fila, {b['etiqueta']} etiqueta, {','.join(cols)} "
                           f"FROM {b['tabla']} WHERE reporte_id=%s ORDER BY fila", (reporte_id,))}

    validaciones = todos("""SELECT * FROM alze.validacion WHERE reporte_id=%s
        ORDER BY CASE nivel WHEN 'error' THEN 1 WHEN 'warn' THEN 2
                 WHEN 'no_verificable' THEN 3 ELSE 4 END, regla""", (reporte_id,))
    firmas = todos("SELECT * FROM alze.v_firma WHERE reporte_id=%s ORDER BY validado_en DESC",
                   (reporte_id,))
    correcciones = todos("""SELECT * FROM alze.correccion WHERE llave LIKE %s
                            ORDER BY corregido_en DESC LIMIT 50""", (f"{reporte_id}|%",))
    resumen = uno("""SELECT count(*) casetas, COALESCE(sum(piezas_total),0) piezas
                     FROM alze.fact_produccion WHERE reporte_id=%s AND vigente""", (reporte_id,))
    mi_persona = uno("SELECT persona_id FROM app.usuario WHERE usuario_id=%s", (u["usuario_id"],))
    que_hacer = {r["codigo"]: r["que_hacer"] for r in todos(
        "SELECT codigo, que_hacer FROM app.regla_validacion")}
    cat, _ = _catalogo_marcas()
    dudas = _dudas(bloques, validaciones, que_hacer,
                   config("cotejo.ayuda_ilegible", "La lectura no pudo leer esta celda: escribe lo "
                          "que dice la foto."), cat=cat, origenes=_origenes())

    # Contexto del asistente: solo existe si se llego aqui desde un dia.
    paso = None
    if dia:
        try:
            fecha_dia = _dt.strptime(dia, "%Y-%m-%d").date()
        except ValueError:
            fecha_dia = None
        if fecha_dia and fecha_dia == rep["fecha"]:
            hermanos = _reportes_del_dia(fecha_dia, u["unidad_id"])
            orden = [h["reporte_id"] for h in hermanos]
            paso = {
                "dia": fecha_dia,
                "n": orden.index(reporte_id) + 1 if reporte_id in orden else None,
                "total": len(orden),
                "cotejados": sum(1 for h in hermanos if h["cotejado_en"]),
                "ya_cotejado": bool(rep.get("cotejado_en")),
                "siguiente": _siguiente_pendiente(fecha_dia, u["unidad_id"]),
            }

    # fase 2: causas para cerrar, candado de la firma, reapertura y marcas ya cerradas
    tabla_a_clave = {b["tabla"]: k for k, b in BLOQUES.items()}
    corregidas = sorted({f"{tabla_a_clave.get(c['tabla'])}|{c['llave'].split('|')[1]}|{c['campo']}"
                         for c in correcciones if c["tabla"] in tabla_a_clave and "|" in c["llave"]})
    nombres_causa = {c["clave"]: c["nombre"] for c in _causas()}
    cerradas = [{**v, "causa_nombre": nombres_causa.get(v.get("causa"))} for v in validaciones
                if v["resuelta"] and v["nivel"] != "ok"][:80]
    firma = _ultima_firma(reporte_id) if rep["estado"] == "validado" else None
    puede_reabrir = "reportes.reabrir" in u["permisos"] and rep["estado"] == "validado"
    yo_firme = bool(firma and (firma.get("usuario_id") == u["usuario_id"] or (
        firma.get("persona_id") and firma.get("persona_id") == (mi_persona or {}).get("persona_id"))))
    exige = _exige_resolver()
    return plantillas.TemplateResponse(request, "validacion.html", ctx(
        request, u, rep=rep, bloques=bloques, validaciones=validaciones, firmas=firmas,
        causas_js=_causas(), corregidas=corregidas, cerradas=cerradas, exige_resolver=exige,
        candado=(exige and dudas["faltan"] > 0),
        texto_faltan=marcas.texto_faltan(dudas["cuenta"], cat), recorrido=_recorrido("cotejo"),
        firma=firma, puede_reabrir=puede_reabrir, yo_firme=yo_firme,
        ciego_n=_muestra_ciega(),
        ciego_falta=(rep["estado"] != "validado" and "reportes.validar" in u["permisos"]
                     and _falta_ciego(reporte_id, u)),
        motivos=todos("SELECT clave, nombre FROM app.motivo_reapertura WHERE activa ORDER BY orden, clave")
                if puede_reabrir else [],
        correcciones=correcciones, resumen=resumen, paso=paso, dudas=dudas,
        etiquetas_campo={c[0]: c[1] for b in BLOQUES.values() for c in b["cols"]},
        etiqueta_fila={f"{b['tabla']}|{f['fila']}": (f["etiqueta"] or "—") for b in bloques.values() for f in b["filas"]},
        titulos_tabla={b["tabla"]: b["titulo"] for b in BLOQUES.values()},
        personas=todos("SELECT persona_id,nombre,tipo FROM app.persona WHERE activa ORDER BY nombre"),
        mi_persona=(mi_persona or {}).get("persona_id"),
        puede_corregir="reportes.corregir" in u["permisos"],
        puede_firmar="reportes.validar" in u["permisos"],
        hay_imagen=_ruta_imagen(rep) is not None))


def _ruta_imagen(rep):
    base = "/opt/avicola/datos/imagenes"
    for sub, nombre in (("canonicas", rep.get("archivo_canonico")),
                        ("originales", rep.get("archivo_origen"))):
        if not nombre:
            continue
        for mes in ("", rep["fecha"].strftime("%Y-%m") + "/"):
            ruta = os.path.normpath(os.path.join(base, sub, mes, os.path.basename(nombre)))
            if ruta.startswith(base) and os.path.isfile(ruta):
                return ruta
    return None


@app.get("/imagen/{reporte_id}")
def servir_imagen(reporte_id: str, request: Request, u=Depends(requiere("reportes.ver"))):
    from fastapi.responses import FileResponse
    rep = uno("SELECT * FROM alze.reporte WHERE reporte_id=%s", (reporte_id,))
    if not rep:
        raise HTTPException(404, detail="Reporte no encontrado.")
    if u["unidad_id"] and rep["unidad_id"] != u["unidad_id"]:
        raise HTTPException(403, detail="Ese reporte es de otra unidad.")
    ruta = _ruta_imagen(rep)
    if not ruta:
        raise HTTPException(404, detail="Todavía no hay imagen guardada para este reporte.")
    return FileResponse(ruta)


@app.post("/validacion/{reporte_id}/celdas")
async def guardar_celdas(reporte_id: str, request: Request,
                         u=Depends(requiere("reportes.corregir"))):
    rep = uno("SELECT * FROM alze.reporte WHERE reporte_id=%s", (reporte_id,))
    if not rep:
        raise HTTPException(404, detail="Ese reporte no existe.")
    if rep["estado"] == "validado":
        return RedirectResponse(f"/validacion/{reporte_id}?msg="
                                "Este reporte ya está validado: no se puede corregir.", 303)
    d = await request.form()
    tocadas = []
    motivo = (d.get("motivo") or "Corrección de Control de Producción").strip()
    # el recorrido del día («Paso 2 de 9») sigue después de guardar: se conserva ?dia=
    dia = d.get("dia") or ""
    sufijo = f"&dia={dia}" if _fecha_o_none(dia) else ""
    cambios = 0
    for campo, valor in d.items():
        if not campo.startswith("c|"):
            continue
        _, clave, fila, col = campo.split("|", 3)
        b = BLOQUES.get(clave)
        if not b or col not in [c[0] for c in b["cols"]]:
            continue
        nuevo = (valor or "").strip() or None
        actual = uno(f"SELECT {col} v, {b['etiqueta']} etiqueta FROM {b['tabla']} WHERE reporte_id=%s AND fila=%s",
                     (reporte_id, int(fila)))
        if actual is None or actual["v"] == nuevo:
            continue
        ejecutar(f"UPDATE {b['tabla']} SET {col}=%s WHERE reporte_id=%s AND fila=%s",
                 (nuevo, reporte_id, int(fila)))
        ejecutar("""INSERT INTO alze.correccion
            (tabla,llave,campo,valor_anterior,valor_nuevo,motivo,origen,corregido_por)
            VALUES (%s,%s,%s,%s,%s,%s,'control_produccion',%s)""",
            (b["tabla"], f"{reporte_id}|{fila}", col, actual["v"], nuevo, motivo, u["usuario"]))
        cambios += 1
        tocadas.append((clave, col, actual["etiqueta"], actual["v"], nuevo))

    if not cambios:
        return RedirectResponse(f"/validacion/{reporte_id}?msg=No hubo cambios.{sufijo}", 303)

    # Fase 2: corregir una casilla azul (lectura dudosa) ES cerrarla: quien corrigió miró la foto. Se cierra con la
    # causa que el catálogo marca «al corregir» y guarda el antes y el después. Las ámbar no: se recalculan, y si ya
    # cuadran se van solas; si no, la granja lo escribió así y alguien lo dice con su causa.
    cerradas = 0
    causa_auto = next((c for c in _causas() if c["al_corregir"] and "lectura" in c["aplica"]), None)
    origenes = _origenes()
    abiertas = todos("""SELECT validacion_id, regla, bloque, fila_etiqueta, campo FROM alze.validacion
                        WHERE reporte_id=%s AND NOT resuelta AND nivel <> 'ok'""", (reporte_id,))
    for clave, col, etiqueta, antes, despues in tocadas:
        for v in abiertas:
            if (v["bloque"] == clave and v["campo"] == col and v["fila_etiqueta"] is not None
                    and marcas.origen_de(v["regla"], origenes) == "lectura"
                    and _etiqueta_normal(v["fila_etiqueta"]) == _etiqueta_normal(etiqueta)):
                ejecutar("""UPDATE alze.validacion SET resuelta=TRUE, resuelta_en=now(), resuelta_por=%s,
                            causa=%s, nota_resolucion=%s, valor_antes=%s, valor_despues=%s
                            WHERE validacion_id=%s AND NOT resuelta""",
                         (u["usuario"], causa_auto and causa_auto["clave"], motivo, antes, despues,
                          v["validacion_id"]))
                cerradas += 1

    auditar(u, "correccion_celdas", "reporte", reporte_id,
            despues={"celdas": cambios, "lecturas_cerradas": cerradas,
                     "casillas": [{"bloque": t[0], "campo": t[1], "renglon": t[2], "antes": t[3], "despues": t[4]}
                                  for t in tocadas][:60]}, ip=ip_de(request), nota=motivo)
    error = _reprocesar(reporte_id)
    msg = (f"{cambios} celda(s) corregidas; se recalcularon los datos y las validaciones."
           if not error else f"{cambios} celda(s) corregidas, pero falló el recálculo: {error}")
    return RedirectResponse(f"/validacion/{reporte_id}?msg={msg}{sufijo}", 303)


@app.post("/validacion/{reporte_id}/dictamen")
async def firmar(reporte_id: str, request: Request, u=Depends(requiere("reportes.validar"))):
    rep = uno("SELECT * FROM alze.reporte WHERE reporte_id=%s", (reporte_id,))
    if not rep:
        raise HTTPException(404, detail="Ese reporte no existe.")
    if u["unidad_id"] and rep["unidad_id"] != u["unidad_id"]:
        raise HTTPException(403, detail="Ese reporte es de otra unidad.")
    if rep["estado"] == "validado":
        return RedirectResponse(f"/validacion/{reporte_id}?msg=Esta hoja ya está firmada. Para cambiarla, "
                                "alguien distinto de quien la firmó la reabre con su motivo.", 303)
    d = await request.form()
    resultado = d.get("resultado")
    if resultado not in ("aprobado", "aprobado_con_correcciones", "devuelto"):
        return RedirectResponse(f"/validacion/{reporte_id}?msg=Dictamen no reconocido.", 303)
    # El candado (plan de alertas, fase 2). Lo revisa el servidor: el botón apagado de la pantalla no detiene un
    # POST a mano. Devolver sí se puede con marcas abiertas: es justo para eso.
    try:
        faltan, cuenta = _faltan_hoja(reporte_id)
    except Exception:
        return RedirectResponse(f"/validacion/{reporte_id}?msg=No se firmó: no se pudo contar lo que falta para "
                                "firmar. Es una falla del servidor, no de la hoja; avisa a sistemas.", 303)
    if resultado != "devuelto" and faltan and _exige_resolver():
        cat, _ = _catalogo_marcas()
        return RedirectResponse(f"/validacion/{reporte_id}?msg=No se firmó, {marcas.texto_faltan(cuenta, cat)}. "
                                "Cierra cada marca con su causa, o corrige la casilla, y vuelve a firmar.", 303)
    # Cotejo a ciegas (fase 3): antes de aprobar, quien firma escribe lo que ve en la foto en unas casillas que escoge
    # el azar, sin ver la lectura. Devolver no lo pide. Lo revisa el servidor, como el candado.
    if resultado != "devuelto" and _falta_ciego(reporte_id, u):
        return RedirectResponse(f"/validacion/{reporte_id}/ciego?msg=Antes de firmar: escribe lo que ves en la foto "
                                "en estas casillas.", 303)
    observaciones = (d.get("observaciones") or "").strip() or None
    if resultado == "devuelto" and not observaciones:
        return RedirectResponse(f"/validacion/{reporte_id}?msg="
                                "Para devolver un reporte hay que decir por qué.", 303)

    # Quien firma: por omision la persona ligada al usuario; puede ser otra.
    persona_id = d.get("persona_id") or None
    if persona_id:
        persona_id = int(persona_id)
    else:
        p = uno("SELECT persona_id FROM app.usuario WHERE usuario_id=%s", (u["usuario_id"],))
        persona_id = (p or {}).get("persona_id")
    nombre_firma = None
    if persona_id:
        pf = uno("SELECT nombre FROM app.persona WHERE persona_id=%s", (persona_id,))
        nombre_firma = (pf or {}).get("nombre")

    corregidas = uno("""SELECT count(*) n FROM alze.correccion
                        WHERE llave LIKE %s""", (f"{reporte_id}|%",))["n"]

    # La huella de lo que se firma: las cifras y la foto. Al reabrir se compara y la bitácora dice si cambió algo.
    cifras = _cifras_hoja(reporte_id)
    ejecutar("""INSERT INTO alze.validacion_control
        (reporte_id,resultado,validado_por,observaciones,campos_corregidos,usuario_id,persona_id,
         huella_cifras,huella_foto,cifras,sin_resolver)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s)""",
        (reporte_id, resultado, nombre_firma or u["nombre"], observaciones,
         corregidas, u["usuario_id"], persona_id,
         marcas.huella(cifras), _huella_foto(reporte_id), json.dumps(cifras), faltan))

    nuevo_estado = "devuelto" if resultado == "devuelto" else "validado"
    ejecutar("UPDATE alze.reporte SET estado=%s WHERE reporte_id=%s", (nuevo_estado, reporte_id))
    estado_dato = "provisional" if nuevo_estado == "devuelto" else "validado"
    for tabla in ("fact_produccion", "fact_existencia", "fact_alimento_caseta",
                  "fact_alimento_silo", "fact_envases"):
        ejecutar(f"UPDATE alze.{tabla} SET estado=%s WHERE reporte_id=%s AND vigente",
                 (estado_dato, reporte_id))
    # Hasta el 21-dic, firmar cerraba aquí todas las marcas abiertas con «Cerrada al firmar el reporte»: la hoja
    # 26-12-14-S01 se firmó con 5 «?» que nadie miró (W30). Ya no: una marca se cierra con su causa o no se cierra.

    auditar(u, "dictamen", "reporte", reporte_id,
            despues={"resultado": resultado, "firma": nombre_firma or u["nombre"],
                     "capturo": u["usuario"], "sin_resolver": faltan,
                     "huella_cifras": marcas.huella(cifras)}, ip=ip_de(request), nota=observaciones)
    delegada = " (firmaste a nombre de otra persona)" if (
        nombre_firma and nombre_firma != u["nombre"]) else ""
    return RedirectResponse(
        f"/validacion/{reporte_id}?msg=Dictamen registrado: {resultado.replace('_',' ')}"
        f"{delegada}.", 303)


@app.post("/validacion/{reporte_id}/resolver")
async def resolver_marca(reporte_id: str, request: Request, u=Depends(requiere("reportes.corregir"))):
    """
    Cerrar una marca diciendo POR QUÉ (plan de alertas, fase 2). Se cierran las marcas del color que manda en esa
    casilla, renglón o bloque: una «?» y su R5 son un solo punto y se cierran juntas. Todo se revisa aquí, no en la
    pantalla: que la marca sea de esta hoja, que la causa sirva para ese color, que traiga nota si la pide, y que la
    hoja no esté firmada.
    """
    rep = uno("SELECT * FROM alze.reporte WHERE reporte_id=%s", (reporte_id,))
    if not rep:
        raise HTTPException(404, detail="Ese reporte no existe.")
    if u["unidad_id"] and rep["unidad_id"] != u["unidad_id"]:
        raise HTTPException(403, detail="Ese reporte es de otra unidad.")
    d = await request.form()
    dia = d.get("dia") or ""
    sufijo = f"&dia={dia}" if _fecha_o_none(dia) else ""

    def volver(m):
        return RedirectResponse(f"/validacion/{reporte_id}?msg={m}{sufijo}", 303)

    if rep["estado"] == "validado":
        return volver("Esta hoja ya está firmada: para cerrar una marca primero hay que reabrirla.")
    causa = {c["clave"]: c for c in _causas()}.get((d.get("causa") or "").strip())
    nota = (d.get("nota") or "").strip()[:500]
    ids = sorted({int(x) for x in (d.get("ids") or "").split(",") if x.strip().isdigit()})
    elegidas = todos("""SELECT * FROM alze.validacion WHERE reporte_id=%s AND validacion_id = ANY(%s)
                        AND NOT resuelta""", (reporte_id, ids)) if ids else []
    if len(elegidas) != len(ids):
        return volver("Alguna de esas marcas ya estaba cerrada o no es de esta hoja: recarga la página.")
    if any(v["nivel"] in ("ok", "no_verificable") for v in elegidas):
        return volver("Lo que no se pudo comprobar no se cierra: no detiene la firma.")
    reglas_origen = _origenes()
    origenes = {marcas.origen_de(v["regla"], reglas_origen) for v in elegidas}

    ilegible = None
    punto = (d.get("ilegible") or "").strip()
    if punto:
        partes = punto.split("|")
        b = BLOQUES.get(partes[0]) if len(partes) == 3 else None
        if b and partes[1].isdigit() and partes[2] in [c[0] for c in b["cols"]]:
            f = uno(f"SELECT {b['etiqueta']} etiqueta, {partes[2]} v FROM {b['tabla']} "
                    f"WHERE reporte_id=%s AND fila=%s", (reporte_id, int(partes[1])))
            if f and f["v"] == "?":
                ilegible = {"bloque": partes[0], "campo": partes[2], "etiqueta": f["etiqueta"]}
                origenes.add("lectura")
        if not ilegible:
            return volver("Esa casilla ya no dice «?»: recarga la hoja.")
    if any(o not in marcas.EN_CASILLA for o in origenes):
        return volver("Esa marca no se cierra aquí: es del catálogo de parvadas.")
    error = marcas.error_de_causa(causa, origenes, bool(ilegible), nota)
    if error:
        return volver(error)

    # el antes y el después de cada marca de casilla: hoy son el mismo valor (no se corrigió nada al cerrarla)
    crudos = {}
    for clave in {v["bloque"] for v in elegidas if v.get("bloque") in BLOQUES}:
        b = BLOQUES[clave]
        crudos[clave] = {_etiqueta_normal(f["etiqueta"]): f for f in todos(
            f"SELECT {b['etiqueta']} etiqueta, * FROM {b['tabla']} WHERE reporte_id=%s", (reporte_id,))}

    def valor_de(v):
        if not v.get("campo") or v.get("fila_etiqueta") is None:
            return None
        f = crudos.get(v.get("bloque"), {}).get(_etiqueta_normal(v["fila_etiqueta"]))
        return None if not f else f.get(v["campo"])

    for v in elegidas:
        val = valor_de(v)
        ejecutar("""UPDATE alze.validacion SET resuelta=TRUE, resuelta_en=now(), resuelta_por=%s, causa=%s,
                    nota_resolucion=%s, valor_antes=%s, valor_despues=%s
                    WHERE validacion_id=%s AND NOT resuelta""",
                 (u["usuario"], causa["clave"], nota or causa["nombre"], val, val, v["validacion_id"]))
    if ilegible:
        ejecutar("""INSERT INTO alze.validacion
                    (reporte_id,regla,nivel,entidad,mensaje,bloque,fila_etiqueta,campo,
                     resuelta,resuelta_en,resuelta_por,causa,nota_resolucion,valor_antes,valor_despues)
                    VALUES (%s,'?','warn',%s,'Celda ilegible',%s,%s,%s,TRUE,now(),%s,%s,%s,'?','?')""",
                 (reporte_id, f"{ilegible['etiqueta']} · {ilegible['campo']}", ilegible["bloque"],
                  ilegible["etiqueta"], ilegible["campo"], u["usuario"], causa["clave"], nota or causa["nombre"]))
    auditar(u, "marca_cerrar", "reporte", reporte_id,
            despues={"causa": causa["clave"], "marcas": [{"id": v["validacion_id"], "regla": v["regla"],
                                                          "valor": valor_de(v)} for v in elegidas],
                     "ilegible": punto or None},
            ip=ip_de(request), nota=nota or causa["nombre"])
    n = len(elegidas) + (1 if ilegible else 0)
    return volver(f"Cerrada con «{causa['nombre']}» ({n} marca(s)).")


@app.post("/validacion/{reporte_id}/reabrir")
async def reabrir_firmada(reporte_id: str, request: Request, u=Depends(requiere("reportes.reabrir"))):
    """
    Reabrir una hoja FIRMADA (plan de alertas, fase 2). La reabre alguien distinto de quien la firmó, con un motivo
    del catálogo y lo que pasó en sus palabras. Antes de dejar cambiar nada, la bitácora guarda las cifras firmadas y
    si cambiaron después de firmar (huella). La hoja vuelve a «transcrito», sin cotejo, y se recalcula con las reglas
    de hoy.
    """
    rep = uno("SELECT * FROM alze.reporte WHERE reporte_id=%s", (reporte_id,))
    if not rep:
        raise HTTPException(404, detail="Ese reporte no existe.")
    if u["unidad_id"] and rep["unidad_id"] != u["unidad_id"]:
        raise HTTPException(403, detail="Ese reporte es de otra unidad.")
    if rep["estado"] != "validado":
        return RedirectResponse(f"/validacion/{reporte_id}?msg=Esa hoja no está firmada: no hay nada que reabrir.",
                                303)
    d = await request.form()
    firma = _ultima_firma(reporte_id)
    mi = uno("SELECT persona_id FROM app.usuario WHERE usuario_id=%s", (u["usuario_id"],)) or {}
    if firma and (firma.get("usuario_id") == u["usuario_id"]
                  or (firma.get("persona_id") and firma.get("persona_id") == mi.get("persona_id"))):
        return RedirectResponse(f"/validacion/{reporte_id}?msg=No se reabrió: la reabre alguien distinto de quien "
                                "la firmó. Así, la persona que firmó no puede cambiar lo que ella misma firmó.", 303)
    motivo = uno("SELECT clave, nombre FROM app.motivo_reapertura WHERE clave=%s AND activa",
                 ((d.get("motivo") or "").strip(),))
    texto = (d.get("texto") or "").strip()[:800]
    if not motivo:
        return RedirectResponse(f"/validacion/{reporte_id}?msg=No se reabrió: elige el motivo.", 303)
    if len(texto) < 10:
        return RedirectResponse(f"/validacion/{reporte_id}?msg=No se reabrió: escribe qué pasó, al menos una "
                                "frase. Queda en la bitácora junto con las cifras firmadas.", 303)

    cifras = _cifras_hoja(reporte_id)
    huella_hoy = marcas.huella(cifras)
    firmada = (firma or {}).get("huella_cifras")
    # Hasta el 21-dic la firma cerraba sola todas las marcas abiertas («Cerrada al firmar el reporte»), sin causa y
    # sin que nadie las viera. Al reabrir vuelven a quedar abiertas: firmar no es revisar. Las que alguien cerró con
    # su causa se quedan cerradas.
    sin_revisar = [r["validacion_id"] for r in todos(
        """SELECT validacion_id FROM alze.validacion WHERE reporte_id=%s AND resuelta AND causa IS NULL
             AND nota_resolucion = 'Cerrada al firmar el reporte'""", (reporte_id,))]
    auditar(u, "reporte_reabrir", "reporte", reporte_id,
            antes={"estado": "validado", "firma": (firma or {}).get("validacion_control_id"),
                   "firmo": (firma or {}).get("validado_por"),
                   "firmado_en": str((firma or {}).get("validado_en") or ""),
                   "huella_firmada": firmada, "huella_al_reabrir": huella_hoy,
                   "cambio_despues_de_firmar": None if not firmada else firmada != huella_hoy,
                   "huella_foto": (firma or {}).get("huella_foto"),
                   "marcas_cerradas_al_firmar": sin_revisar,
                   "cifras": cifras},
            despues={"estado": "transcrito", "motivo": motivo["clave"]},
            ip=ip_de(request), nota=f"{motivo['nombre']}: {texto}")
    ejecutar("""UPDATE alze.reporte SET estado='transcrito', cotejado_en=NULL, cotejado_por=NULL, cotejo_nota=NULL
                WHERE reporte_id=%s""", (reporte_id,))
    if sin_revisar:
        ejecutar("""UPDATE alze.validacion SET resuelta=FALSE, resuelta_en=NULL, resuelta_por=NULL, nota_resolucion=NULL
                    WHERE validacion_id = ANY(%s)""", (sin_revisar,))
    for t in ("fact_produccion", "fact_existencia", "fact_alimento_caseta", "fact_alimento_silo", "fact_envases"):
        ejecutar(f"UPDATE alze.{t} SET estado='provisional' WHERE reporte_id=%s AND vigente", (reporte_id,))
    error = _reprocesar(reporte_id)
    aviso = "" if not error else f" Ojo: el recálculo falló ({error})."
    cambio = " Las cifras habían cambiado después de firmar: queda dicho en la bitácora." if (
        firmada and firmada != huella_hoy) else ""
    return RedirectResponse(f"/validacion/{reporte_id}?msg=Hoja reabierta: vuelve a cotejo y a firma. Las cifras "
                            f"firmadas quedaron en la bitácora.{cambio}{aviso}", 303)


# ===================================================================== plan de alertas, fase 3
# Historia de cada número y cotejo a ciegas (21-dic-2026, W47).
#
# La historia de una casilla se arma SÓLO con lo que ya se guarda: la casilla hoy (alze.raw_*), lo que vieron las dos
# lecturas cuando no coincidieron (alze.interpretacion.detalle.discrepancias), cada corrección (alze.correccion), las
# marcas de esa casilla con su causa (alze.validacion), el cotejo a ciegas (app.cotejo_ciego) y las firmas y
# reaperturas de la hoja (alze.validacion_control, app.auditoria). La lectura no guarda en qué parte de la foto está
# cada casilla: el panel lo dice y señala el renglón y la columna; no inventa un recorte.
# =====================================================================
import secrets as _secretos


def _hora_mx(ts):
    if not ts:
        return ""
    t = (ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)).astimezone(zona_mx())
    return f"{t.day} {MESES_ES[t.month - 1][:3]} {t.year} {t:%H:%M}"


def _punto(texto):
    """«produccion|3|roto1_restos» → (clave, fila, columna, bloque) o None si no es una casilla de la hoja."""
    partes = (texto or "").split("|")
    if len(partes) != 3 or partes[0] not in BLOQUES or not partes[1].isdigit():
        return None
    b = BLOQUES[partes[0]]
    if partes[2] not in [c[0] for c in b["cols"]]:
        return None
    return partes[0], int(partes[1]), partes[2], b


@app.get("/validacion/{reporte_id}/historia", response_class=HTMLResponse)
def historia_casilla(reporte_id: str, request: Request, punto: str = "", u=Depends(requiere("reportes.ver"))):
    """El panel «Historia de este número». Devuelve un pedazo de HTML que la hoja pone en su panel lateral."""
    p = _punto(punto)
    rep = uno("SELECT reporte_id, unidad_id, estado FROM alze.reporte WHERE reporte_id=%s", (reporte_id,))
    if not rep or not p:
        raise HTTPException(404, detail="Esa casilla no existe en esa hoja.")
    if u["unidad_id"] and rep["unidad_id"] != u["unidad_id"]:
        raise HTTPException(403, detail="Ese reporte es de otra unidad.")
    clave, fila, col, b = p
    nombre_col = dict(b["cols"])[col]
    hoy = uno(f"SELECT {col} v, {b['etiqueta']} etiqueta FROM {b['tabla']} WHERE reporte_id=%s AND fila=%s",
              (reporte_id, fila))
    if hoy is None:
        raise HTTPException(404, detail="Esa casilla no existe en esa hoja.")
    etiqueta = hoy["etiqueta"]
    normal = _etiqueta_normal(etiqueta)

    lecturas = []
    for i in todos("""SELECT interpretacion_id, corrida_en, modelo, lecturas, detalle->'discrepancias' d
                      FROM alze.interpretacion WHERE reporte_id=%s ORDER BY corrida_en""", (reporte_id,)):
        vio = None
        for x in (i["d"] or []):
            if (x.get("bloque") == clave and x.get("campo") == col
                    and _etiqueta_normal(x.get("fila")) == normal):
                vio = x
                break
        lecturas.append({"cuando": _hora_mx(i["corrida_en"]), "veces": i["lecturas"],
                         "a": None if not vio else vio.get("a"), "b": None if not vio else vio.get("b"),
                         "coinciden": vio is None})

    correcciones = [dict(c, cuando=_hora_mx(c["corregido_en"])) for c in todos(
        """SELECT valor_anterior, valor_nuevo, motivo, origen, corregido_por, corregido_en FROM alze.correccion
           WHERE tabla=%s AND llave=%s AND campo=%s ORDER BY corregido_en""",
        (b["tabla"], f"{reporte_id}|{fila}", col))]
    leido = correcciones[0]["valor_anterior"] if correcciones else hoy["v"]

    marcas_c = []
    for m in todos("""SELECT v.regla, v.nivel, v.mensaje, v.resuelta, v.resuelta_por, v.resuelta_en,
                             v.nota_resolucion, v.valor_antes, v.valor_despues, v.fila_etiqueta,
                             c.nombre causa
                      FROM alze.validacion v LEFT JOIN app.causa_resolucion c ON c.clave=v.causa
                      WHERE v.reporte_id=%s AND v.bloque=%s AND v.campo=%s AND v.nivel <> 'ok'
                      ORDER BY v.validacion_id""", (reporte_id, clave, col)):
        if _etiqueta_normal(m["fila_etiqueta"]) == normal:
            marcas_c.append(dict(m, cuando=_hora_mx(m["resuelta_en"])))

    ciegos = []
    for c in todos("""SELECT usuario_txt, terminado_en, casillas, respuestas, resultado FROM app.cotejo_ciego
                      WHERE reporte_id=%s AND resultado <> 'pendiente' ORDER BY terminado_en""", (reporte_id,)):
        for i, x in enumerate(c["casillas"] or []):
            if x.get("bloque") == clave and x.get("fila") == fila and x.get("campo") == col:
                r = (c["respuestas"] or [])[i] if i < len(c["respuestas"] or []) else {}
                ciegos.append({"quien": c["usuario_txt"], "cuando": _hora_mx(c["terminado_en"]),
                               "leido": r.get("leido"), "guardado": r.get("guardado"),
                               "coincide": r.get("coincide")})

    firmas = [dict(f, cuando=_hora_mx(f["validado_en"])) for f in todos(
        """SELECT resultado, validado_por, validado_en, sin_resolver FROM alze.validacion_control
           WHERE reporte_id=%s ORDER BY validado_en""", (reporte_id,))]
    reaperturas = [dict(a, cuando=_hora_mx(a["momento"])) for a in todos(
        """SELECT usuario_txt, momento, nota FROM app.auditoria
           WHERE accion='reporte_reabrir' AND llave=%s ORDER BY auditoria_id""", (reporte_id,))]
    return plantillas.TemplateResponse(request, "historia.html", {
        "rep": rep, "titulo": b["titulo"], "etiqueta": etiqueta, "columna": nombre_col, "hoy": hoy["v"],
        "leido": leido, "lecturas": lecturas, "correcciones": correcciones, "marcas": marcas_c,
        "ciegos": ciegos, "firmas": firmas, "reaperturas": reaperturas})


# ---------------------------------------------------------------- cotejo a ciegas
def _muestra_ciega():
    """cotejo.muestra_ciega: cuántas casillas se cotejan a ciegas antes de firmar. Es un control: si el parámetro no
    se puede leer, se cotejan 3 (falla cerrada); sólo un 0 explícito lo apaga."""
    try:
        n = int(str(config("cotejo.muestra_ciega", "3")).strip())
    except Exception:
        return 3
    return max(0, min(n, 20))


def _casillas_cotejables(reporte_id):
    """Todas las casillas de la hoja que se pueden cotejar contra la foto: las de los cuatro bloques, menos las «?»
    (ilegibles: ésas ya son azules y se resuelven aparte)."""
    out = []
    for clave, b in BLOQUES.items():
        cols = [c[0] for c in b["cols"]]
        for f in todos(f"SELECT fila, {b['etiqueta']} etiqueta, {','.join(cols)} FROM {b['tabla']} "
                       f"WHERE reporte_id=%s ORDER BY fila", (reporte_id,)):
            for col, nombre in b["cols"]:
                if str(f[col] or "").strip() == "?":
                    continue
                out.append({"bloque": clave, "titulo": b["titulo"], "fila": f["fila"],
                            "etiqueta": f["etiqueta"], "campo": col, "columna": nombre})
    return out


def _huella_hoy(reporte_id):
    return marcas.huella(_cifras_hoja(reporte_id))


def _falta_ciego(reporte_id, u):
    """True si quien firma todavía no coteja a ciegas ESTAS cifras (con la muestra en coincide). Si algo falla al
    revisarlo, falta (falla cerrada)."""
    if _muestra_ciega() <= 0:
        return False
    try:
        return not uno("""SELECT 1 FROM app.cotejo_ciego WHERE reporte_id=%s AND usuario_id=%s
                          AND resultado='coincide' AND huella_cifras=%s LIMIT 1""",
                       (reporte_id, u["usuario_id"], _huella_hoy(reporte_id)))
    except Exception:
        return True


def _igual_ciego(leido, guardado):
    """Lo escrito a ciegas contra lo guardado. Vacío, raya y «=» valen nada (lectura.marcas_nada); los números se
    comparan como números (1,200 = 1200 = 1200.0); lo demás, sin espacios y sin distinguir mayúsculas."""
    from normalizador import RAYAS

    def limpio(v):
        v = "" if v is None else str(v).strip()
        return "" if v in RAYAS else v.replace(" ", "")

    a, b = limpio(leido), limpio(guardado)
    if a == b:
        return True
    try:
        return float(a.replace(",", "")) == float(b.replace(",", ""))
    except ValueError:
        return a.upper() == b.upper()


@app.get("/validacion/{reporte_id}/ciego", response_class=HTMLResponse)
def ver_ciego(reporte_id: str, request: Request, dia: str = None, u=Depends(requiere("reportes.validar"))):
    rep = uno("SELECT reporte_id, unidad_id, estado FROM alze.reporte WHERE reporte_id=%s", (reporte_id,))
    if not rep:
        raise HTTPException(404, detail="Ese reporte no existe.")
    if u["unidad_id"] and rep["unidad_id"] != u["unidad_id"]:
        raise HTTPException(403, detail="Ese reporte es de otra unidad.")
    sufijo = f"&dia={dia}" if _fecha_o_none(dia or "") else ""
    if rep["estado"] == "validado":
        return RedirectResponse(f"/validacion/{reporte_id}?msg=Esta hoja ya está firmada.{sufijo}", 303)
    n = _muestra_ciega()
    if n <= 0:
        return RedirectResponse(f"/validacion/{reporte_id}?msg=El cotejo a ciegas está apagado "
                                f"(Configuración → Cotejo).{sufijo}", 303)
    huella = _huella_hoy(reporte_id)
    muestra = uno("""SELECT * FROM app.cotejo_ciego WHERE reporte_id=%s AND usuario_id=%s AND resultado='pendiente'
                     AND huella_cifras=%s ORDER BY cotejo_id DESC LIMIT 1""",
                  (reporte_id, u["usuario_id"], huella))
    if not muestra:
        todas = _casillas_cotejables(reporte_id)
        if not todas:
            return RedirectResponse(f"/validacion/{reporte_id}?msg=La hoja no tiene casillas que cotejar.{sufijo}",
                                    303)
        # El azar decide cuáles; nadie sabe antes qué casillas van a salir.
        elegidas = _secretos.SystemRandom().sample(todas, min(n, len(todas)))
        muestra = uno("""INSERT INTO app.cotejo_ciego (reporte_id,usuario_id,usuario_txt,huella_cifras,casillas)
                         VALUES (%s,%s,%s,%s,%s::jsonb) RETURNING *""",
                      (reporte_id, u["usuario_id"], u["usuario"], huella, json.dumps(elegidas)))
    return plantillas.TemplateResponse(request, "ciego.html", ctx(
        request, u, rep=rep, muestra=muestra, dia=dia if sufijo else None))


@app.post("/validacion/{reporte_id}/ciego")
async def guardar_ciego(reporte_id: str, request: Request, u=Depends(requiere("reportes.validar"))):
    rep = uno("SELECT reporte_id, unidad_id, estado FROM alze.reporte WHERE reporte_id=%s", (reporte_id,))
    if not rep:
        raise HTTPException(404, detail="Ese reporte no existe.")
    if u["unidad_id"] and rep["unidad_id"] != u["unidad_id"]:
        raise HTTPException(403, detail="Ese reporte es de otra unidad.")
    d = await request.form()
    dia = d.get("dia") or ""
    sufijo = f"&dia={dia}" if _fecha_o_none(dia) else ""
    if rep["estado"] == "validado":
        return RedirectResponse(f"/validacion/{reporte_id}?msg=Esta hoja ya está firmada.{sufijo}", 303)
    try:
        cid = int(d.get("cotejo_id") or 0)
    except ValueError:
        cid = 0
    muestra = uno("""SELECT * FROM app.cotejo_ciego WHERE cotejo_id=%s AND reporte_id=%s AND usuario_id=%s
                     AND resultado='pendiente'""", (cid, reporte_id, u["usuario_id"]))
    if not muestra:
        return RedirectResponse(f"/validacion/{reporte_id}/ciego?msg=Ese cotejo ya no está abierto; aquí va uno "
                                f"nuevo.{sufijo}", 303)
    if muestra["huella_cifras"] != _huella_hoy(reporte_id):
        return RedirectResponse(f"/validacion/{reporte_id}/ciego?msg=La hoja cambió mientras cotejabas: aquí va "
                                f"una muestra nueva.{sufijo}", 303)
    respuestas, malas = [], 0
    for i, x in enumerate(muestra["casillas"]):
        b = BLOQUES[x["bloque"]]
        actual = uno(f"SELECT {x['campo']} v FROM {b['tabla']} WHERE reporte_id=%s AND fila=%s",
                     (reporte_id, x["fila"]))
        guardado = None if actual is None else actual["v"]
        leido = (d.get(f"r{i}") or "").strip()
        ok = _igual_ciego(leido, guardado)
        respuestas.append({"leido": leido, "guardado": guardado, "coincide": ok})
        if not ok:
            malas += 1
            ejecutar("""INSERT INTO alze.validacion (reporte_id,regla,nivel,entidad,mensaje,valor_esperado,
                                                     valor_hallado,bloque,fila_etiqueta,campo)
                        VALUES (%s,'CC','warn',%s,%s,%s,%s,%s,%s,%s)""",
                     (reporte_id, f"{x['etiqueta'] or x['fila']} · {x['columna']}",
                      f"En el cotejo a ciegas, {u['usuario']} vio «{leido or 'vacío'}» en la foto; lo guardado es "
                      f"«{guardado if guardado not in (None, '') else 'vacío'}»",
                      leido, guardado, x["bloque"], x["etiqueta"], x["campo"]))
    resultado = "difiere" if malas else "coincide"
    ejecutar("""UPDATE app.cotejo_ciego SET respuestas=%s::jsonb, resultado=%s, terminado_en=now()
                WHERE cotejo_id=%s""", (json.dumps(respuestas), resultado, cid))
    auditar(u, "cotejo_ciego", "reporte", reporte_id,
            despues={"resultado": resultado, "casillas": [
                {"bloque": x["bloque"], "renglon": x["etiqueta"], "campo": x["campo"], **r}
                for x, r in zip(muestra["casillas"], respuestas)]}, ip=ip_de(request))
    n = len(respuestas)
    if malas:
        return RedirectResponse(f"/validacion/{reporte_id}?msg=Cotejo a ciegas: {malas} de {n} casilla(s) no "
                                "coinciden con lo guardado y quedaron en azul. Revísalas contra la foto; la firma "
                                f"espera.{sufijo}", 303)
    return RedirectResponse(f"/validacion/{reporte_id}?msg=Cotejo a ciegas: las {n} casillas coinciden con la foto. "
                            f"Ya puedes firmar.{sufijo}", 303)


# ============================================================ PATRONES A REVISAR (plan de alertas, fase 4)
# Lo que cuadra pero se sale de lo normal, o se repite, por sección. Privado de Dirección (patrones.ver): quien coteja
# no lo ve, ni en la casilla ni en el menú, porque mostrarle el patrón a quien lo produce le enseña el umbral. Nunca en
# rojo: es una pregunta, no una alarma. Todo nace apagado y mide en sombra; patrones.configurar lo enciende por sección.
import patrones as _patrones  # noqa: E402


def _patron_reglas():
    return {r["codigo"]: r for r in todos("SELECT * FROM app.patron_regla ORDER BY orden, codigo")}


def _patron_encendidas():
    return {(r["unidad_id"], r["codigo"]) for r in todos(
        "SELECT unidad_id, codigo FROM app.patron_seccion WHERE encendida")}


def _patrones_abiertos():
    """Cuántos patrones encendidos esperan constancia. Para el número del menú: si falla, no hay número."""
    return uno("""SELECT count(*) n FROM app.patron_hallazgo h
                  JOIN app.patron_seccion s ON s.unidad_id = h.unidad_id AND s.codigo = h.codigo AND s.encendida
                  WHERE h.vigente AND h.revisado_en IS NULL""")["n"]


def _numero_menu_patrones(menu):
    try:
        n = _patrones_abiertos()
    except Exception:
        return
    if not n:
        return
    for g in menu:
        for e in g["entradas"]:
            if e["url"] == "/patrones":
                e["num"], e["num_txt"] = n, f"{n} patrón(es) esperan revisión"
                g["num"], g["num_txt"] = n, e["num_txt"]


def _chispa(serie, ancho=220, alto=44):
    """La serie de un patrón como línea (valor) y línea punteada (referencia), en coordenadas de un SVG chico."""
    pts = [(p[1], p[2]) for p in (serie or []) if isinstance(p[1], (int, float))]
    if len(pts) < 2:
        return None
    vals = [v for v, _ in pts] + [r for _, r in pts if isinstance(r, (int, float))]
    lo, hi = min(vals), max(vals)
    if hi == lo:
        hi = lo + 1

    def y(v):
        return round(alto - 4 - (v - lo) / (hi - lo) * (alto - 8), 1)

    paso = (ancho - 8) / (len(pts) - 1)
    linea = " ".join(f"{'M' if i == 0 else 'L'}{round(4 + i * paso, 1)},{y(v)}" for i, (v, _) in enumerate(pts))
    ref = [r for _, r in pts]
    refl = (" ".join(f"{'M' if i == 0 else 'L'}{round(4 + i * paso, 1)},{y(r)}" for i, r in enumerate(ref))
            if all(isinstance(r, (int, float)) for r in ref) else None)
    return {"linea": linea, "ref": refl, "ancho": ancho, "alto": alto}


def _aciertos_ciego():
    """Cuánto coincidió lo guardado con lo que se vio en la foto, por bloque y columna (cotejo a ciegas, fase 3)."""
    cuenta = {}
    for r in todos("""SELECT casillas, respuestas FROM app.cotejo_ciego
                      WHERE resultado IN ('coincide','difiere') AND respuestas IS NOT NULL"""):
        for x, resp in zip(r["casillas"] or [], r["respuestas"] or []):
            b = BLOQUES.get(x.get("bloque")) or {}
            nombre = dict(b.get("cols", [])).get(x.get("campo"), x.get("campo"))
            k = (b.get("titulo", x.get("bloque")), nombre)
            n, ok = cuenta.get(k, (0, 0))
            cuenta[k] = (n + 1, ok + (1 if resp.get("coincide") else 0))
    return [{"bloque": k[0], "campo": k[1], "n": n, "ok": ok, "pct": round(100.0 * ok / n)}
            for k, (n, ok) in sorted(cuenta.items())]


@app.get("/patrones", response_class=HTMLResponse)
def ver_patrones(request: Request, u=Depends(requiere("patrones.ver"))):
    reglas = _patron_reglas()
    enc = _patron_encendidas()
    unidades = [r["unidad_id"] for r in todos(
        "SELECT unidad_id FROM alze.dim_unidad WHERE activa AND tipo='produccion' ORDER BY unidad_id")]
    hall = todos("""SELECT h.*, un.nombre unidad FROM app.patron_hallazgo h
                    LEFT JOIN alze.dim_unidad un ON un.unidad_id = h.unidad_id
                    WHERE h.vigente ORDER BY h.unidad_id, h.codigo, h.hasta DESC NULLS LAST""")
    for h in hall:
        h["chispa"] = _chispa(h["serie"])
        h["regla"] = reglas.get(h["codigo"]) or {}
    abiertos = [h for h in hall if (h["unidad_id"], h["codigo"]) in enc and not h["revisado_en"]]
    revisados = [h for h in hall if h["revisado_en"]]
    ult = uno("SELECT * FROM app.patron_medicion ORDER BY medicion_id DESC LIMIT 1")
    sombra = {}
    for h in hall:
        sombra[(h["unidad_id"], h["codigo"])] = sombra.get((h["unidad_id"], h["codigo"]), 0) + 1
    por_regla = {c: sum(n for (un, cc), n in sombra.items() if cc == c) for c in reglas}
    por_seccion = {}
    for h in abiertos:
        por_seccion.setdefault((h["unidad_id"], h["unidad"]), []).append(h)
    return plantillas.TemplateResponse(request, "patrones.html", ctx(
        request, u, reglas=reglas, enc=enc, unidades=unidades, por_seccion=por_seccion, revisados=revisados,
        sombra=sombra, por_regla=por_regla, ult=ult, aciertos=_aciertos_ciego(),
        dias=((ult["hasta"] - ult["desde"]).days + 1) if ult else 0,
        puede_configurar="patrones.configurar" in u["permisos"], msg=request.query_params.get("msg")))


@app.post("/patrones/medir")
def medir_patrones(request: Request, u=Depends(requiere("patrones.configurar"))):
    try:
        with cx() as c:
            res = _patrones.medir(c, por=u["usuario"])
    except Exception as exc:
        return RedirectResponse(f"/patrones?msg=No se pudo medir: {str(exc)[:200]}. No se cambió nada de lo que ya "
                                "estaba medido.", 303)
    auditar(u, "patrones_medir", "patron_medicion", f"{res['desde']}..{res['hasta']}",
            despues={"total": res["total"], "dias": res["dias"]}, ip=ip_de(request))
    return RedirectResponse(f"/patrones?msg=Medido del {res['desde']} al {res['hasta']}: {res['total']} patrón(es) en "
                            "sombra. Sólo se ven arriba los de las secciones encendidas.", 303)


@app.post("/patrones/configurar")
async def configurar_patrones(request: Request, u=Depends(requiere("patrones.configurar"))):
    """Encender por sección y fijar los umbrales. Todo se valida aquí, no en la pantalla, y queda en la bitácora."""
    d = await request.form()
    reglas = _patron_reglas()
    unidades = [r["unidad_id"] for r in todos(
        "SELECT unidad_id FROM alze.dim_unidad WHERE activa AND tipo='produccion'")]
    nuevos_prm = {}
    for c, r in reglas.items():
        prm = dict(r["parametros"] or {})
        for k, viejo in (r["parametros"] or {}).items():
            x = (d.get(f"p|{c}|{k}") or "").strip()
            if not x:
                continue
            try:
                v = float(x.replace(",", "."))
                if v <= 0:
                    raise ValueError
            except ValueError:
                return RedirectResponse(f"/patrones?msg=No se guardó nada: el umbral «{k}» de «{r['nombre']}» tiene "
                                        "que ser un número mayor que cero.#umbrales", 303)
            prm[k] = int(v) if v.is_integer() else v
        if prm != (r["parametros"] or {}):
            nuevos_prm[c] = (r["parametros"], prm)
    antes = _patron_encendidas()
    despues = {(un, c) for un in unidades for c in reglas if d.get(f"s|{un}|{c}")}
    with cx() as c:
        for un in unidades:
            for cod in reglas:
                quiere = (un, cod) in despues
                if quiere != ((un, cod) in antes):
                    c.execute("""INSERT INTO app.patron_seccion (unidad_id, codigo, encendida, actualizado_por,
                                 actualizado_en) VALUES (%s,%s,%s,%s,now())
                                 ON CONFLICT (unidad_id, codigo) DO UPDATE SET encendida=EXCLUDED.encendida,
                                 actualizado_por=EXCLUDED.actualizado_por, actualizado_en=now()""",
                              (un, cod, quiere, u["usuario"]))
        for cod, (_, prm) in nuevos_prm.items():
            c.execute("UPDATE app.patron_regla SET parametros=%s::jsonb, actualizado_por=%s, actualizado_en=now() "
                      "WHERE codigo=%s", (json.dumps(prm), u["usuario"], cod))
    prendidas, apagadas = sorted(despues - antes), sorted(antes - despues)
    if prendidas or apagadas or nuevos_prm:
        auditar(u, "patrones_configurar", "patron_seccion", None,
                antes={"encendidas": [f"{a}|{b}" for a, b in sorted(antes)],
                       "umbrales": {k: v[0] for k, v in nuevos_prm.items()}},
                despues={"encendidas": [f"{a}|{b}" for a, b in sorted(despues)],
                         "umbrales": {k: v[1] for k, v in nuevos_prm.items()}}, ip=ip_de(request))
    return RedirectResponse(f"/patrones?msg=Guardado: {len(prendidas)} encendido(s), {len(apagadas)} apagado(s), "
                            f"{len(nuevos_prm)} regla(s) con umbral nuevo.", 303)


@app.post("/patrones/{hallazgo_id}/constancia")
async def constancia_patron(hallazgo_id: int, request: Request, u=Depends(requiere("patrones.ver"))):
    """La constancia positiva: «revisado, sin hallazgos» o el hallazgo, con fecha y quién (skill de control, §8)."""
    h = uno("SELECT * FROM app.patron_hallazgo WHERE hallazgo_id=%s", (hallazgo_id,))
    if not h:
        raise HTTPException(404, detail="Ese patrón no existe.")
    d = await request.form()
    res = (d.get("constancia") or "").strip()
    nota = (d.get("nota") or "").strip()[:800]
    if res not in ("sin_hallazgos", "hallazgo"):
        return RedirectResponse("/patrones?msg=Elige si hubo hallazgo o no.", 303)
    if res == "hallazgo" and not nota:
        return RedirectResponse("/patrones?msg=Si hubo hallazgo, escribe qué se encontró y cómo se confirmó.", 303)
    ejecutar("""UPDATE app.patron_hallazgo SET revisado_en=now(), revisado_por=%s, hasta_revisado=hasta,
                constancia=%s, nota=%s WHERE hallazgo_id=%s""", (u["usuario"], res, nota or None, hallazgo_id))
    auditar(u, "patron_constancia", "patron_hallazgo", str(hallazgo_id),
            antes={"codigo": h["codigo"], "unidad_id": h["unidad_id"], "clave": h["clave"]},
            despues={"constancia": res, "nota": nota}, ip=ip_de(request))
    return RedirectResponse("/patrones?msg=Constancia guardada. Si el patrón sigue creciendo, vuelve a aparecer.", 303)


# ===================================================================== B4
# RECEPTOR DE IMAGENES
#
# Evolution avisa por webhook cuando llega una imagen al grupo. El receptor
# la descarga, la guarda INTACTA y la registra. No interpreta nada: eso es
# B5. Separarlos permite que una falla del modelo no pierda la foto, que es
# lo unico irrecuperable — WhatsApp cifra los medios y las ligas expiran.
#
# La identificacion de seccion y fecha se deja explicitamente pendiente
# hasta B5: adivinarla del nombre del archivo seria justo el error que el
# proyecto ya documento ("la seccion se infiere del CONTENIDO, no del
# nombre").
# =====================================================================
import base64 as _b64
import hashlib as _hl
import shutil as _sh
from datetime import datetime as _dt, timedelta as _td

import httpx as _httpx

DIR_ORIGINALES = "/opt/avicola/datos/imagenes/originales"
DIR_CANONICAS = "/opt/avicola/datos/imagenes/canonicas"
MAX_BYTES = 25 * 1024 * 1024
FIRMAS = {b"\xff\xd8\xff": "jpg", b"\x89PNG\r\n\x1a\n": "png", b"RIFF": "webp"}


def _tipo_de_imagen(datos: bytes) -> str | None:
    for firma, ext in FIRMAS.items():
        if datos.startswith(firma):
            return ext
    return None


def _guardar_imagen(datos: bytes, nombre_origen: str, origen: str,
                    remitente=None, grupo=None, mensaje_id=None, usuario=None):
    """Guarda la imagen si no es duplicada. Devuelve (fila, ya_existia)."""
    if len(datos) > MAX_BYTES:
        raise ValueError(f"La imagen pesa más de {MAX_BYTES // 1024 // 1024} MB.")
    ext = _tipo_de_imagen(datos)
    if not ext:
        raise ValueError("El archivo no es una imagen reconocible (JPEG, PNG o WebP).")

    huella = _hl.sha256(datos).hexdigest()
    previa = uno("SELECT * FROM alze.imagen WHERE huella=%s", (huella,))
    if previa:
        return previa, True

    mes = _dt.now().strftime("%Y-%m")
    carpeta = os.path.join(DIR_ORIGINALES, mes)
    os.makedirs(carpeta, exist_ok=True)
    ruta = os.path.join(carpeta, f"{huella}.{ext}")
    with open(ruta, "wb") as fh:          # el original nunca se modifica
        fh.write(datos)
    os.chmod(ruta, 0o440)

    ancho, alto, nitidez = medir_imagen(datos)
    fila = uno("""INSERT INTO alze.imagen
        (huella,nombre_origen,ruta,bytes,origen,remitente,grupo_jid,mensaje_id,
         estado,recibida_por,ancho,alto,nitidez)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,'recibida',%s,%s,%s,%s) RETURNING *""",
        (huella, nombre_origen[:250], ruta, len(datos), origen,
         remitente, grupo, mensaje_id, usuario, ancho, alto, nitidez))
    return fila, False


def _buscar_base64(d, _visto=None):
    """
    El payload de Evolution cambia entre versiones, asi que se busca en
    varios lugares. El candidato se valida DECODIFICANDOLO y viendo si
    empieza con una firma de imagen: filtrar por longitud dejaba fuera
    imagenes chicas y dejaba pasar texto largo.
    """
    if not isinstance(d, dict):
        return None
    for llave in ("base64", "b64", "media", "data", "buffer", "content"):
        v = d.get(llave)
        if isinstance(v, str) and len(v) > 32:
            crudo = v.split(",", 1)[1] if v.startswith("data:") and "," in v else v
            try:
                if _tipo_de_imagen(_b64.b64decode(crudo, validate=False)):
                    return crudo
            except Exception:
                pass
    for v in d.values():
        if isinstance(v, dict):
            hallado = _buscar_base64(v)
            if hallado:
                return hallado
        elif isinstance(v, list):
            for x in v:
                hallado = _buscar_base64(x)
                if hallado:
                    return hallado
    return None


def _descargar_de_evolution(mensaje_id, cuerpo):
    """Si el webhook no trajo la imagen, se pide a Evolution."""
    url = config("evolution.url")
    instancia = config("evolution.instancia")
    llave = config("evolution.api_key")
    if not (url and instancia and llave):
        return None, "Falta configurar la URL, la instancia o la llave de Evolution."
    try:
        r = _httpx.post(
            f"{url.rstrip('/')}/chat/getBase64FromMediaMessage/{instancia}",
            headers={"apikey": llave, "Content-Type": "application/json"},
            json={"message": cuerpo.get("data", cuerpo)}, timeout=45)
        if r.status_code >= 400:
            return None, f"Evolution respondió {r.status_code}: {r.text[:160]}"
        b64 = _buscar_base64(r.json())
        return (_b64.b64decode(b64), None) if b64 else (None, "Evolution no devolvió la imagen.")
    except Exception as exc:
        return None, f"No se pudo contactar a Evolution: {str(exc)[:160]}"


@app.post("/webhook/evolution")
async def webhook_evolution(request: Request):
    """
    Endpoint que llama Evolution. No usa sesión: se protege con un token
    configurable. Sin token configurado, solo acepta desde la red interna.
    """
    esperado = config("evolution.webhook_token")
    recibido = (request.headers.get("x-alze-token")
                or request.query_params.get("token"))
    ip = ip_de(request)
    if esperado:
        if recibido != esperado:
            registrar_webhook("rechazado", "Token inválido", ip)
            raise HTTPException(401, detail="Token inválido.")
    elif not (ip.startswith("10.") or ip.startswith("192.168.") or ip in ("127.0.0.1", "")):
        registrar_webhook("rechazado", f"Sin token y desde IP externa {ip}", ip)
        raise HTTPException(401, detail="Configura evolution.webhook_token para recibir desde fuera.")

    try:
        cuerpo = await request.json()
    except Exception:
        registrar_webhook("rechazado", "Cuerpo ilegible", ip)
        return JSONResponse({"ok": False, "motivo": "cuerpo ilegible"}, status_code=400)

    ejecutar("UPDATE app.configuracion SET valor=%s WHERE clave='evolution.ultimo_contacto'",
             (_dt.now(timezone.utc).isoformat(timespec="seconds"),))

    datos = cuerpo.get("data") or {}
    evento = (cuerpo.get("event") or "").lower()
    if evento and "messages.upsert" not in evento:
        return {"ok": True, "accion": "ignorado", "motivo": f"evento {evento}"}

    clave = datos.get("key") or {}
    jid = clave.get("remoteJid") or ""
    mensaje_id = clave.get("id")
    remitente = datos.get("pushName") or clave.get("participant")

    solo_grupo = (config("evolution.solo_grupo", "true") == "true")
    grupo_cfg = config("evolution.grupo_jid")
    if solo_grupo:
        if not jid.endswith("@g.us"):
            return {"ok": True, "accion": "ignorado", "motivo": "no viene de un grupo"}
        if grupo_cfg and jid != grupo_cfg:
            return {"ok": True, "accion": "ignorado", "motivo": "otro grupo"}

    mensaje = datos.get("message") or {}
    if not any(k for k in mensaje if "imagemessage" in k.lower()) and "imageMessage" not in mensaje:
        return {"ok": True, "accion": "ignorado", "motivo": "el mensaje no trae imagen"}

    def _hay_texto_base64(d):
        if isinstance(d, dict):
            for llave in ("base64", "b64", "media", "data", "buffer", "content"):
                if isinstance(d.get(llave), str) and len(d[llave]) > 32:
                    return True
            return any(_hay_texto_base64(v) for v in d.values() if isinstance(v, (dict, list)))
        if isinstance(d, list):
            return any(_hay_texto_base64(x) for x in d)
        return False

    b64 = _buscar_base64(cuerpo)
    if not b64 and _hay_texto_base64(cuerpo):
        registrar_webhook("error", "Contenido recibido que no es una imagen", ip, mensaje_id)
        return JSONResponse({"ok": False, "motivo":
            "El contenido que llegó no es una imagen reconocible (JPEG, PNG o WebP)."},
            status_code=202)
    if b64:
        try:
            binario = _b64.b64decode(b64)
        except Exception:
            binario, error = None, "El base64 del webhook no se pudo decodificar."
        else:
            error = None
    else:
        binario, error = _descargar_de_evolution(mensaje_id, cuerpo)

    if not binario:
        registrar_webhook("error", error or "No se obtuvo la imagen", ip, mensaje_id)
        return JSONResponse({"ok": False, "motivo": error}, status_code=202)

    try:
        fila, duplicada = _guardar_imagen(
            binario, f"whatsapp-{mensaje_id or 'sin-id'}", "webhook",
            remitente=remitente, grupo=jid, mensaje_id=mensaje_id)
    except ValueError as exc:
        registrar_webhook("error", str(exc), ip, mensaje_id)
        return JSONResponse({"ok": False, "motivo": str(exc)}, status_code=202)

    registrar_webhook("duplicada" if duplicada else "recibida",
                      f"imagen {fila['imagen_id']}", ip, mensaje_id)
    return {"ok": True, "accion": "duplicada" if duplicada else "guardada",
            "imagen_id": fila["imagen_id"], "huella": fila["huella"][:16]}


def registrar_webhook(estado, detalle, ip, mensaje_id=None):
    ejecutar("""INSERT INTO app.auditoria (usuario_txt,accion,entidad,llave,despues,ip,nota)
                VALUES ('evolution',%s,'webhook',%s,%s,%s,%s)""",
             (f"webhook_{estado}", mensaje_id, json.dumps({"detalle": detalle}), ip, detalle))


# ------------------------------------------------------------------ pantalla
@app.get("/imagenes", response_class=HTMLResponse)
def ver_imagenes(request: Request, u=Depends(requiere("reportes.ver"))):
    filas = todos("""SELECT i.*, r.unidad_id, r.fecha fecha_reporte
                     FROM alze.imagen i
                     LEFT JOIN alze.reporte r ON r.reporte_id = i.reporte_id
                     ORDER BY i.recibida_en DESC LIMIT 200""")
    ultimo = config("evolution.ultimo_contacto")
    horas = None
    if ultimo:
        try:
            horas = (_dt.now(timezone.utc) - _dt.fromisoformat(ultimo)).total_seconds() / 3600
        except ValueError:
            horas = None
    limite = config_int("evolution.horas_sin_recibir", 24)
    return plantillas.TemplateResponse(request, "imagenes.html", ctx(
        request, u, filas=filas, ultimo=ultimo, horas=horas, limite=limite,
        grupo=config("evolution.grupo_nombre"),
        puede_cargar="reportes.cargar" in u["permisos"],
        resumen=uno("""SELECT count(*) total,
                          count(*) FILTER (WHERE estado='recibida') sin_identificar,
                          count(*) FILTER (WHERE estado='descartada') descartadas,
                          count(*) FILTER (WHERE reporte_id IS NOT NULL) ligadas
                       FROM alze.imagen""")))


@app.post("/imagenes/cargar")
async def cargar_imagenes(request: Request, u=Depends(requiere("reportes.cargar"))):
    """Respaldo manual: si el receptor estuvo caído, las fotos entran por aquí."""
    formulario = await request.form()
    archivos = formulario.getlist("archivos")
    guardadas = duplicadas = rechazadas = 0
    motivos = []
    for archivo in archivos:
        nombre = getattr(archivo, "filename", "")
        if not nombre:
            continue
        try:
            fila, duplicada = _guardar_imagen(await archivo.read(), nombre, "manual",
                                              usuario=u["usuario"])
            if duplicada:
                duplicadas += 1
            else:
                guardadas += 1
        except ValueError as exc:
            rechazadas += 1
            motivos.append(f"{nombre}: {exc}")
    auditar(u, "imagenes_cargar", "imagen", None,
            despues={"guardadas": guardadas, "duplicadas": duplicadas,
                     "rechazadas": rechazadas}, ip=ip_de(request))
    msg = (f"{guardadas} imagen(es) guardadas, {duplicadas} ya estaban, "
           f"{rechazadas} rechazadas.")
    if motivos:
        msg += " " + "; ".join(motivos[:3])
    return RedirectResponse(f"/imagenes?msg={msg}", 303)


@app.get("/imagenes/{imagen_id}/archivo")
def servir_imagen_recibida(imagen_id: int, request: Request,
                           u=Depends(requiere("reportes.ver"))):
    from fastapi.responses import FileResponse
    f = uno("SELECT * FROM alze.imagen WHERE imagen_id=%s", (imagen_id,))
    if not f or not os.path.isfile(f["ruta"]):
        raise HTTPException(404, detail="Esa imagen no existe.")
    return FileResponse(f["ruta"])


@app.post("/imagenes/{imagen_id}/descartar")
async def descartar_imagen(imagen_id: int, request: Request,
                           u=Depends(requiere("reportes.corregir"))):
    d = await request.form()
    ejecutar("""UPDATE alze.imagen SET estado='descartada', nota=%s
                WHERE imagen_id=%s AND estado <> 'procesada'""",
             ((d.get("nota") or "Descartada manualmente")[:300], imagen_id))
    auditar(u, "imagen_descartar", "imagen", str(imagen_id), ip=ip_de(request))
    return RedirectResponse("/imagenes?msg=Imagen descartada.", 303)


# ===================================================================== B5
# INTERPRETACION DE IMAGENES
#
# Es la tarea que se conecta al modelo. Aqui vive el disparo manual y la
# pantalla que dice que hizo, cuanto costo y cuanto tardo. El horario
# automatico es B6: se apoya en este mismo codigo.
#
# Regla que no se rompe: si el modelo no lee algo con certeza, la celda
# queda vacia y marcada. Un hueco visible se corrige; un numero inventado
# se firma sin que nadie lo note.
# =====================================================================
import threading as _th
import time as _t

def _estado_de_la_tarea(tarea_id="interpretar_imagenes"):
    """Lo que la pantalla necesita saber, leído de la bitácora y no de la memoria.

    Antes esto vivía en un diccionario del proceso web. No servía: el
    planificador corre en OTRO proceso, así que el sitio no se enteraba de
    una corrida por horario. La bitácora la ven los dos.
    """
    ultima = uno("""SELECT * FROM app.tarea_corrida WHERE tarea_id=%s
                    ORDER BY inicio DESC LIMIT 1""", (tarea_id,))
    return {"corriendo": bool(ultima and ultima["estado"] == "corriendo"),
            "desde": ultima["inicio"] if ultima else None,
            "por": ultima["disparada_por"] if ultima else None,
            "ultimo": ultima}


def _disparar(tarea_id, usuario_txt):
    """Dispara en segundo plano para no dejar colgada la petición."""
    import threading
    import planificador
    threading.Thread(target=planificador.ejecutar_tarea,
                     args=(tarea_id, usuario_txt), daemon=True).start()


@app.get("/interpretacion", response_class=HTMLResponse)
def ver_interpretacion(request: Request, u=Depends(requiere("reportes.ver"))):
    hay_credencial, fuente_credencial, nota_credencial = _credencial()
    corridas = todos("""SELECT i.*, im.nombre_origen
                        FROM alze.interpretacion i
                        LEFT JOIN alze.imagen im ON im.imagen_id = i.imagen_id
                        ORDER BY i.corrida_en DESC LIMIT 60""")
    gasto = uno("""SELECT
        COALESCE(sum(costo_usd) FILTER (WHERE corrida_en::date = current_date),0) hoy,
        COALESCE(sum(costo_usd) FILTER (WHERE corrida_en >= current_date - 30),0) mes,
        COALESCE(avg(segundos) FILTER (WHERE corrida_en >= current_date - 30),0) seg_prom,
        COALESCE(avg(costo_usd) FILTER (WHERE corrida_en >= current_date - 30),0) costo_prom,
        count(*) total FROM alze.interpretacion""")
    try:
        aviso = float(config("captura.costo_aviso_usd", "5") or 5)
    except ValueError:
        aviso = 5.0
    return plantillas.TemplateResponse(request, "interpretacion.html", ctx(
        request, u,
        corridas=corridas, gasto=gasto, aviso=aviso,
        hay_llave=hay_credencial, fuente=fuente_credencial,
        nota_credencial=nota_credencial,
        modelo=config("modelo.nombre", "claude-opus-5"),
        esfuerzo=config("modelo.esfuerzo", "high"),
        doble=(config("captura.doble_lectura", "true") == "true"),
        lote=config_int("captura.lote_max", 20),
        pendientes=uno("SELECT count(*) n FROM alze.imagen WHERE estado='recibida'")["n"],
        estado=_estado_de_la_tarea(),
        puede_ejecutar="sistema.ejecutar" in u["permisos"]))


@app.post("/interpretacion/ejecutar")
async def ejecutar_interpretacion(request: Request, u=Depends(requiere("sistema.ejecutar"))):
    """Atajo desde la pantalla de interpretación. Pasa por la misma tarea."""
    hay, _, nota = _credencial()
    if not hay:
        return RedirectResponse(f"/interpretacion?msg={nota}", 303)
    _disparar("interpretar_imagenes", u["usuario"])
    auditar(u, "interpretacion_disparar", "tarea", "interpretar_imagenes", ip=ip_de(request))
    return RedirectResponse(
        "/interpretacion?msg=Corrida iniciada. Recarga en un momento para ver el resultado.", 303)


# ===================================================================== B6
# TAREAS PROGRAMADAS
#
# El horario vive en la base y se cambia desde aqui. El planificador corre
# en su propio servicio, con prioridad baja de CPU, para que interpretar
# fotos nunca compita con Odoo ni deje lenta la pantalla de captura.
# =====================================================================
@app.get("/tareas", response_class=HTMLResponse)
def ver_tareas(request: Request, u=Depends(requiere("config.ver"))):
    import planificador
    tareas = todos("SELECT * FROM app.tarea ORDER BY orden, tarea_id")
    for t in tareas:
        t["permitida"] = _permite(u, t)
    corridas = todos("""SELECT c.*, t.nombre FROM app.tarea_corrida c
                        JOIN app.tarea t ON t.tarea_id = c.tarea_id
                        ORDER BY c.inicio DESC LIMIT 80""")
    latido = config_int("tareas.latido_seg", 60)
    vivo = uno("""SELECT max(inicio) u FROM app.tarea_corrida""")
    return plantillas.TemplateResponse(request, "tareas.html", ctx(
        request, u, tareas=tareas, corridas=corridas,
        zona=config("sistema.zona_horaria", "America/Mexico_City"),
        latido=latido, ultima_actividad=vivo["u"] if vivo else None,
        resumen=uno("""SELECT count(*) total,
                          count(*) FILTER (WHERE estado='ok') ok,
                          count(*) FILTER (WHERE estado='error') error,
                          count(*) FILTER (WHERE estado='omitida') omitidas,
                          COALESCE(sum(procesadas),0) fotos
                       FROM app.tarea_corrida WHERE inicio >= current_date - 30"""),
        puede_editar="config.editar" in u["permisos"],
        puede_ejecutar="sistema.ejecutar" in u["permisos"]))


@app.post("/tareas/{tarea_id}")
async def guardar_tarea(tarea_id: str, request: Request, u=Depends(requiere("config.editar"))):
    import planificador
    d = await request.form()
    antes = uno("SELECT * FROM app.tarea WHERE tarea_id=%s", (tarea_id,))
    if not antes:
        raise HTTPException(404, detail="Esa tarea no existe.")
    if not _permite(u, antes):
        raise HTTPException(403, detail=_SOLO_DIRECCION)

    modo = (d.get("modo") or antes["modo"]).strip()
    if modo not in ("horas", "intervalo"):
        return RedirectResponse("/tareas?msg=Modo de horario no válido.", 303)
    activa = d.get("activa") == "true"
    horas = (d.get("horas") or "").strip()
    intervalo = d.get("intervalo_min") or ""

    if modo == "horas":
        limpias = planificador.leer_horas(horas)
        if not limpias:
            return RedirectResponse(
                "/tareas?msg=No se entendió ninguna hora. Se escriben así: 07:00, 13:00, 19:00", 303)
        horas = ",".join(f"{h:02d}:{m:02d}" for h, m in limpias)
        intervalo_val = None
    else:
        try:
            intervalo_val = int(intervalo)
        except ValueError:
            return RedirectResponse("/tareas?msg=El intervalo debe ser un número de minutos.", 303)
        if not 1 <= intervalo_val <= 1440:
            return RedirectResponse(
                "/tareas?msg=El intervalo va de 1 minuto a 1440 (un día).", 303)
        horas = antes["horas"]

    ejecutar("""UPDATE app.tarea SET activa=%s, modo=%s, horas=%s, intervalo_min=%s,
                actualizado_por=%s, actualizado_en=now() WHERE tarea_id=%s""",
             (activa, modo, horas or None, intervalo_val, u["usuario"], tarea_id))
    with cx() as c:
        proxima = planificador.refrescar_proxima(c, tarea_id)
    auditar(u, "tarea_editar", "tarea", tarea_id,
            antes={k: str(antes[k]) for k in ("activa", "modo", "horas", "intervalo_min")},
            despues={"activa": activa, "modo": modo, "horas": horas,
                     "intervalo_min": intervalo_val}, ip=ip_de(request))
    aviso = ("Horario guardado." if activa else
             "Horario guardado, pero la tarea quedó APAGADA: no correrá sola.")
    if activa and proxima:
        aviso += f" La próxima corrida sería alrededor de {proxima:%d/%m %H:%M} UTC."
    return RedirectResponse(f"/tareas?msg={aviso}", 303)


@app.post("/tareas/{tarea_id}/ejecutar")
async def ejecutar_tarea_ahora(tarea_id: str, request: Request,
                               u=Depends(requiere("sistema.ejecutar"))):
    t = uno("SELECT * FROM app.tarea WHERE tarea_id=%s", (tarea_id,))
    if not t:
        raise HTTPException(404, detail="Esa tarea no existe.")
    if not _permite(u, t):
        raise HTTPException(403, detail=_SOLO_DIRECCION)
    _disparar(tarea_id, u["usuario"])
    auditar(u, "tarea_ejecutar", "tarea", tarea_id, ip=ip_de(request))
    return RedirectResponse(
        "/tareas?msg=Corrida iniciada. Si ya había una en curso, esta se omite y "
        "queda anotada como omitida.", 303)


@app.post("/imagenes/{imagen_id}/interpretar")
def interpretar_una(imagen_id: int, request: Request,
                    u=Depends(requiere("sistema.ejecutar"))):
    """
    Una sola foto, en el momento. Sirve para probar antes de soltar el lote.

    Es `def`, no `async def`, a propósito: la lectura tarda minutos y, dentro de
    un `async def`, detenía el único proceso del sitio. El 31-oct, de 08:44 a
    09:08 UTC, avicola.uaalze.com no contestó mientras se releían seis hojas.
    """
    import interprete
    guardado, resultado = interprete.procesar_una(imagen_id, procesado_por=u["usuario"])
    if "estado" in guardado:          # no se guardó: se apartó o quedó en espera
        auditar(u, "interpretacion_una", "imagen", str(imagen_id),
                despues={"estado": guardado["estado"], "motivo": guardado.get("motivo"),
                         "revision": resultado.get("revision")}, ip=ip_de(request))
        return RedirectResponse(f"/imagenes?msg={guardado.get('motivo')}", 303)
    ejecutar("UPDATE alze.interpretacion SET disparada_por=%s WHERE imagen_id=%s "
             "AND disparada_por IS NULL", (u["usuario"], imagen_id))
    auditar(u, "interpretacion_una", "imagen", str(imagen_id),
            despues=guardado, ip=ip_de(request))
    if guardado.get("ok"):
        return RedirectResponse(
            f"/validacion/{guardado['reporte_id']}?msg=Leída del modelo: "
            f"{guardado['discrepancias']} celda(s) sin coincidencia entre las dos lecturas. "
            f"{guardado.get('aviso', '')} "
            "Nada es real hasta que Control de Producción lo firme.", 303)
    return RedirectResponse(f"/imagenes?msg={guardado.get('motivo')}", 303)


# ===================================================================== B7
# CALIDAD DE FOTO
#
# La evidencia para P-25. No rechaza fotos: las mide y las cuenta, para
# que "manda fotos que no se leen" deje de ser una opinion y pase a ser
# un numero con nombre y apellido.
# =====================================================================
from medicion import medir_imagen   # medir no toca la base: vive aparte y se prueba solo


def _umbrales():
    def num(clave, defecto):
        try:
            return float(config(clave, defecto) or defecto)
        except ValueError:
            return float(defecto)
    return {"megapixeles": num("calidad.megapixeles_min", "1.5"),
            "nitidez": num("calidad.nitidez_min", "8"),
            "dudas": int(num("calidad.dudas_max", "10"))}


def _clasificar(f, u):
    """
    Devuelve (etiqueta, motivos). La calidad tecnica y la de lectura se
    reportan por separado: una foto puede estar nitida y aun asi no dejarse
    leer porque la letra esta encimada, y al reves.
    """
    motivos = []
    if f["megapixeles"] is not None and float(f["megapixeles"]) < u["megapixeles"]:
        motivos.append(f"resolución baja ({f['megapixeles']} MP)")
    if f["nitidez"] is not None and float(f["nitidez"]) < u["nitidez"]:
        motivos.append(f"foto movida o desenfocada (nitidez {f['nitidez']})")
    if f["resultado"] == "ilegible":
        motivos.append("marcada como ilegible por una persona")
    elif f["discrepancias"] and f["discrepancias"] > u["dudas"]:
        motivos.append(f"{f['discrepancias']} celdas en duda al leerla")

    if f["resultado"] in ("descartada",):
        return "descartada", motivos
    if f["resultado"] == "ilegible" or (f["discrepancias"] or 0) > u["dudas"]:
        return "mala", motivos
    if motivos:
        return "regular", motivos
    if f["resultado"] == "sin leer":
        return "sin leer", motivos
    if f["resultado"] == "con dudas":
        return "regular", [f"{f['discrepancias']} celda(s) en duda al leerla"]
    return "buena", motivos


@app.get("/calidad", response_class=HTMLResponse)
def ver_calidad(request: Request, u=Depends(requiere("reportes.ver"))):
    dias = 90
    filas = todos("""SELECT * FROM alze.v_calidad_foto
                     WHERE recibida_en >= now() - make_interval(days => %s)
                       AND (%s::text IS NULL OR unidad_id = %s::text
                            OR unidad_id IS NULL)
                     ORDER BY recibida_en DESC""", (dias, ambito(u), ambito(u)))
    umbrales = _umbrales()
    for f in filas:
        f["calidad"], f["motivos"] = _clasificar(f, umbrales)

    def agrupar(llave):
        cubos = {}
        for f in filas:
            if f["calidad"] == "descartada":
                continue
            k = f[llave] or "(sin identificar)"
            c = cubos.setdefault(k, {"clave": k, "total": 0, "buena": 0, "regular": 0,
                                     "mala": 0, "sin_leer": 0, "dudas": 0})
            c["total"] += 1
            c[{"sin leer": "sin_leer"}.get(f["calidad"], f["calidad"])] += 1
            c["dudas"] += f["discrepancias"] or 0
        for c in cubos.values():
            leidas = c["total"] - c["sin_leer"]
            c["pct_mala"] = round(c["mala"] / leidas * 100, 1) if leidas else None
            c["leidas"] = leidas
        return sorted(cubos.values(),
                      key=lambda c: (-(c["pct_mala"] or -1), -c["total"]))

    peores = sorted([f for f in filas if f["calidad"] in ("mala", "regular")],
                    key=lambda f: (-(f["discrepancias"] or 0), f["recibida_en"]))[:40]
    sin_medir = sum(1 for f in filas if f["nitidez"] is None)

    # ---- lo que se ha corregido: la evidencia para quien edita las pistas ----
    # Lo que más corrige Control de Producción (o el careo contra su Excel) es
    # exactamente lo que hay que enseñarle al lector en lectura.pistas. Sin
    # esta tabla, esa decisión se toma de memoria.
    corregido = todos("""
        SELECT c.campo, coalesce(r.unidad_id, '(sin hoja)') unidad_id, c.origen, count(*) n
        FROM alze.correccion c
        LEFT JOIN alze.reporte r ON r.reporte_id = split_part(c.llave, '|', 1)
        WHERE c.tabla = 'alze.raw_produccion'
          AND c.corregido_en >= now() - make_interval(days => %s)
          AND (%s::text IS NULL OR r.unidad_id = %s::text)
        GROUP BY 1, 2, 3""", (dias, ambito(u), ambito(u)))
    por_campo, por_seccion, por_origen = {}, {}, {}
    for c in corregido:
        por_campo[c["campo"]] = por_campo.get(c["campo"], 0) + c["n"]
        por_seccion[c["unidad_id"]] = por_seccion.get(c["unidad_id"], 0) + c["n"]
        por_origen[c["origen"]] = por_origen.get(c["origen"], 0) + c["n"]
    ejemplos_corr = todos("""
        SELECT split_part(c.llave, '|', 1) reporte_id, split_part(c.llave, '|', 2) fila, c.campo,
               c.valor_anterior, c.valor_nuevo, c.origen, c.corregido_por, c.corregido_en
        FROM alze.correccion c
        LEFT JOIN alze.reporte r ON r.reporte_id = split_part(c.llave, '|', 1)
        WHERE c.tabla = 'alze.raw_produccion'
          AND (%s::text IS NULL OR r.unidad_id = %s::text)
        ORDER BY c.corregido_en DESC LIMIT 15""", (ambito(u), ambito(u)))
    corregido_total = sum(por_campo.values())
    return plantillas.TemplateResponse(request, "calidad.html", ctx(
        request, u, filas=filas[:200], peores=peores, umbrales=umbrales, dias=dias,
        por_unidad=agrupar("unidad_id"), por_encargado=agrupar("encargado"),
        sin_medir=sin_medir,
        corregido_total=corregido_total, corregido_total_txt=f"{corregido_total:,}",
        corr_por_campo=sorted(por_campo.items(), key=lambda x: -x[1]),
        corr_por_seccion=sorted(por_seccion.items()),
        corr_por_origen=sorted(por_origen.items(), key=lambda x: -x[1]),
        ejemplos_corr=ejemplos_corr,
        nombres_campo={"total_cajas": "TOTAL · cajas", "total_restos": "TOTAL · restos"},
        nombres_origen={"control_produccion": "Control de Producción, en pantalla",
                        "excel_control_produccion": "careo contra el Excel de Control de Producción",
                        "claude": "el lector", "campo": "campo"},
        puede_marcar="reportes.corregir" in u["permisos"],
        resumen={
            "total": len(filas),
            "buena": sum(1 for f in filas if f["calidad"] == "buena"),
            "regular": sum(1 for f in filas if f["calidad"] == "regular"),
            "mala": sum(1 for f in filas if f["calidad"] == "mala"),
            "sin_leer": sum(1 for f in filas if f["calidad"] == "sin leer"),
        }))


@app.post("/imagenes/{imagen_id}/ilegible")
async def marcar_ilegible(imagen_id: int, request: Request,
                          u=Depends(requiere("reportes.corregir"))):
    """
    Marcar a mano lo que la máquina no alcanza a ver. Es un juicio de una
    persona y por eso queda con su nombre en la auditoría.
    """
    d = await request.form()
    f = uno("SELECT * FROM alze.imagen WHERE imagen_id=%s", (imagen_id,))
    if not f:
        raise HTTPException(404, detail="Esa imagen no existe.")
    if f["estado"] == "procesada":
        return RedirectResponse(
            "/imagenes?msg=Esa foto ya produjo un reporte: no se puede marcar ilegible. "
            "Si el reporte está mal, corrígelo en Validación.", 303)
    ejecutar("UPDATE alze.imagen SET estado='ilegible', nota=%s WHERE imagen_id=%s",
             ((d.get("nota") or "No se alcanza a leer").strip()[:300], imagen_id))
    auditar(u, "imagen_ilegible", "imagen", str(imagen_id),
            antes={"estado": f["estado"]}, despues={"estado": "ilegible"}, ip=ip_de(request))
    return RedirectResponse("/imagenes?msg=Foto marcada como ilegible. Queda contada en "
                            "Calidad de foto, con quién la mandó.", 303)


@app.post("/calidad/medir")
def medir_pendientes(request: Request, u=Depends(requiere("sistema.ejecutar"))):
    """Mide las fotos que entraron antes de que existiera esta medición."""
    pendientes = todos("SELECT imagen_id, ruta FROM alze.imagen "
                       "WHERE nitidez IS NULL AND estado <> 'descartada' LIMIT 500")
    medidas = fallidas = 0
    for f in pendientes:
        try:
            with open(f["ruta"], "rb") as fh:
                ancho, alto, nitidez = medir_imagen(fh.read())
        except OSError:
            ancho = alto = nitidez = None
        if nitidez is None:
            fallidas += 1
            continue
        ejecutar("UPDATE alze.imagen SET ancho=%s, alto=%s, nitidez=%s WHERE imagen_id=%s",
                 (ancho, alto, nitidez, f["imagen_id"]))
        medidas += 1
    auditar(u, "calidad_medir", "imagen", None,
            despues={"medidas": medidas, "fallidas": fallidas}, ip=ip_de(request))
    return RedirectResponse(
        f"/calidad?msg={medidas} foto(s) medidas, {fallidas} que no se pudieron abrir.", 303)


# ===================================================================== C1
# TABLERO
#
# Regla de oro de esta pantalla: nunca presentar como indicador algo que
# no se pueda rastrear hasta un papel. Cada renglon lleva su reporte y su
# foto, y todo lo que no esta firmado sale marcado como provisional.
#
# Lo que no se puede calcular NO se rellena: se dice que falta el dato y
# se dice cual. Un tablero con huecos honestos sirve; uno con numeros
# inventados hace que se tomen decisiones malas con confianza.
# =====================================================================
from datetime import timedelta as _td


def _num(clave, defecto):
    try:
        return float(config(clave, defecto) or defecto)
    except ValueError:
        return float(defecto)


def _semaforo(pct, estandar, banda):
    """
    Verde cumple, rojo no cumple, y en medio la banda que ALZE haya
    configurado. Con banda 0 el semáforo es binario, que es lo correcto
    cuando nadie ha fijado una tolerancia: inventarla es peor que no tenerla.
    """
    if pct is None or estandar is None or estandar == 0:
        return "sin_referencia"
    if float(pct) >= float(estandar):
        return "verde"
    if float(pct) >= float(estandar) - banda:
        return "amarillo"
    return "rojo"


def _dia(fecha, unidad=None):
    return todos("""
        SELECT v.*, r.reporte_id, r.estado estado_rep, i.imagen_id
        FROM alze.v_parvada_dia v
        JOIN alze.fact_existencia e
          ON e.fecha = v.fecha AND e.parvada_id = v.parvada_id AND e.vigente
        JOIN alze.reporte r ON r.reporte_id = e.reporte_id
        LEFT JOIN alze.imagen i ON i.reporte_id = r.reporte_id
        WHERE v.fecha = %s AND (%s::text IS NULL OR v.unidad_id = %s::text)
        ORDER BY v.unidad_id, v.etiqueta_reporte""", (fecha, unidad, unidad))


def _totales(filas):
    def suma(campo):
        vals = [f[campo] for f in filas if f[campo] is not None]
        return sum(vals) if vals else None
    aves = suma("ex_final")
    piezas = suma("piezas_total")
    primera, segunda = suma("primera_piezas"), suma("segunda_piezas")
    # Lo que el papel declara en el TOTAL pero no desglosa. Repartirlo entre
    # primera y segunda seria inventar; no mostrarlo hace parecer que la
    # tabla esta mal sumada. Va aparte, con su nombre.
    sin_desglosar = (piezas - (primera or 0) - (segunda or 0)) if piezas is not None else None
    return {
        "parvadas": len(filas),
        "aves": aves,
        "piezas": piezas,
        "primera": primera,
        "segunda": segunda,
        "sin_desglosar": sin_desglosar if (sin_desglosar or 0) > 0 else 0,
        "mortalidad": suma("mortalidad"),
        "pct_postura": round(piezas / aves * 100, 2) if (aves and piezas) else None,
        "pct_mortalidad": round(suma("mortalidad") / aves * 100, 4)
                          if (aves and suma("mortalidad") is not None) else None,
        "provisionales": sum(1 for f in filas if f["estado_dato"] != "validado"),
    }


def _variacion(hoy, antes):
    if hoy is None or not antes:
        return None
    return round((hoy - antes) / antes * 100, 1)


@app.get("/tablero", response_class=HTMLResponse)
def ver_tablero(request: Request, fecha: str = None, u=Depends(requiere("tablero.ver"))):
    ultima = uno("SELECT max(fecha) f FROM alze.reporte")
    if not ultima or not ultima["f"]:
        return plantillas.TemplateResponse(request, "tablero.html", ctx(
            request, u, sin_datos=True, fecha=None))
    try:
        dia = _dt.strptime(fecha, "%Y-%m-%d").date() if fecha else ultima["f"]
    except ValueError:
        dia = ultima["f"]

    banda = _num("tablero.banda_amarilla_pct", "5")
    alerta_mor = _num("tablero.alerta_mortalidad_pct", "0.15")
    dias_envase = config_int("tablero.dias_envase", 7)

    filas = _dia(dia, ambito(u))
    for f in filas:
        f["semaforo_cfg"] = _semaforo(f["pct_prod_calculado"], f["estandar_pct_postura"], banda)
        f["mortalidad_alta"] = (f["pct_mortalidad"] is not None
                                and float(f["pct_mortalidad"]) > alerta_mor)

    # ---- mortalidad acumulada, con su advertencia ----
    ids = [f["parvada_id"] for f in filas]
    acumulada = {}
    if ids:
        for a in todos("""
            SELECT e.parvada_id, sum(e.mortalidad) muertas, min(e.fecha) desde,
                   p.aves_alojadas, p.fecha_ingreso
            FROM alze.fact_existencia e
            JOIN alze.parvada p ON p.parvada_id = e.parvada_id
            WHERE e.vigente AND e.fecha <= %s AND e.parvada_id = ANY(%s)
            GROUP BY e.parvada_id, p.aves_alojadas, p.fecha_ingreso""", (dia, ids)):
            a["pct"] = (round(a["muertas"] / a["aves_alojadas"] * 100, 3)
                        if (a["aves_alojadas"] and a["muertas"] is not None) else None)
            # Solo es de verdad "de toda la vida de la parvada" si lo capturado
            # empieza el dia que la parvada entro. Si no, es de lo capturado.
            a["completa"] = bool(a["fecha_ingreso"] and a["desde"] and
                                 a["desde"] <= a["fecha_ingreso"])
            acumulada[a["parvada_id"]] = a
    for f in filas:
        f["acumulada"] = acumulada.get(f["parvada_id"])

    hoy = _totales(filas)
    ayer = _totales(_dia(dia - _td(days=1), ambito(u)))
    semana = _totales(_dia(dia - _td(days=7), ambito(u)))
    hoy["vs_ayer"] = _variacion(hoy["piezas"], ayer["piezas"])
    hoy["vs_semana"] = _variacion(hoy["piezas"], semana["piezas"])

    # ---- por unidad ----
    unidades = {}
    for f in filas:
        c = unidades.setdefault(f["unidad_id"], {"unidad_id": f["unidad_id"], "filas": []})
        c["filas"].append(f)
    por_unidad = []
    for c in unidades.values():
        t = _totales(c["filas"])
        t["unidad_id"] = c["unidad_id"]
        t["reporte_id"] = c["filas"][0]["reporte_id"]
        t["estado_rep"] = c["filas"][0]["estado_rep"]
        t["imagen_id"] = c["filas"][0]["imagen_id"]
        t["rojas"] = sum(1 for f in c["filas"] if f["semaforo_cfg"] == "rojo")
        t["sin_referencia"] = sum(1 for f in c["filas"] if f["semaforo_cfg"] == "sin_referencia")
        por_unidad.append(t)
    por_unidad.sort(key=lambda x: x["unidad_id"])

    # ---- alimento: gramos por ave y día ----
    alimento = todos("""
        SELECT a.caseta_id, c.unidad_id, sum(a.consumo_kg) kg
        FROM alze.fact_alimento_caseta a
        JOIN alze.dim_caseta c ON c.caseta_id = a.caseta_id
        WHERE a.fecha = %s AND a.vigente
          AND (%s::text IS NULL OR c.unidad_id = %s::text)
        GROUP BY a.caseta_id, c.unidad_id""", (dia, ambito(u), ambito(u)))
    aves_caseta = {}
    for f in filas:
        aves_caseta[f["caseta_id"]] = (aves_caseta.get(f["caseta_id"]) or 0) + (f["ex_final"] or 0)
    for a in alimento:
        aves = aves_caseta.get(a["caseta_id"])
        a["aves"] = aves
        a["g_ave"] = round(float(a["kg"]) * 1000 / aves, 1) if (aves and a["kg"]) else None
    kg_total = sum(float(a["kg"] or 0) for a in alimento) or None

    # ---- envases: cuánto dura lo que hay ----
    envases = todos("""
        SELECT e.unidad_id, e.tipo_envase, d.nombre, e.ex_final,
               (SELECT avg(consumo) FROM alze.fact_envases h
                 WHERE h.unidad_id = e.unidad_id AND h.tipo_envase = e.tipo_envase
                   AND h.vigente AND h.consumo IS NOT NULL
                   AND h.fecha BETWEEN %s - make_interval(days => %s) AND %s) consumo_prom
        FROM alze.fact_envases e
        LEFT JOIN alze.dim_envase d ON d.tipo_envase = e.tipo_envase
        WHERE e.fecha = %s AND e.vigente
          AND (%s::text IS NULL OR e.unidad_id = %s::text)
        ORDER BY e.unidad_id, e.tipo_envase""",
        (dia, dias_envase, dia, dia, ambito(u), ambito(u)))
    for e in envases:
        prom = float(e["consumo_prom"]) if e["consumo_prom"] else None
        e["dias"] = round(float(e["ex_final"]) / prom, 1) if (prom and e["ex_final"]) else None

    cobertura = uno("SELECT * FROM alze.v_cobertura_dia WHERE fecha=%s", (dia,)) or {
        "unidades_activas": uno("SELECT count(*) n FROM alze.dim_unidad WHERE activa")["n"],
        "unidades_con_reporte": 0, "unidades_validadas": 0}

    hay_estandar = uno("SELECT count(*) n FROM alze.estandar")["n"] > 0
    fechas = todos("SELECT DISTINCT fecha FROM alze.reporte ORDER BY fecha DESC LIMIT 60")

    return plantillas.TemplateResponse(request, "tablero.html", ctx(
        request, u, sin_datos=False, fecha=dia, fechas=[f["fecha"] for f in fechas],
        filas=filas, hoy=hoy, ayer=ayer, semana=semana, por_unidad=por_unidad,
        alimento=alimento, kg_total=kg_total, envases=envases, cobertura=cobertura,
        desde_captura=min((a["desde"] for a in acumulada.values()), default=None),
        acumulada_completa=all(a["completa"] for a in acumulada.values()) if acumulada else False,
        banda=banda, alerta_mor=alerta_mor, dias_envase=dias_envase,
        hay_estandar=hay_estandar,
        provisional=hoy["provisionales"] > 0))


# ===================================================================== C2
# EXPORTACION A EXCEL
#
# Con el formato de los libros que la seccion ya usa, para que lo que salga
# del sistema se pueda pegar en el libro de siempre. La hoja que el Excel
# de siempre no puede tener —de que reporte salio cada renglon y si esta
# firmado— es justo la que hace que el archivo se pueda auditar.
# =====================================================================
@app.get("/exportar", response_class=HTMLResponse)
def ver_exportar(request: Request, u=Depends(requiere("reportes.ver"))):
    rango = uno("SELECT min(fecha) desde, max(fecha) hasta FROM alze.reporte")
    unidades = todos("""SELECT d.unidad_id, d.nombre,
                          count(DISTINCT r.fecha) dias,
                          min(r.fecha) desde, max(r.fecha) hasta
                        FROM alze.dim_unidad d
                        LEFT JOIN alze.reporte r ON r.unidad_id = d.unidad_id
                        WHERE d.activa AND (%s::text IS NULL OR d.unidad_id = %s::text)
                        GROUP BY d.unidad_id, d.nombre
                        ORDER BY d.unidad_id""", (ambito(u), ambito(u)))
    return plantillas.TemplateResponse(request, "exportar.html", ctx(
        request, u, unidades=unidades,
        desde=(rango["desde"] if rango else None),
        hasta=(rango["hasta"] if rango else None)))


@app.get("/exportar/produccion.xlsx")
def exportar_produccion(request: Request, unidad: str, desde: str = None, hasta: str = None,
                        u=Depends(requiere("reportes.ver"))):
    import exportador
    from fastapi.responses import Response

    if not uno("SELECT 1 FROM alze.dim_unidad WHERE unidad_id=%s", (unidad,)):
        raise HTTPException(404, detail=f"La unidad «{unidad}» no existe.")
    if ambito(u) and unidad != ambito(u):
        raise HTTPException(403, detail=f"Tu usuario está limitado a la unidad {ambito(u)}.")
    rango = uno("SELECT min(fecha) d, max(fecha) h FROM alze.reporte WHERE unidad_id=%s",
                (unidad,))
    try:
        d1 = _dt.strptime(desde, "%Y-%m-%d").date() if desde else (rango and rango["d"])
        d2 = _dt.strptime(hasta, "%Y-%m-%d").date() if hasta else (rango and rango["h"])
    except ValueError:
        raise HTTPException(400, detail="Las fechas se escriben como AAAA-MM-DD.")
    if not d1 or not d2:
        return RedirectResponse(
            f"/exportar?msg=La unidad {unidad} todavía no tiene ningún reporte capturado.", 303)
    if d1 > d2:
        d1, d2 = d2, d1

    datos, resumen = exportador.construir(unidad, d1, d2)
    auditar(u, "exportar_excel", "reporte", unidad, despues=resumen, ip=ip_de(request))
    nombre = f"ALZE-{unidad}-{d1}-a-{d2}.xlsx"
    return Response(
        content=datos,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{nombre}"'})


# ===================================================================== C5
# FLUJO DIARIO — cotejar foto por foto y cerrar el dia
#
# Cotejar y firmar son dos actos distintos:
#   "Doy OK"  una persona comparo la interpretacion contra la foto y
#             corrigio lo que hacia falta. No firma nada todavia.
#   "Cerrar"  con el dia completo cotejado, se firma de una vez.
# Firmar foto por foto obligaria a decidir sin ver el dia entero, que es
# justo cuando se notan los faltantes.
# =====================================================================
def _dia_o_404(fecha):
    try:
        return _dt.strptime(fecha, "%Y-%m-%d").date()
    except ValueError:
        raise HTTPException(400, detail="La fecha se escribe como AAAA-MM-DD.")


def _reportes_del_dia(dia, unidad=None):
    return todos("""
        SELECT r.reporte_id, r.unidad_id, un.nombre unidad, r.estado,
               r.cotejado_en, r.cotejado_por, r.n_casetas_leidas, r.encargado,
               i.imagen_id,
               COUNT(*) FILTER (WHERE v.nivel='error' AND NOT v.resuelta) errores,
               COUNT(*) FILTER (WHERE v.nivel='warn'  AND NOT v.resuelta) dudas
        FROM alze.reporte r
        JOIN alze.dim_unidad un ON un.unidad_id = r.unidad_id
        LEFT JOIN alze.imagen i     ON i.reporte_id = r.reporte_id
        LEFT JOIN alze.validacion v ON v.reporte_id = r.reporte_id
        WHERE r.fecha = %s AND (%s::text IS NULL OR r.unidad_id = %s::text)
        GROUP BY r.reporte_id, r.unidad_id, un.nombre, r.estado, r.cotejado_en,
                 r.cotejado_por, r.n_casetas_leidas, r.encargado, i.imagen_id
        ORDER BY (r.cotejado_en IS NOT NULL), r.unidad_id""", (dia, unidad, unidad))


def _siguiente_pendiente(dia, unidad=None):
    f = uno("""SELECT r.reporte_id FROM alze.reporte r
               WHERE r.fecha=%s AND r.cotejado_en IS NULL
                 AND (%s::text IS NULL OR r.unidad_id = %s::text)
               ORDER BY r.unidad_id LIMIT 1""", (dia, unidad, unidad))
    return f["reporte_id"] if f else None


@app.get("/dia")
def ver_dias(request: Request, u=Depends(requiere("reportes.ver"))):
    """
    La lista de días vive ahora en Semana (desde el 5-nov-2026): la misma
    tabla, pero de lunes a domingo y con lo que llegó, se leyó y tiene dudas.
    La ruta vieja se queda para los favoritos y el historial del navegador.
    """
    return RedirectResponse("/semana", 301)


@app.get("/dia/{fecha}", response_class=HTMLResponse)
def ver_dia(fecha: str, request: Request, u=Depends(requiere("reportes.ver"))):
    dia = _dia_o_404(fecha)
    resumen = uno("SELECT * FROM alze.v_dia WHERE fecha=%s", (dia,))
    reportes = _reportes_del_dia(dia, u["unidad_id"])
    # fase 2: lo que falta para firmar cada hoja, con el mismo cálculo del cotejo (y el candado del cierre)
    _marcas_de_hojas(reportes)
    exige = _exige_resolver()
    con_marcas = [r for r in reportes if r["estado"] != "validado" and r.get("faltan")]
    fotos_sin_leer = todos("""
        SELECT imagen_id, nombre_origen, recibida_en, remitente, estado, nota
        FROM alze.imagen
        WHERE estado IN ('recibida','ilegible','error')
          AND COALESCE(fecha_detectada, recibida_en::date) = %s
        ORDER BY recibida_en""", (dia,))
    return plantillas.TemplateResponse(request, "dia.html", ctx(
        request, u, dia=dia, resumen=resumen, reportes=reportes,
        fotos_sin_leer=fotos_sin_leer,
        siguiente=_siguiente_pendiente(dia, u["unidad_id"]),
        con_marcas=con_marcas if exige else [], exige_resolver=exige,
        sin_ciego=[r for r in reportes if r["estado"] != "validado" and "reportes.validar" in u["permisos"]
                   and _falta_ciego(r["reporte_id"], u)],
        exigir_cotejo=(config("flujo.exigir_cotejo", "true") == "true"),
        personas=todos("""SELECT persona_id, nombre, tipo FROM app.persona
                          WHERE activa ORDER BY nombre"""),
        puede_cotejar="reportes.corregir" in u["permisos"],
        puede_firmar="reportes.validar" in u["permisos"]))


@app.post("/dia/{fecha}/ok/{reporte_id}")
async def cotejar_reporte(fecha: str, reporte_id: str, request: Request,
                          u=Depends(requiere("reportes.corregir"))):
    """«Doy OK»: la interpretación ya se comparó contra la foto. No es la firma."""
    dia = _dia_o_404(fecha)
    rep = uno("SELECT * FROM alze.reporte WHERE reporte_id=%s", (reporte_id,))
    if not rep or rep["fecha"] != dia:
        raise HTTPException(404, detail="Ese reporte no es de ese día.")
    d = await request.form()
    errores = uno("""SELECT count(*) n FROM alze.validacion
                     WHERE reporte_id=%s AND nivel='error' AND NOT resuelta""",
                  (reporte_id,))["n"]
    if errores and not d.get("aun_con_errores"):
        return RedirectResponse(
            f"/validacion/{reporte_id}?dia={dia}&msg=Ese reporte todavía tiene {errores} "
            "error(es) sin resolver. Corrígelos, o marca la casilla para dar OK de todos modos "
            "dejando dicho por qué.", 303)
    ejecutar("""UPDATE alze.reporte SET cotejado_en=now(), cotejado_por=%s, cotejo_nota=%s
                WHERE reporte_id=%s""",
             (u["usuario"], (d.get("nota") or "").strip()[:500] or None, reporte_id))
    auditar(u, "reporte_cotejar", "reporte", reporte_id,
            despues={"errores_abiertos": errores}, ip=ip_de(request))
    siguiente = _siguiente_pendiente(dia, u["unidad_id"])
    if siguiente:
        return RedirectResponse(f"/validacion/{siguiente}?dia={dia}"
                                f"&msg={reporte_id} cotejado. Sigue el siguiente.", 303)
    return RedirectResponse(f"/dia/{dia}?msg=Cotejaste todo el día. "
                            "Ya se puede cerrar y firmar.", 303)


@app.post("/dia/{fecha}/reabrir/{reporte_id}")
async def reabrir_cotejo(fecha: str, reporte_id: str, request: Request,
                         u=Depends(requiere("reportes.corregir"))):
    dia = _dia_o_404(fecha)
    rep = uno("SELECT * FROM alze.reporte WHERE reporte_id=%s", (reporte_id,))
    if not rep:
        raise HTTPException(404, detail="Ese reporte no existe.")
    if rep["estado"] == "validado":
        return RedirectResponse(f"/dia/{dia}?msg=Ese reporte ya está firmado: "
                                "no se puede volver a abrir el cotejo.", 303)
    ejecutar("UPDATE alze.reporte SET cotejado_en=NULL, cotejado_por=NULL "
             "WHERE reporte_id=%s", (reporte_id,))
    auditar(u, "reporte_reabrir_cotejo", "reporte", reporte_id, ip=ip_de(request))
    return RedirectResponse(f"/dia/{dia}?msg=Cotejo reabierto.", 303)


@app.post("/dia/{fecha}/cerrar")
async def cerrar_dia(fecha: str, request: Request, u=Depends(requiere("reportes.validar"))):
    """
    La firma del día completo. Doble rastro: el usuario que la captura y la
    persona que responde por el dato, que pueden no ser la misma.
    """
    dia = _dia_o_404(fecha)
    d = await request.form()
    reportes = _reportes_del_dia(dia)
    if not reportes:
        return RedirectResponse(f"/dia/{dia}?msg=Ese día no tiene ningún reporte que firmar.", 303)

    sin_cotejar = [r for r in reportes if not r["cotejado_en"]]
    if sin_cotejar and config("flujo.exigir_cotejo", "true") == "true":
        return RedirectResponse(
            f"/dia/{dia}?msg=Faltan {len(sin_cotejar)} reporte(s) por cotejar. "
            "Primero se compara cada foto contra su interpretación; después se firma.", 303)

    # El candado también aquí (fase 2): firmar el día no es la puerta trasera de firmar foto por foto.
    por_firmar = [r for r in reportes if r["estado"] != "validado"]
    try:
        _marcas_de_hojas(por_firmar, estricto=True)
    except Exception:
        return RedirectResponse(f"/dia/{dia}?msg=No se firmó: no se pudo contar lo que falta para firmar. "
                                "Es una falla del servidor, no de las hojas; avisa a sistemas.", 303)
    con_marcas = [r for r in por_firmar if r["faltan"]]
    if con_marcas and _exige_resolver():
        lista = ", ".join(f"{r['unidad_id']} ({r['faltan']})" for r in con_marcas)
        return RedirectResponse(
            f"/dia/{dia}?msg=No se firmó: {len(con_marcas)} hoja(s) tienen puntos sin resolver, {lista}. "
            "Ábrelas, cierra cada marca con su causa y vuelve a cerrar el día.", 303)
    # Y el cotejo a ciegas (fase 3), hoja por hoja, de quien cierra el día.
    sin_ciego = [r for r in por_firmar if _falta_ciego(r["reporte_id"], u)]
    if sin_ciego:
        lista = ", ".join(r["unidad_id"] for r in sin_ciego)
        return RedirectResponse(
            f"/dia/{dia}?msg=No se firmó: falta tu cotejo a ciegas en {len(sin_ciego)} hoja(s), {lista}. Abre cada "
            "una y pulsa «Cotejo a ciegas»; después vuelve a cerrar el día.", 303)

    persona_id = d.get("persona_id") or None
    persona_id = int(persona_id) if persona_id else None
    if not persona_id:
        # La liga vive en app.usuario.persona_id, como en el dictamen. Antes se
        # buscaba en app.persona.usuario_id, que no existe, y cerrar el día con la
        # opción por omisión daba 500 (H3, 2026-10-22).
        p = uno("SELECT persona_id FROM app.usuario WHERE usuario_id=%s", (u["usuario_id"],))
        persona_id = p["persona_id"] if p else None
    if not persona_id:
        return RedirectResponse(
            f"/dia/{dia}?msg=Falta decir quién firma. Tu usuario no está ligado a ninguna "
            "persona del catálogo, así que hay que elegirla a mano.", 303)

    p = uno("SELECT nombre FROM app.persona WHERE persona_id=%s", (persona_id,))
    nombre_firma = (p or {}).get("nombre") or u["nombre"]
    nota = (d.get("nota") or "").strip()[:500] or None
    firmados = 0
    for r in reportes:
        if r["estado"] == "validado":
            continue
        ejecutar("UPDATE alze.reporte SET estado='validado' WHERE reporte_id=%s",
                 (r["reporte_id"],))
        for t in ("fact_produccion", "fact_existencia", "fact_alimento_caseta",
                  "fact_alimento_silo", "fact_envases"):
            ejecutar(f"UPDATE alze.{t} SET estado='validado' "
                     f"WHERE reporte_id=%s AND vigente", (r["reporte_id"],))
        cifras = _cifras_hoja(r["reporte_id"])
        ejecutar("""INSERT INTO alze.validacion_control
                    (reporte_id,resultado,validado_por,usuario_id,persona_id,observaciones,
                     huella_cifras,huella_foto,cifras,sin_resolver)
                    VALUES (%s,'aprobado',%s,%s,%s,%s,%s,%s,%s::jsonb,%s)""",
                 (r["reporte_id"], nombre_firma, u["usuario_id"], persona_id,
                  nota or "Firmado en el cierre del día",
                  marcas.huella(cifras), _huella_foto(r["reporte_id"]), json.dumps(cifras), r.get("faltan") or 0))
        firmados += 1

    ejecutar("""INSERT INTO alze.cierre_dia (fecha,usuario_id,usuario_txt,persona_id,reportes,nota)
                VALUES (%s,%s,%s,%s,%s,%s)
                ON CONFLICT (fecha) DO UPDATE SET cerrado_en=now(),
                  usuario_id=EXCLUDED.usuario_id, usuario_txt=EXCLUDED.usuario_txt,
                  persona_id=EXCLUDED.persona_id, reportes=EXCLUDED.reportes,
                  nota=EXCLUDED.nota""",
             (dia, u["usuario_id"], u["usuario"], persona_id, len(reportes), nota))
    auditar(u, "dia_cerrar", "dia", str(dia),
            despues={"reportes": len(reportes), "firmados": firmados,
                     "persona_id": persona_id}, ip=ip_de(request))
    return RedirectResponse(
        f"/reporte/dia/{dia}?msg=Día cerrado: {firmados} reporte(s) firmados. "
        "Estos datos ya no son provisionales.", 303)


# ===================================================================== C4
# EL REPORTE FORMAL
#
# El tablero responde "como vamos"; el reporte responde "que dice el papel
# de este dia". Son dos cosas distintas y por eso conviven: el reporte
# reproduce el formato oficial y se puede imprimir tal cual.
# =====================================================================
@app.get("/reporte/dia/{fecha}", response_class=HTMLResponse)
def reporte_del_dia(fecha: str, request: Request, u=Depends(requiere("reportes.ver"))):
    dia = _dia_o_404(fecha)
    resumen = uno("SELECT * FROM alze.v_dia WHERE fecha=%s", (dia,))
    filas = todos("""SELECT * FROM alze.v_universo WHERE fecha=%s
                     AND (%s::text IS NULL OR unidad_id = %s::text)
                     ORDER BY unidad_id, parvada""", (dia, ambito(u), ambito(u)))
    envases = todos("""SELECT e.unidad_id, e.tipo_envase, d.nombre,
                              e.ex_inicial, e.recibido, e.consumo, e.ex_final
                       FROM alze.fact_envases e
                       LEFT JOIN alze.dim_envase d ON d.tipo_envase = e.tipo_envase
                       WHERE e.fecha=%s AND e.vigente
                         AND (%s::text IS NULL OR e.unidad_id = %s::text)
                       ORDER BY e.unidad_id, e.tipo_envase""",
                    (dia, ambito(u), ambito(u)))
    silos = todos("""SELECT s.silo_id, s.unidad_id, a.tipo_alimento,
                            a.ex_inicial_kg, a.entrada_kg, a.consumo_kg, a.ex_final_kg
                     FROM alze.fact_alimento_silo a
                     JOIN alze.dim_silo s ON s.silo_id = a.silo_id
                     WHERE a.fecha=%s AND a.vigente
                     ORDER BY s.unidad_id, s.silo_id""", (dia,))
    reportes = _reportes_del_dia(dia, ambito(u))

    def total(campo):
        vals = [f[campo] for f in filas if f[campo] is not None]
        return sum(vals) if vals else None

    totales = {c: total(c) for c in (
        "ex_inicial", "entradas", "mortalidad", "salidas", "ex_final",
        "bueno_piezas", "b1_piezas", "extra_piezas", "roto1_piezas", "roto2_piezas",
        "manchado_piezas", "fragil1_piezas", "fragil2_piezas", "yema_piezas",
        "primera_piezas", "segunda_piezas", "piezas_total", "sin_desglosar_piezas",
        "alimento_kg")}
    totales["pct_postura"] = (round(totales["piezas_total"] / totales["ex_final"] * 100, 2)
                              if (totales["ex_final"] and totales["piezas_total"]) else None)
    return plantillas.TemplateResponse(request, "reporte.html", ctx(
        request, u, dia=dia, filas=filas, totales=totales, envases=envases, silos=silos,
        resumen=resumen, reportes=reportes,
        provisional=any(not f["firmado"] for f in filas)))


# ===================================================================== C5b
# TABLAS DINAMICAS
#
# El universo es alze.v_universo: un renglon por parvada y dia. Se agrupa
# aqui y no en SQL armado a mano porque las dimensiones y medidas son una
# lista cerrada: nada de lo que escriba el usuario llega a la consulta.
# =====================================================================
DIMENSIONES = {
    "fecha": ("Día", "fecha"),
    "semana_iso": ("Semana", "semana_iso"),
    "mes": ("Mes", "mes"),
    "unidad_id": ("Unidad", "unidad_id"),
    "parvada": ("Parvada", "parvada"),
    "raza": ("Raza", "raza"),
    "color_huevo": ("Color de huevo", "color_huevo"),
    "encargado": ("Encargado", "encargado"),
    "estado_dato": ("Estado del dato", "estado_dato"),
    "edad_semanas": ("Edad (semanas)", "edad_semanas"),
}

MEDIDAS = {
    "piezas_total": ("Piezas totales", "suma"),
    "primera_piezas": ("Piezas de primera", "suma"),
    "segunda_piezas": ("Piezas de segunda", "suma"),
    "sin_desglosar_piezas": ("Piezas sin desglosar", "suma"),
    "bueno_piezas": ("Bueno", "suma"),
    "b1_piezas": ("B1", "suma"),
    "extra_piezas": ("Extra", "suma"),
    "ex_final": ("Aves", "suma"),
    "mortalidad": ("Mortalidad", "suma"),
    "alimento_kg": ("Alimento (kg)", "suma"),
    "pct_prod_calculado": ("% de postura", "promedio"),
}


def _universo(desde, hasta, solo_firmados=False, unidad=None):
    return todos("""SELECT * FROM alze.v_universo
                    WHERE fecha BETWEEN %s AND %s
                      AND (NOT %s OR firmado)
                      AND (%s::text IS NULL OR unidad_id = %s::text)
                    ORDER BY fecha, unidad_id, parvada""",
                 (desde, hasta, solo_firmados, unidad, unidad))


def pivotar(filas, dim_fila, dim_col, medida):
    """Agrupa en memoria. Devuelve (encabezados, renglones, totales)."""
    _, modo = MEDIDAS[medida]
    cubos, columnas, llaves_fila = {}, set(), []
    for f in filas:
        kf = f.get(dim_fila)
        kf = "(sin dato)" if kf is None else str(kf)
        kc = "Total" if not dim_col else ("(sin dato)" if f.get(dim_col) is None
                                          else str(f[dim_col]))
        columnas.add(kc)
        if kf not in llaves_fila:
            llaves_fila.append(kf)
        v = f.get(medida)
        if v is None:
            # Un renglon sin esa medida sigue existiendo como fila: que aparezca
            # vacio dice "no hay dato", que desaparezca diria "no existe".
            continue
        c = cubos.setdefault((kf, kc), {"suma": 0.0, "n": 0})
        c["suma"] += float(v)
        c["n"] += 1

    def limpio(v):
        """205146.0 se lee peor que 205,146: si es entero, se muestra entero."""
        return int(v) if float(v).is_integer() else v

    def valor(c):
        if not c or not c["n"]:
            return None
        return limpio(round(c["suma"] / c["n"], 2) if modo == "promedio"
                      else round(c["suma"], 2))

    encabezados = sorted(columnas)
    renglones = []
    for kf in sorted(llaves_fila):
        celdas = [valor(cubos.get((kf, kc))) for kc in encabezados]
        vivos = [c for c in celdas if c is not None]
        renglones.append({"clave": kf, "celdas": celdas,
                          "total": limpio(round(sum(vivos) / len(vivos), 2) if modo == "promedio"
                                          else sum(vivos)) if vivos else None})
    totales = []
    for i, _ in enumerate(encabezados):
        vivos = [r["celdas"][i] for r in renglones if r["celdas"][i] is not None]
        totales.append(limpio(round(sum(vivos) / len(vivos), 2) if modo == "promedio"
                              else sum(vivos)) if vivos else None)
    gran = [r["total"] for r in renglones if r["total"] is not None]
    return encabezados, renglones, totales, (
        limpio(round(sum(gran) / len(gran), 2) if modo == "promedio" else sum(gran))
        if gran else None)


def _parametros(fila, columna, medida, desde, hasta):
    fila = fila if fila in DIMENSIONES else "unidad_id"
    columna = columna if columna in DIMENSIONES else ""
    medida = medida if medida in MEDIDAS else "piezas_total"
    rango = uno("SELECT min(fecha) d, max(fecha) h FROM alze.reporte")
    try:
        d1 = _dt.strptime(desde, "%Y-%m-%d").date() if desde else (rango and rango["d"])
        d2 = _dt.strptime(hasta, "%Y-%m-%d").date() if hasta else (rango and rango["h"])
    except ValueError:
        d1, d2 = (rango and rango["d"]), (rango and rango["h"])
    return fila, columna, medida, d1, d2


@app.get("/tablero/pivote", response_class=HTMLResponse)
def ver_pivote(request: Request, fila: str = "unidad_id", columna: str = "",
               medida: str = "piezas_total", desde: str = None, hasta: str = None,
               solo_firmados: str = "", u=Depends(requiere("tablero.ver"))):
    fila, columna, medida, d1, d2 = _parametros(fila, columna, medida, desde, hasta)
    if not d1:
        return plantillas.TemplateResponse(request, "pivote.html", ctx(
            request, u, sin_datos=True, dimensiones=DIMENSIONES, medidas=MEDIDAS))
    solo = solo_firmados == "si"
    universo = _universo(d1, d2, solo, ambito(u))
    encabezados, renglones, totales, gran = pivotar(universo, fila, columna, medida)
    return plantillas.TemplateResponse(request, "pivote.html", ctx(
        request, u, sin_datos=False, dimensiones=DIMENSIONES, medidas=MEDIDAS,
        fila=fila, columna=columna, medida=medida, desde=d1, hasta=d2, solo_firmados=solo,
        encabezados=encabezados, renglones=renglones, totales=totales, gran=gran,
        universo=len(universo),
        sin_firmar=sum(1 for f in universo if not f["firmado"])))


@app.get("/tablero/pivote.xlsx")
def descargar_pivote(request: Request, fila: str = "unidad_id", columna: str = "",
                     medida: str = "piezas_total", desde: str = None, hasta: str = None,
                     solo_firmados: str = "", u=Depends(requiere("tablero.ver"))):
    import exportador
    from fastapi.responses import Response
    fila, columna, medida, d1, d2 = _parametros(fila, columna, medida, desde, hasta)
    if not d1:
        return RedirectResponse("/tablero/pivote?msg=Todavía no hay datos que exportar.", 303)
    solo = solo_firmados == "si"
    universo = _universo(d1, d2, solo, ambito(u))
    pivote = pivotar(universo, fila, columna, medida)
    datos = exportador.libro_pivote(universo, pivote, DIMENSIONES, MEDIDAS,
                                    fila, columna, medida, d1, d2, solo)
    auditar(u, "exportar_pivote", "tablero", None,
            despues={"fila": fila, "columna": columna, "medida": medida,
                     "renglones": len(universo)}, ip=ip_de(request))
    nombre = f"ALZE-dinamica-{medida}-{d1}-a-{d2}.xlsx"
    return Response(
        content=datos,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{nombre}"'})


def _credencial():
    """¿Con qué se va a hablar con el modelo, y eso cuesta aparte o no?"""
    import interprete
    return interprete.credenciales({"api_key": config("modelo.api_key")})


# ===================================================================== C6
# LABORATORIO — solo root
#
# Correr la cadena paso a paso y ver que devuelve cada pieza. Regla del
# lugar: NADA se escribe hasta que se pida explicitamente. Los pasos de
# lectura corren "en seco": ensenan el resultado y no tocan la base.
#
# Es de root porque gasta dinero en llamadas al modelo y porque ensena
# salidas crudas que fuera de contexto se malinterpretan.
# =====================================================================
def _anotar(imagen_id, paso, usuario, salida, en_seco=True, simulado=False,
            segundos=None, costo=None, resumen=None):
    ejecutar("""INSERT INTO app.laboratorio
                (imagen_id,paso,usuario_txt,en_seco,simulado,segundos,costo_usd,resumen,salida)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
             (imagen_id, paso, usuario, en_seco, simulado, segundos, costo,
              (resumen or "")[:400] or None, json.dumps(salida, default=str)[:200000]))


def _cliente_de_prueba(modo):
    """
    'demostracion' recorre el flujo sin llave y sin gastar, pero lo que
    devuelve es inventado y no se puede guardar. 'real' llama al modelo.
    """
    import interprete
    if modo == "demostracion":
        return interprete.ClienteDemostracion(), None
    hay, fuente, nota = _credencial()
    if not hay:
        return None, (nota + " Mientras tanto puedes recorrer el flujo con el cliente de "
                             "demostración, pero esa lectura es inventada y no se guarda.")
    # Misma regla que interprete.interpretar(): con llave, el SDK; si no, el
    # cliente de la máquina sobre la suscripción. Antes aquí se armaba siempre
    # el del SDK, que con el candado de costo puesto se niega a nacer y tumbaba
    # la «lectura real» con un 500 (H4, 2026-10-22).
    try:
        if fuente in ("llave", "llave_ambiente"):
            return interprete.ClienteAnthropic(
                config("modelo.api_key"), config("modelo.nombre", "claude-opus-5"),
                config("modelo.esfuerzo", "high"), config("modelo.max_tokens", "32000"),
                (config("modelo.precio_entrada_usd_m", "4"),
                 config("modelo.precio_salida_usd_m", "20"))), None
        return interprete.ClienteClaudeCode(
            modelo=config("modelo.nombre", "claude-opus-5")), None
    except ImportError:
        return None, "Falta instalar el SDK del modelo en el servidor."
    except RuntimeError as exc:
        return None, f"No se pudo preparar el cliente del modelo: {exc}"


@app.get("/laboratorio", response_class=HTMLResponse)
def ver_laboratorio(request: Request, u=Depends(requiere("sistema.laboratorio"))):
    imagenes = todos("""SELECT i.*, r.reporte_id rep, r.estado estado_rep
                        FROM alze.imagen i
                        LEFT JOIN alze.reporte r ON r.reporte_id = i.reporte_id
                        ORDER BY i.recibida_en DESC LIMIT 40""")
    ultimo = config("evolution.ultimo_contacto")
    return plantillas.TemplateResponse(request, "laboratorio.html", ctx(
        request, u, imagenes=imagenes,
        carpeta=DIR_ORIGINALES, canonicas=DIR_CANONICAS,
        hay_llave=_credencial()[0], credencial=_credencial(),
        evolution={"url": config("evolution.url"),
                   "instancia": config("evolution.instancia"),
                   "grupo": config("evolution.grupo_nombre"),
                   "grupo_jid": config("evolution.grupo_jid"),
                   "token": bool(config("evolution.webhook_token")),
                   "ultimo": ultimo},
        ensayos=todos("""SELECT l.*, i.nombre_origen FROM app.laboratorio l
                         LEFT JOIN alze.imagen i ON i.imagen_id = l.imagen_id
                         ORDER BY l.corrida_en DESC LIMIT 30""")))


@app.post("/laboratorio/simular-llegada")
async def simular_llegada(request: Request, u=Depends(requiere("sistema.laboratorio"))):
    """
    Mete una foto por el MISMO camino que usa el webhook, sin depender de
    WhatsApp. Si entra por aquí y no entra por el grupo, el problema está en
    Evolution y no en el receptor.
    """
    formulario = await request.form()
    archivo = formulario.get("archivo")
    if not archivo or not getattr(archivo, "filename", ""):
        return RedirectResponse("/laboratorio?msg=No elegiste ningún archivo.", 303)
    datos = await archivo.read()
    try:
        fila, duplicada = _guardar_imagen(datos, archivo.filename, "manual",
                                          usuario=u["usuario"])
    except ValueError as exc:
        _anotar(None, "simular_llegada", u["usuario"], {"error": str(exc)},
                resumen=str(exc))
        return RedirectResponse(f"/laboratorio?msg={exc}", 303)
    _anotar(fila["imagen_id"], "simular_llegada", u["usuario"],
            {"huella": fila["huella"], "bytes": fila["bytes"], "ruta": fila["ruta"],
             "duplicada": duplicada, "ancho": fila.get("ancho"), "alto": fila.get("alto"),
             "nitidez": str(fila.get("nitidez"))},
            en_seco=False,
            resumen=("Ya estaba: la huella coincide con una foto anterior."
                     if duplicada else f"Guardada en {fila['ruta']}"))
    auditar(u, "laboratorio_simular", "imagen", str(fila["imagen_id"]), ip=ip_de(request))
    aviso = ("Esa foto ya estaba (misma huella): no se duplicó."
             if duplicada else "Foto recibida y medida.")
    return RedirectResponse(f"/laboratorio/{fila['imagen_id']}?msg={aviso}", 303)


@app.get("/laboratorio/{imagen_id}", response_class=HTMLResponse)
def ver_ensayo(imagen_id: int, request: Request, u=Depends(requiere("sistema.laboratorio"))):
    img = uno("""SELECT i.*, r.reporte_id rep, r.estado estado_rep, r.fecha fecha_rep
                 FROM alze.imagen i
                 LEFT JOIN alze.reporte r ON r.reporte_id = i.reporte_id
                 WHERE i.imagen_id=%s""", (imagen_id,))
    if not img:
        raise HTTPException(404, detail="Esa imagen no existe.")
    ensayos = todos("""SELECT * FROM app.laboratorio WHERE imagen_id=%s
                       ORDER BY corrida_en DESC LIMIT 20""", (imagen_id,))
    ultima_lectura = next((e for e in ensayos if e["paso"] in ("leer", "leer_bloque")), None)
    return plantillas.TemplateResponse(request, "ensayo.html", ctx(
        request, u, img=img, ensayos=ensayos, ultima_lectura=ultima_lectura,
        bloques=list(_bloques_lab()),
        existe_archivo=os.path.isfile(img["ruta"]),
        hay_llave=_credencial()[0], credencial=_credencial(),
        doble=(config("captura.doble_lectura", "true") == "true")))


def _bloques_lab():
    import interprete
    return interprete.CAMPOS.keys()


@app.post("/laboratorio/{imagen_id}/preparar")
async def lab_preparar(imagen_id: int, request: Request,
                       u=Depends(requiere("sistema.laboratorio"))):
    """Paso 1: no llama al modelo, no cuesta nada, no escribe nada."""
    import interprete
    img = uno("SELECT * FROM alze.imagen WHERE imagen_id=%s", (imagen_id,))
    if not img:
        raise HTTPException(404, detail="Esa imagen no existe.")
    if not os.path.isfile(img["ruta"]):
        return RedirectResponse(f"/laboratorio/{imagen_id}?msg="
                                "El archivo ya no está en disco.", 303)
    inicio = _t.time()
    datos, notas = interprete.preparar_imagen(img["ruta"])
    notas["bytes_original"] = img["bytes"]
    notas["bytes_preparada"] = len(datos)
    _anotar(imagen_id, "preparar", u["usuario"], notas,
            segundos=round(_t.time() - inicio, 2),
            resumen=(f"{notas.get('original')} → {notas.get('final')}, "
                     f"{img['bytes']:,} → {len(datos):,} bytes"
                     if notas.get("preparada") else
                     f"No se pudo preparar: {notas.get('motivo')}"))
    return RedirectResponse(f"/laboratorio/{imagen_id}?msg=Preparación hecha. "
                            "No se llamó al modelo ni se escribió nada.", 303)


@app.post("/laboratorio/{imagen_id}/leer")
async def lab_leer(imagen_id: int, request: Request,
                   u=Depends(requiere("sistema.laboratorio"))):
    """
    Paso 2: llama al modelo y ENSEÑA lo que devolvió, sin guardar nada en la
    capa cruda. Se puede pedir un solo bloque para no pagar los cinco.
    """
    import interprete
    d = await request.form()
    modo = d.get("modo") or "real"
    cliente, error = _cliente_de_prueba(modo)
    if error:
        return RedirectResponse(f"/laboratorio/{imagen_id}?msg={error}", 303)
    bloque = d.get("bloque") or ""
    bloques = [bloque] if bloque and bloque != "todos" else None
    doble = d.get("doble") == "si"

    inicio = _t.time()
    r = interprete.interpretar(imagen_id, cliente=cliente, doble=doble, bloques=bloques)
    segundos = round(_t.time() - inicio, 2)
    if not r.get("ok") and not r.get("bloques"):
        _anotar(imagen_id, "leer", u["usuario"], r, segundos=segundos,
                simulado=(modo == "demostracion"), resumen=r.get("motivo"))
        return RedirectResponse(f"/laboratorio/{imagen_id}?msg={r.get('motivo')}", 303)

    resumen = (f"{len(r.get('bloques', {}))} bloque(s), "
               f"{len(r.get('discrepancias', []))} celda(s) sin coincidencia, "
               f"${r.get('costo_usd', 0):.4f}")
    _anotar(imagen_id, "leer_bloque" if bloques else "leer", u["usuario"], r,
            segundos=segundos, costo=r.get("costo_usd"),
            simulado=(modo == "demostracion"), resumen=resumen)
    auditar(u, "laboratorio_leer", "imagen", str(imagen_id),
            despues={"modo": modo, "bloques": bloques, "costo": r.get("costo_usd")},
            ip=ip_de(request))
    return RedirectResponse(
        f"/laboratorio/{imagen_id}?msg=Lectura hecha en seco: {resumen}. "
        "Todavía no se ha escrito nada en la base.", 303)


@app.post("/laboratorio/{imagen_id}/guardar")
async def lab_guardar(imagen_id: int, request: Request,
                      u=Depends(requiere("sistema.laboratorio"))):
    """Paso 3: el primero que SÍ escribe. Se pide aparte, a propósito."""
    import interprete
    ensayo = uno("""SELECT * FROM app.laboratorio WHERE imagen_id=%s
                    AND paso IN ('leer','leer_bloque')
                    ORDER BY corrida_en DESC LIMIT 1""", (imagen_id,))
    if not ensayo:
        return RedirectResponse(f"/laboratorio/{imagen_id}?msg="
                                "Primero hay que leer la foto.", 303)
    if ensayo["simulado"]:
        return RedirectResponse(
            f"/laboratorio/{imagen_id}?msg=Esa lectura vino del cliente de demostración: "
            "son datos inventados y no se guardan. Configura la llave de API para leer "
            "de verdad.", 303)
    guardado = interprete.guardar(ensayo["salida"], procesado_por=u["usuario"])
    _anotar(imagen_id, "guardar", u["usuario"], guardado, en_seco=False,
            resumen=guardado.get("motivo") or f"Reporte {guardado.get('reporte_id')}")
    auditar(u, "laboratorio_guardar", "imagen", str(imagen_id), despues=guardado,
            ip=ip_de(request))
    if not guardado.get("ok"):
        return RedirectResponse(f"/laboratorio/{imagen_id}?msg={guardado.get('motivo')}", 303)
    return RedirectResponse(
        f"/laboratorio/{imagen_id}?msg=Guardado como {guardado['reporte_id']}, en estado "
        "transcrito. Sigue normalizar.", 303)


@app.post("/laboratorio/{imagen_id}/normalizar")
async def lab_normalizar(imagen_id: int, request: Request,
                         u=Depends(requiere("sistema.laboratorio"))):
    import normalizador
    img = uno("SELECT * FROM alze.imagen WHERE imagen_id=%s", (imagen_id,))
    if not img or not img["reporte_id"]:
        return RedirectResponse(f"/laboratorio/{imagen_id}?msg="
                                "Esa imagen todavía no produjo ningún reporte.", 303)
    inicio = _t.time()
    try:
        res = normalizador.normalizar([img["reporte_id"]])[0]
        resumen = (f"producción {res.get('produccion')}, existencia {res.get('existencia')}, "
                   f"{res.get('piezas_total', 0):,} piezas")
    except Exception as exc:
        res, resumen = {"error": str(exc)[:400]}, f"Falló: {str(exc)[:200]}"
    _anotar(imagen_id, "normalizar", u["usuario"], res, en_seco=False,
            segundos=round(_t.time() - inicio, 2), resumen=resumen)
    return RedirectResponse(f"/laboratorio/{imagen_id}?msg=Normalizado: {resumen}", 303)


@app.post("/laboratorio/{imagen_id}/deshacer")
async def lab_deshacer(imagen_id: int, request: Request,
                       u=Depends(requiere("sistema.laboratorio"))):
    """
    Borra lo que el ensayo escribió y deja la foto lista para repetir. Un
    reporte ya firmado NO se toca: probar no puede deshacer una firma.
    """
    img = uno("SELECT * FROM alze.imagen WHERE imagen_id=%s", (imagen_id,))
    if not img:
        raise HTTPException(404, detail="Esa imagen no existe.")
    rid = img["reporte_id"]
    if not rid:
        return RedirectResponse(f"/laboratorio/{imagen_id}?msg="
                                "Esa imagen no tiene ningún reporte que deshacer.", 303)
    rep = uno("SELECT * FROM alze.reporte WHERE reporte_id=%s", (rid,))
    if rep and rep["estado"] == "validado":
        return RedirectResponse(
            f"/laboratorio/{imagen_id}?msg=El reporte {rid} ya está firmado. "
            "Probar no puede deshacer una firma.", 303)
    for t in ("fact_produccion", "fact_existencia", "fact_alimento_caseta",
              "fact_alimento_silo", "fact_envases", "raw_produccion", "raw_existencia",
              "raw_alimento", "raw_envases", "validacion", "interpretacion"):
        ejecutar(f"DELETE FROM alze.{t} WHERE reporte_id=%s", (rid,))
    ejecutar("""UPDATE alze.imagen SET estado='recibida', reporte_id=NULL, unidad_id=NULL,
                fecha_detectada=NULL, confianza=NULL WHERE imagen_id=%s""", (imagen_id,))
    ejecutar("DELETE FROM alze.validacion_control WHERE reporte_id=%s", (rid,))
    ejecutar("DELETE FROM alze.reporte WHERE reporte_id=%s", (rid,))
    _anotar(imagen_id, "deshacer", u["usuario"], {"reporte_id": rid}, en_seco=False,
            resumen=f"Se borró {rid} y la foto volvió a 'recibida'")
    auditar(u, "laboratorio_deshacer", "reporte", rid, ip=ip_de(request))
    return RedirectResponse(f"/laboratorio/{imagen_id}?msg="
                            f"Se deshizo {rid}. La foto quedó lista para repetir.", 303)


# ===================================================================== F3
# BITACORA DE LA APLICACION
#
# Un error que solo existe en el journal del servidor, en la practica no
# existe: nadie va a entrar por SSH a buscarlo. Aqui se guarda lo que
# fallo, con su ruta y su usuario, para poder verlo desde la pantalla.
# =====================================================================
def anotar_bitacora(nivel, origen, mensaje, ruta=None, usuario=None, ip=None, detalle=None):
    """Nunca debe tumbar la petición que la llamó: si falla, se calla."""
    try:
        ejecutar("""INSERT INTO app.bitacora
                    (nivel,origen,mensaje,ruta,usuario_txt,ip,detalle)
                    VALUES (%s,%s,%s,%s,%s,%s,%s)""",
                 (nivel, origen[:80], str(mensaje)[:500], (ruta or "")[:200] or None,
                  usuario, ip, (detalle or "")[:4000] or None))
    except Exception:
        pass


@app.exception_handler(Exception)
async def registrar_error(request: Request, exc: Exception):
    """
    Cualquier error no previsto queda anotado antes de responder. La persona
    ve un mensaje claro; el detalle técnico se guarda para quien lo tenga que
    arreglar.
    """
    import traceback
    u = None
    try:
        u = usuario_de_sesion(request)
    except Exception:
        pass
    anotar_bitacora("error", type(exc).__name__, str(exc),
                    ruta=str(request.url.path),
                    usuario=(u or {}).get("usuario"), ip=ip_de(request),
                    detalle=traceback.format_exc()[-4000:])
    return plantillas.TemplateResponse(request, "error.html", {
        "request": request, "u": u, "menu": menu_de(u) if u else [],
        "ruta": request.url.path, "empresa": config("empresa.nombre", "ALZE"),
        "titulo": "Algo se rompió",
        "mensaje": ("No se pudo completar la operación. El detalle quedó anotado en la "
                    "bitácora del sistema para poder revisarlo."),
    }, status_code=500)


@app.get("/bitacora", response_class=HTMLResponse)
def ver_bitacora(request: Request, nivel: str = "", u=Depends(requiere("sistema.bitacora"))):
    nivel = nivel if nivel in ("info", "aviso", "error") else ""
    filas = todos("""SELECT * FROM app.bitacora
                     WHERE (%s = '' OR nivel = %s)
                     ORDER BY momento DESC LIMIT 200""", (nivel, nivel))
    resumen = uno("""SELECT
        count(*) FILTER (WHERE nivel='error' AND momento > now() - interval '24 hours') errores_hoy,
        count(*) FILTER (WHERE nivel='aviso' AND momento > now() - interval '24 hours') avisos_hoy,
        count(*) total,
        max(momento) ultimo FROM app.bitacora""")
    servicios = []
    for nombre in ("avicola", "avicola-tareas", "odoo19"):
        servicios.append({"nombre": nombre, "estado": _estado_servicio(nombre)})
    return plantillas.TemplateResponse(request, "bitacora.html", ctx(
        request, u, filas=filas, resumen=resumen, nivel=nivel, servicios=servicios,
        dias=config_int("bitacora.dias", 60),
        puede_limpiar="config.editar_root" in u["permisos"]))


def _estado_servicio(nombre):
    """Sin sudo: solo se pregunta si está activo, que es lo que importa."""
    import subprocess
    try:
        r = subprocess.run(["systemctl", "is-active", nombre],
                           capture_output=True, text=True, timeout=5)
        return (r.stdout or r.stderr).strip() or "desconocido"
    except Exception:
        return "no se pudo consultar"


@app.post("/bitacora/limpiar")
async def limpiar_bitacora(request: Request, u=Depends(requiere("config.editar_root"))):
    dias = config_int("bitacora.dias", 60)
    borradas = uno("""WITH x AS (
                        DELETE FROM app.bitacora
                        WHERE momento < now() - make_interval(days => %s) RETURNING 1)
                      SELECT count(*) n FROM x""", (dias,))["n"]
    auditar(u, "bitacora_limpiar", "sistema", None, despues={"borradas": borradas},
            ip=ip_de(request))
    return RedirectResponse(
        f"/bitacora?msg=Se borraron {borradas} entrada(s) de más de {dias} días.", 303)


@app.post("/bitacora/prueba")
async def probar_bitacora(request: Request, u=Depends(requiere("config.editar_root"))):
    """Escribe una entrada para comprobar que la bitácora funciona de verdad."""
    anotar_bitacora("info", "prueba", "Entrada de prueba escrita a mano",
                    ruta="/bitacora/prueba", usuario=u["usuario"], ip=ip_de(request))
    return RedirectResponse("/bitacora?msg=Entrada de prueba escrita.", 303)


# ===================================================================== C3
# ALERTAS
#
# Salen por la instancia de Evolution que ya esta pagada: no cuestan.
# Nacen apagadas y en modo simulacion, porque encender una alerta es
# decidir a quien se le va a interrumpir el dia.
# =====================================================================
def _permite(u, fila):
    """Una alerta o una tarea puede pedir un permiso además del de su pantalla (su columna `permiso`; vacía = basta el
    de la pantalla). Lo que vigila al cotejo —los patrones, la bitácora— no lo lee ni lo maneja quien coteja: verlo le
    enseña el umbral. Hallazgo de la prueba como usuario del 21-dic-2026: Consulta y Operador leían el resumen de
    Dirección escribiendo la dirección a mano, y Operador corría la medición de patrones desde Tareas."""
    p = (fila or {}).get("permiso")
    return not p or p in u["permisos"]


_SOLO_DIRECCION = ("Esto lleva los patrones a revisar o vigila el cotejo: lo lee y lo maneja sólo quien puede "
                   "ver y configurar los patrones.")


@app.get("/alertas", response_class=HTMLResponse)
def ver_alertas(request: Request, vista: str = None, fecha: str = None,
                u=Depends(requiere("alertas.ver"))):
    import alertas as _al
    with cx() as c:
        silencio = _al.en_silencio(c)
        solo_simular = _al.simulando(c)
    # «Redactar ahora»: lo que mandaría una alerta para ese día, sin guardar ni mandar nada, y si saldría y a quién,
    # con la misma decisión que el envío. Es la forma de ver una alerta antes de encenderla.
    if vista and not _permite(u, uno("SELECT * FROM app.alerta WHERE alerta_id=%s", (vista,))):
        raise HTTPException(403, detail=_SOLO_DIRECCION)
    previa = _al.vista_previa(vista, _fecha_o_none(fecha)) if vista else None
    alertas_ = todos("SELECT * FROM app.alerta ORDER BY orden")
    for a in alertas_:
        a["permitida"] = _permite(u, a)
    enviadas = todos("""SELECT e.*, a.nombre, to_jsonb(a)->>'permiso' AS permiso FROM app.alerta_enviada e
                        JOIN app.alerta a ON a.alerta_id = e.alerta_id
                        ORDER BY e.momento DESC LIMIT 60""")
    for e in enviadas:          # el texto no se manda al navegador de quien no lo puede leer: esconderlo no basta
        if not _permite(u, e):
            e["mensaje"], e["respuesta"] = "Resumen para Dirección: " + _SOLO_DIRECCION[0].lower() + _SOLO_DIRECCION[1:], None
    return plantillas.TemplateResponse(request, "alertas.html", ctx(
        request, u, previa=previa, ayer=_hoy_local() - _td(days=1), letras=list(_al.LETRAS_DIA),
        nombres_dia={"L": "lun", "M": "mar", "X": "mié", "J": "jue", "V": "vie", "S": "sáb", "D": "dom"},
        pie=config("alertas.pie", ""), marcadores=_al.MARCADORES,
        alertas=alertas_, enviadas=enviadas,
        destino=config("alertas.destino"),
        solo_simular=solo_simular,
        silencio=silencio,
        desde=config("alertas.silencio_desde", "21:00"),
        hasta=config("alertas.silencio_hasta", "06:00"),
        tarea=uno("SELECT * FROM app.tarea WHERE tarea_id='revisar_alertas'"),
        resumen=uno("""SELECT count(*) total,
                         count(*) FILTER (WHERE NOT simulada AND entregada) entregadas,
                         count(*) FILTER (WHERE simulada) simuladas,
                         count(*) FILTER (WHERE NOT simulada AND NOT entregada) fallidas
                       FROM app.alerta_enviada WHERE momento > now() - interval '30 days'"""),
        puede_editar="alertas.editar" in u["permisos"]))


# Va ANTES de /alertas/{alerta_id}: declarada después, «revisar» se tomaba por el nombre de una alerta y el botón
# «Evaluar las alertas encendidas ahora» contestaba «Esa alerta no existe» (visto el 22-dic-2026, fase 5).
@app.post("/alertas/revisar")
async def revisar_alertas(request: Request, u=Depends(requiere("alertas.editar"))):
    """
    Evalúa ahora. Respeta el modo simulación: si está encendido, redacta pero
    no manda. Es la forma de ver qué saldría sin molestar a nadie.
    """
    import alertas as _al
    r = _al.revisar()
    auditar(u, "alertas_revisar", "alerta", None, despues=r, ip=ip_de(request))
    partes = [f"{r['evaluadas']} evaluadas", f"{r['disparadas']} disparadas"]
    if r["enviadas"]:
        partes.append(f"{r['enviadas']} enviadas")
    if r["fallidas"]:
        partes.append(f"{r['fallidas']} no se pudieron entregar")
    if r["simuladas"]:
        partes.append(f"{r['simuladas']} simuladas (no se mandaron)")
    if r["en_silencio"]:
        partes.append(f"{r['en_silencio']} esperan a que termine el horario de silencio")
    if r["repetidas"]:
        partes.append(f"{r['repetidas']} ya avisadas antes")
    return RedirectResponse(f"/alertas?msg={' · '.join(partes)}.", 303)


@app.post("/alertas/{alerta_id}")
async def guardar_alerta(alerta_id: str, request: Request,
                         u=Depends(requiere("alertas.editar"))):
    d = await request.form()
    a = uno("SELECT * FROM app.alerta WHERE alerta_id=%s", (alerta_id,))
    if not a:
        raise HTTPException(404, detail="Esa alerta no existe.")
    if not _permite(u, a):
        raise HTTPException(403, detail=_SOLO_DIRECCION)
    activa = d.get("activa") == "true"
    umbral = (d.get("umbral") or "").strip() or None
    destino = (d.get("destinos") or d.get("destino") or "").strip() or None
    hora = (d.get("hora") or "").strip() or None
    if hora:
        try:
            h, m = (int(x) for x in hora.split(":")[:2])
            if not (0 <= h < 24 and 0 <= m < 60):
                raise ValueError(hora)
            hora = f"{h:02d}:{m:02d}"
        except ValueError:
            return RedirectResponse(f"/alertas?msg=La hora «{hora}» no es válida: usa HH:MM.", 303)
    import alertas as _al
    # A quién se le escribe se revisa al guardar con la misma regla que al mandar: un número mal escrito o el grupo de
    # las granjas no se guardan (y si llegaran a estar, al mandar se saltan igual).
    with cx() as c:
        malos = _al.destinos_rechazados(c, destino)
    if malos:
        d0, motivo = malos[0]
        return RedirectResponse(f"/alertas?msg=No se guardó «{a['nombre']}»: «{d0}» {motivo}.", 303)
    dias = [x for x in d.getlist("dias") if x in _al.LETRAS_DIA]
    dias_txt = ",".join(x for x in _al.LETRAS_DIA if x in dias) if dias else "L,M,X,J,V,S,D"
    plantilla = (d.get("plantilla") or "").strip() or None
    ejecutar("""UPDATE app.alerta SET activa=%s, umbral=%s, destino=%s, destinos=%s, hora=%s,
                dias=%s, plantilla=%s WHERE alerta_id=%s""",
             (activa, umbral, destino, destino, hora, dias_txt, plantilla, alerta_id))
    auditar(u, "alerta_editar", "alerta", alerta_id,
            antes={"activa": a["activa"], "umbral": a["umbral"], "hora": a.get("hora"),
                   "dias": a.get("dias"), "destinos": a.get("destinos")},
            despues={"activa": activa, "umbral": umbral, "hora": hora, "dias": dias_txt,
                     "destinos": destino, "plantilla": bool(plantilla)}, ip=ip_de(request))
    msg = f"«{a['nombre']}» {'encendida' if activa else 'apagada'}."
    tarea = uno("SELECT activa FROM app.tarea WHERE tarea_id='revisar_alertas'")
    if activa and not (tarea and tarea["activa"]):
        msg += " Ojo: la tarea «Revisar alertas» está apagada; mientras no se encienda en Tareas, no sale sola."
    return RedirectResponse(f"/alertas?msg={msg}", 303)


@app.post("/alertas/{alerta_id}/redactar")
async def redactar_alerta(alerta_id: str, request: Request, u=Depends(requiere("alertas.editar"))):
    """Vista previa: redacta lo que mandaría la alerta para un día, sin guardar ni mandar."""
    d = await request.form()
    a = uno("SELECT * FROM app.alerta WHERE alerta_id=%s", (alerta_id,))
    if not a:
        raise HTTPException(404, detail="Esa alerta no existe.")
    if not _permite(u, a):
        raise HTTPException(403, detail=_SOLO_DIRECCION)
    fecha = _fecha_o_none((d.get("fecha") or "").strip())
    return RedirectResponse(f"/alertas?vista={alerta_id}&fecha={fecha or ''}#previa", 303)


# ===================================================================== D2
# GUIA CON CAPTURAS REALES
#
# Las capturas se toman contra el sitio corriendo y se pueden regenerar con
# un boton. Si no se pudieran regenerar, envejecerian y el manual empezaria
# a mentir sobre lo que la persona tiene enfrente.
# =====================================================================
import glob as _glob

PANTALLAS_GUIA = None


def _pantallas_guia():
    global PANTALLAS_GUIA
    if PANTALLAS_GUIA is None:
        import capturas
        PANTALLAS_GUIA = capturas.PANTALLAS
    return PANTALLAS_GUIA


@app.get("/guia", response_class=HTMLResponse)
def ver_guia(request: Request, u=Depends(requiere("reportes.ver"))):
    carpeta = "/opt/avicola/app/estaticos/capturas"
    secciones = []
    for archivo, ruta, titulo, explica in _pantallas_guia():
        png = os.path.join(carpeta, f"{archivo}.png")
        secciones.append({
            "archivo": archivo, "ruta": ruta, "titulo": titulo, "explica": explica,
            "hay": os.path.isfile(png),
            "cuando": (_dt.fromtimestamp(os.path.getmtime(png), timezone.utc)
                       if os.path.isfile(png) else None)})
    reglas = todos("""SELECT codigo, nombre, descripcion, nivel, activa, bloque, origen
                      FROM app.regla_validacion ORDER BY bloque, codigo""")
    return plantillas.TemplateResponse(request, "guia.html", ctx(
        request, u, secciones=secciones, reglas=reglas,
        con_captura=sum(1 for s in secciones if s["hay"]),
        puede_regenerar="sistema.ejecutar" in u["permisos"]))


@app.post("/guia/regenerar")
async def regenerar_capturas(request: Request, u=Depends(requiere("sistema.ejecutar"))):
    """
    Vuelve a tomar todas las capturas contra el sitio de ahora.

    Usa un usuario temporal de solo lectura que se borra al terminar: ninguna
    captura lleva el nombre de una persona real.
    """
    import capturas
    try:
        hechas, fallidas = capturas.tomar()
    except Exception as exc:
        anotar_bitacora("error", "capturas", str(exc), ruta="/guia/regenerar",
                        usuario=u["usuario"])
        return RedirectResponse(f"/guia?msg=No se pudieron tomar: {str(exc)[:160]}", 303)
    auditar(u, "capturas_regenerar", "guia", None,
            despues={"hechas": len(hechas), "fallidas": len(fallidas)}, ip=ip_de(request))
    return RedirectResponse(
        f"/guia?msg={len(hechas)} captura(s) nuevas, {len(fallidas)} fallidas.", 303)


# ===================================================================== D8
# WIKI
#
# Junta el manual, la guia con capturas, la documentacion tecnica y las
# decisiones, servidos desde el propio sitio. Documentacion que vive en la
# maquina de alguien no la lee nadie.
#
# El renderizador de markdown es propio y minimo: cubre lo que usan estos
# documentos y no agrega una dependencia mas al proyecto.
# =====================================================================
CARPETA_DOCS = "/opt/avicola/docs"

DOCUMENTOS = [
    ("OPERACION-DIARIA", "Operación diaria",
     "Una hoja: qué hacer cada mañana, en orden, y qué hacer si algo no está."),
    ("ARQUITECTURA", "Arquitectura y decisiones",
     "El mapa del sistema y el porqué de cada decisión, incluido lo que se descartó."),
    ("MODELO-DATOS", "Modelo de datos",
     "Cada tabla y cada columna, con su comentario. Generado desde la base."),
    ("ENDPOINTS", "Rutas y permisos",
     "Todas las rutas con el permiso que exigen. Generado leyendo la aplicación."),
    ("REGLAS", "Reglas de validación",
     "Las revisiones que corren sobre cada reporte. Generado desde la base."),
    ("CONFIGURACION", "Parámetros",
     "Todo lo que se puede cambiar sin tocar código."),
    ("PERMISOS", "Permisos por rol",
     "Qué puede hacer cada perfil."),
    ("DESPLIEGUE", "Despliegue y respaldo",
     "Levantarlo desde cero, restaurar, y qué hacer si no arranca."),
]


def _md(texto):
    """
    Markdown a HTML, solo lo que usan estos documentos: títulos, tablas,
    listas, citas, código y negritas. Sin dependencias nuevas.
    """
    import html as _html
    import re as _re

    def enlinea(t):
        t = _html.escape(t)
        t = _re.sub(r"`([^`]+)`", r"<code>\1</code>", t)
        t = _re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", t)
        t = _re.sub(r"(?<!\w)\*([^*]+)\*(?!\w)", r"<i>\1</i>", t)
        return t

    salida, en_tabla, en_lista, en_codigo = [], False, False, False
    for linea in texto.split("\n"):
        if linea.startswith("```"):
            salida.append("</pre>" if en_codigo else '<pre class="bloque">')
            en_codigo = not en_codigo
            continue
        if en_codigo:
            salida.append(_html.escape(linea))
            continue
        if en_tabla and not linea.startswith("|"):
            salida.append("</tbody></table></div>")
            en_tabla = False
        if en_lista and not linea.startswith(("- ", "* ")):
            salida.append("</ul>")
            en_lista = False

        if linea.startswith("|"):
            celdas = [c.strip() for c in linea.strip("|").split("|")]
            if all(_re.fullmatch(r":?-{2,}:?", c or "-") for c in celdas):
                continue
            if not en_tabla:
                salida.append('<div class="tabla"><table><thead><tr>'
                              + "".join(f"<th>{enlinea(c)}</th>" for c in celdas)
                              + "</tr></thead><tbody>")
                en_tabla = True
            else:
                salida.append("<tr>" + "".join(f"<td>{enlinea(c)}</td>" for c in celdas)
                              + "</tr>")
        elif linea.startswith("#"):
            n = len(linea) - len(linea.lstrip("#"))
            texto_t = linea[n:].strip()
            ancla = _re.sub(r"[^a-z0-9]+", "-", texto_t.lower()).strip("-")
            salida.append(f'<h{min(n + 1, 4)} id="{ancla}">{enlinea(texto_t)}</h{min(n + 1, 4)}>')
        elif linea.startswith("> "):
            salida.append(f'<div class="aviso b">{enlinea(linea[2:])}</div>')
        elif linea.startswith(("- ", "* ")):
            if not en_lista:
                salida.append("<ul>")
                en_lista = True
            salida.append(f"<li>{enlinea(linea[2:])}</li>")
        elif linea.strip() == "":
            salida.append("")
        else:
            salida.append(f"<p>{enlinea(linea)}</p>")
    if en_tabla:
        salida.append("</tbody></table></div>")
    if en_lista:
        salida.append("</ul>")
    if en_codigo:
        salida.append("</pre>")
    return "\n".join(salida)


@app.get("/wiki", response_class=HTMLResponse)
def ver_wiki(request: Request, u=Depends(requiere("reportes.ver"))):
    docs = []
    for clave, titulo, resumen in DOCUMENTOS:
        ruta = os.path.join(CARPETA_DOCS, f"{clave}.md")
        docs.append({"clave": clave, "titulo": titulo, "resumen": resumen,
                     "hay": os.path.isfile(ruta),
                     "bytes": os.path.getsize(ruta) if os.path.isfile(ruta) else 0,
                     "cuando": (_dt.fromtimestamp(os.path.getmtime(ruta), timezone.utc)
                                if os.path.isfile(ruta) else None)})
    return plantillas.TemplateResponse(request, "wiki.html", ctx(
        request, u, docs=docs,
        puede_regenerar="sistema.ejecutar" in u["permisos"]))


@app.get("/wiki/{clave}", response_class=HTMLResponse)
def ver_documento(clave: str, request: Request, u=Depends(requiere("reportes.ver"))):
    titulos = {c: t for c, t, _ in DOCUMENTOS}
    if clave not in titulos:
        raise HTTPException(404, detail="Ese documento no existe.")
    ruta = os.path.join(CARPETA_DOCS, f"{clave}.md")
    if not os.path.isfile(ruta):
        raise HTTPException(404, detail="Ese documento todavía no se ha generado.")
    with open(ruta, encoding="utf-8") as fh:
        cuerpo = _md(fh.read())
    return plantillas.TemplateResponse(request, "documento.html", ctx(
        request, u, titulo=titulos[clave], clave=clave, cuerpo=cuerpo,
        cuando=_dt.fromtimestamp(os.path.getmtime(ruta), timezone.utc)))


@app.post("/wiki/regenerar")
async def regenerar_docs(request: Request, u=Depends(requiere("sistema.ejecutar"))):
    """Vuelve a leer el sistema y reescribe la documentación generada."""
    import generar_docs
    try:
        hechos = generar_docs.escribir()
    except Exception as exc:
        anotar_bitacora("error", "docs", str(exc), ruta="/wiki/regenerar",
                        usuario=u["usuario"])
        return RedirectResponse(f"/wiki?msg=No se pudo: {str(exc)[:160]}", 303)
    auditar(u, "docs_regenerar", "wiki", None, despues={"archivos": hechos},
            ip=ip_de(request))
    return RedirectResponse(f"/wiki?msg={len(hechos)} documento(s) regenerados "
                            "desde el sistema.", 303)


# ===================================================================== F8
# REPORTES PUBLICADOS
#
# La plataforma arma sus tablas al vuelo, pero no tenía dónde guardar un
# archivo terminado: el reporte por semana de octubre, con su cobertura y sus
# notas, vivía en una carpeta de la máquina de Sistemas. Aquí se publica y se
# descarga con sesión; nunca por /estaticos, que no pide usuario.
# =====================================================================
CARPETA_REPORTES = "/opt/avicola/datos/reportes"


def _extensiones_permitidas():
    return {e.strip().lower().lstrip(".")
            for e in (config("reportes.extensiones", "xlsx,pdf,csv") or "").split(",") if e.strip()}


@app.get("/reportes/publicados", response_class=HTMLResponse)
def ver_reportes_publicados(request: Request, u=Depends(requiere("reportes.ver"))):
    archivos = todos("""SELECT archivo_id, titulo, descripcion, nombre, bytes, subido_por, subido_en
                        FROM app.reporte_publicado WHERE activo
                        ORDER BY subido_en DESC, archivo_id DESC""")
    return plantillas.TemplateResponse(request, "reportes_publicados.html", ctx(
        request, u, archivos=archivos,
        puede_publicar="reportes.publicar" in u["permisos"],
        extensiones=", ".join(sorted(_extensiones_permitidas())),
        tamano_max=config_int("reportes.tamano_max_mb", 25)))


def _guardar_publicado(nombre, datos, titulo, descripcion, usuario):
    """
    Deja el archivo en disco y lo registra. Lo usan la carga a mano y el botón
    «Publicar» del reporte del rango. En disco va por su huella: el nombre que
    alguien escribió nunca llega al sistema de archivos.
    """
    ext = os.path.splitext(nombre)[1].lower().lstrip(".")
    huella = hashlib.sha256(datos).hexdigest()
    os.makedirs(CARPETA_REPORTES, exist_ok=True)
    ruta = os.path.join(CARPETA_REPORTES, f"{huella}.{ext}")
    if not os.path.isfile(ruta):
        with open(ruta, "wb") as fh:
            fh.write(datos)
        os.chmod(ruta, 0o440)
    fila = uno("""INSERT INTO app.reporte_publicado
                    (titulo,descripcion,nombre,ruta,bytes,huella,subido_por)
                  VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING archivo_id""",
               (titulo, descripcion, nombre, ruta, len(datos), huella, usuario))
    return fila["archivo_id"]


@app.post("/reportes/publicados")
async def publicar_reportes(request: Request, u=Depends(requiere("reportes.publicar"))):
    formulario = await request.form()
    titulo = (formulario.get("titulo") or "").strip()
    descripcion = (formulario.get("descripcion") or "").strip() or None
    permitidas = _extensiones_permitidas()
    maximo = config_int("reportes.tamano_max_mb", 25) * 1024 * 1024
    os.makedirs(CARPETA_REPORTES, exist_ok=True)
    publicados, rechazos = [], []
    for archivo in formulario.getlist("archivos"):
        nombre = os.path.basename(getattr(archivo, "filename", "") or "").strip()
        if not nombre:
            continue
        ext = os.path.splitext(nombre)[1].lower().lstrip(".")
        if ext not in permitidas:
            rechazos.append(f"{nombre}: sólo se publican {', '.join(sorted(permitidas))}")
            continue
        datos = await archivo.read()
        if not datos:
            rechazos.append(f"{nombre}: está vacío")
            continue
        if len(datos) > maximo:
            rechazos.append(f"{nombre}: pesa más de {maximo // 1024 // 1024} MB")
            continue
        publicados.append(_guardar_publicado(nombre, datos, titulo or os.path.splitext(nombre)[0],
                                             descripcion, u["usuario"]))
    auditar(u, "reportes_publicar", "reporte_publicado", None,
            despues={"publicados": publicados, "rechazados": rechazos}, ip=ip_de(request))
    msg = f"{len(publicados)} archivo(s) publicados."
    if rechazos:
        msg += " Rechazados: " + "; ".join(rechazos[:3])
    return RedirectResponse(f"/reportes/publicados?msg={msg}", 303)


@app.get("/reportes/publicados/{archivo_id}")
def descargar_reporte_publicado(archivo_id: int, request: Request,
                                u=Depends(requiere("reportes.ver"))):
    from fastapi.responses import FileResponse
    f = uno("SELECT * FROM app.reporte_publicado WHERE archivo_id=%s AND activo", (archivo_id,))
    if not f or not os.path.isfile(f["ruta"]):
        raise HTTPException(404, detail="Ese archivo no existe o ya se retiró.")
    auditar(u, "reportes_descargar", "reporte_publicado", str(archivo_id), ip=ip_de(request))
    return FileResponse(f["ruta"], filename=f["nombre"])


@app.post("/reportes/publicados/{archivo_id}/retirar")
async def retirar_reporte_publicado(archivo_id: int, request: Request,
                                    u=Depends(requiere("reportes.publicar"))):
    f = uno("""UPDATE app.reporte_publicado SET activo=FALSE, retirado_por=%s, retirado_en=now()
               WHERE archivo_id=%s AND activo RETURNING titulo""", (u["usuario"], archivo_id))
    if not f:
        return RedirectResponse("/reportes/publicados?msg=Ese archivo ya no estaba publicado.", 303)
    auditar(u, "reportes_retirar", "reporte_publicado", str(archivo_id), ip=ip_de(request))
    return RedirectResponse(f"/reportes/publicados?msg=Se retiró «{f['titulo']}». "
                            "El archivo no se borró: queda en el registro.", 303)


# ===================================================================== F9
# LA SEMANA MANDA
#
# Victor, 5-nov-2026: el sistema es un proceso —llega la foto, se lee, se
# resuelven las dudas, sale el reporte— y el reporte «debe ser con un filtro
# de días, por default rango semanal de lunes a domingo». El inicio es la
# semana en curso con los cuatro pasos y un renglón por día; el reporte es
# el mismo rango, con las cifras por sección y por día. Cualquier rango se
# puede pedir con desde/hasta; la semana por omisión empieza el día que diga
# reporte.semana_inicia.
# =====================================================================
DIAS_ES = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]


def _hoy_local():
    """Hoy en la zona de la granja: a las 19:00 de aquí ya es mañana en UTC."""
    from zoneinfo import ZoneInfo
    try:
        return datetime.now(ZoneInfo(config("sistema.zona_horaria", "America/Mexico_City"))).date()
    except Exception:
        return datetime.now(timezone.utc).date()


def _inicio_semana():
    """0 = lunes, 6 = domingo, según reporte.semana_inicia."""
    return 6 if (config("reporte.semana_inicia", "lunes") or "").strip().lower() == "domingo" else 0


def _semana_de(d):
    """(primer día, último día) de la semana que contiene a d."""
    primero = d - _td(days=(d.weekday() - _inicio_semana()) % 7)
    return primero, primero + _td(days=6)


def _fecha_o_none(txt):
    try:
        return _dt.strptime(txt, "%Y-%m-%d").date() if txt else None
    except ValueError:
        return None


def _etiqueta_rango(d1, d2, es_semana):
    if not es_semana:
        return f"Del {fecha_larga(d1)} al {fecha_larga(d2)}"
    if d1.month == d2.month:
        return (f"Semana del {DIAS_ES[d1.weekday()]} {d1.day} al {DIAS_ES[d2.weekday()]} "
                f"{d2.day} de {MESES_ES[d2.month - 1]} de {d2.year}")
    return (f"Semana del {DIAS_ES[d1.weekday()]} {d1.day} de {MESES_ES[d1.month - 1]} al "
            f"{DIAS_ES[d2.weekday()]} {d2.day} de {MESES_ES[d2.month - 1]} de {d2.year}")


def _rango(semana=None, desde=None, hasta=None):
    """
    El rango que pide la pantalla. Por omisión, la semana en curso.
      ?semana=AAAA-MM-DD   → la semana que contiene ese día
      ?desde=…&hasta=…     → cualquier rango (tope: un año)
    """
    d1, d2 = _fecha_o_none(desde), _fecha_o_none(hasta)
    if d1 and d2:
        if d1 > d2:
            d1, d2 = d2, d1
        if (d2 - d1).days > 366:
            d2 = d1 + _td(days=366)
    else:
        d1, d2 = _semana_de(_fecha_o_none(semana) or _hoy_local())
    es_semana = (d1, d2) == _semana_de(d1)
    hoy = _hoy_local()
    return {"desde": d1, "hasta": d2, "dias": (d2 - d1).days + 1, "es_semana": es_semana,
            "anterior": d1 - _td(days=7) if es_semana else None,
            "siguiente": d1 + _td(days=7) if es_semana else None,
            "esta": _semana_de(hoy)[0], "es_la_actual": es_semana and _semana_de(hoy)[0] == d1,
            "hoy": hoy, "etiqueta": _etiqueta_rango(d1, d2, es_semana)}


@app.get("/semana", response_class=HTMLResponse)
def ver_semana(request: Request, semana: str = None, u=Depends(requiere("reportes.ver"))):
    """El inicio: los cuatro pasos del proceso y un renglón por día de la semana."""
    r = _rango(semana)
    por_dia = {x["fecha"]: x for x in todos(
        "SELECT * FROM alze.v_dia WHERE fecha BETWEEN %s AND %s", (r["desde"], r["hasta"]))}
    # v_dia deja fuera las descartadas a propósito (no son hoja); aquí sí se
    # cuentan, porque quien mira la semana quiere saber qué llegó y qué no sirvió
    no_hoja = {x["f"]: x["n"] for x in todos("""
        SELECT COALESCE(fecha_detectada, recibida_en::date) f, count(*) n FROM alze.imagen
        WHERE estado='descartada' AND COALESCE(fecha_detectada, recibida_en::date) BETWEEN %s AND %s
        GROUP BY 1""", (r["desde"], r["hasta"]))}
    dias = []
    for i in range(r["dias"]):
        f = r["desde"] + _td(days=i)
        d = por_dia.get(f) or {}
        dias.append({"fecha": f, "nombre": DIAS_ES[f.weekday()], "futuro": f > r["hoy"],
                     "hoy": f == r["hoy"],
                     "fotos": d.get("fotos", 0) + no_hoja.get(f, 0), "sin_leer": d.get("sin_leer", 0),
                     "ilegibles": d.get("ilegibles", 0), "no_hoja": no_hoja.get(f, 0),
                     "reportes": d.get("reportes", 0), "cotejados": d.get("cotejados", 0),
                     "validados": d.get("validados", 0), "dudas": d.get("celdas_en_duda", 0),
                     "cerrado": bool(d.get("cerrado"))})
    tot = {k: sum(x[k] for x in dias) for k in
           ("fotos", "sin_leer", "ilegibles", "no_hoja", "reportes", "cotejados", "validados", "dudas")}
    tot["cerrados"] = sum(1 for x in dias if x["cerrado"])
    tot["por_cotejar"] = tot["reportes"] - tot["cotejados"]
    tarea = uno("SELECT activa FROM app.tarea WHERE tarea_id='interpretar_imagenes'")
    # Las alertas a la vista, para quien puede verlas: cuántas vigilan y cuántos
    # avisos reales salieron en la semana. Lo demás sigue en Administración.
    alertas = None
    if "alertas.ver" in u["permisos"]:
        alertas = uno("""SELECT (SELECT count(*) FROM app.alerta WHERE activa) encendidas,
                                (SELECT count(*) FROM app.alerta) total,
                                (SELECT count(*) FROM app.alerta_enviada
                                  WHERE NOT simulada AND momento::date BETWEEN %s AND %s) enviadas""",
                      (r["desde"], r["hasta"]))
    # Cobertura: qué sección mandó hoja cada día. Es la causa número uno de
    # diferencia contra el Excel de Control de Producción (26-nov-2026: 115 de
    # 379 sección-días sin hoja) y no se veía en ninguna pantalla.
    secciones = todos("""SELECT unidad_id, nombre FROM alze.dim_unidad
                         WHERE activa AND tipo = 'produccion'
                           AND (%s::text IS NULL OR unidad_id = %s::text)
                         ORDER BY length(unidad_id), unidad_id""", (ambito(u), ambito(u)))
    con_hoja = {(x["unidad_id"], x["fecha"]) for x in todos(
        """SELECT DISTINCT unidad_id, fecha FROM alze.reporte
           WHERE fecha BETWEEN %s AND %s AND estado <> 'rechazado'""", (r["desde"], r["hasta"]))}
    cobertura = []
    for s in secciones:
        marcas = [{"con": (s["unidad_id"], d["fecha"]) in con_hoja, "futuro": d["futuro"]} for d in dias]
        pasados = [m["con"] for m in marcas if not m["futuro"]]
        cobertura.append({"unidad_id": s["unidad_id"], "nombre": s["nombre"], "marcas": marcas,
                          "con": sum(pasados), "sin": len(pasados) - sum(pasados)})
    cob_tot = {"con": sum(c["con"] for c in cobertura),
               "posibles": sum(c["con"] + c["sin"] for c in cobertura)}
    # Gasto de lectura de la semana: la API se factura por hoja. El aviso
    # diario (captura.costo_aviso_usd) marca los días que se pasaron.
    aviso_usd = _num("captura.costo_aviso_usd", "5")
    gasto = todos("""SELECT (corrida_en AT TIME ZONE %s)::date f, sum(costo_usd) usd, count(*) n
                     FROM alze.interpretacion
                     WHERE (corrida_en AT TIME ZONE %s)::date BETWEEN %s AND %s AND costo_usd > 0
                     GROUP BY 1""",
                  (config("sistema.zona_horaria", "America/Mexico_City"),
                   config("sistema.zona_horaria", "America/Mexico_City"), r["desde"], r["hasta"]))
    gasto_sem = {"usd": round(sum(float(g["usd"]) for g in gasto), 2),
                 "hojas": sum(g["n"] for g in gasto),
                 "dias_arriba": sum(1 for g in gasto if float(g["usd"]) > aviso_usd),
                 "aviso": aviso_usd}
    return plantillas.TemplateResponse(request, "semana.html", ctx(
        request, u, rango=r, dias=dias, tot=tot, alertas=alertas,
        cobertura=cobertura, cob_tot=cob_tot, gasto=gasto_sem,
        lectura_activa=bool(tarea and tarea["activa"]),
        puede_leer="sistema.ejecutar" in u["permisos"]))


@app.get("/reporte", response_class=HTMLResponse)
def reporte_del_rango(request: Request, semana: str = None, desde: str = None, hasta: str = None,
                      u=Depends(requiere("reportes.ver"))):
    """
    Producción por sección y por día del rango (por omisión la semana en
    curso). Si el rango pasa de dos semanas, las columnas son semanas. Las
    cifras salen de alze.v_universo, las mismas de la tabla dinámica.
    """
    r = _rango(semana, desde, hasta)
    universo = _universo(r["desde"], r["hasta"], False, ambito(u))
    por_semanas = r["dias"] > 14
    if por_semanas:
        columnas = []
        for i in range(r["dias"]):
            f = r["desde"] + _td(days=i)
            k = f"{f.isocalendar()[0]}-S{f.isocalendar()[1]:02d}"
            if k not in columnas:
                columnas.append(k)
        llave = lambda f: f["semana_iso"]            # noqa: E731
        titulos = [{"clave": c, "texto": c.replace("-S", " · sem. ")} for c in columnas]
    else:
        columnas = [r["desde"] + _td(days=i) for i in range(r["dias"])]
        llave = lambda f: f["fecha"]                 # noqa: E731
        titulos = [{"clave": c, "texto": f"{DIAS_ES[c.weekday()][:3]} {c.day:02d}/{c.month:02d}",
                    "fecha": c} for c in columnas]

    nombres = {x["unidad_id"]: x["nombre"] for x in todos(
        "SELECT unidad_id, nombre FROM alze.dim_unidad")}
    cubo, con_dato = {}, set()
    seccion = {}
    for f in universo:
        uid, k = f["unidad_id"], llave(f)
        if f["piezas_total"] is not None:
            cubo[(uid, k)] = cubo.get((uid, k), 0) + f["piezas_total"]
            con_dato.add((uid, k))
        s = seccion.setdefault(uid, {"piezas": 0, "piezas_pct": 0, "aves_dia": 0, "mort": 0,
                                     "alim": 0, "dias": set(), "n": 0, "firmados": 0,
                                     "ultimo": None, "aves_cierre": 0, "aves_todas": 0})
        s["n"] += 1
        s["aves_todas"] += f["ex_final"] or 0
        s["firmados"] += 1 if f["firmado"] else 0
        s["dias"].add(f["fecha"])
        if f["piezas_total"] is not None:
            s["piezas"] += f["piezas_total"]
            if f["ex_final"]:
                s["piezas_pct"] += f["piezas_total"]
                s["aves_dia"] += f["ex_final"]
        s["mort"] += f["mortalidad"] or 0
        s["alim"] += float(f["alimento_kg"] or 0)
    # aves al cierre: la existencia final del último día con hoja de cada sección
    for f in universo:
        s = seccion[f["unidad_id"]]
        if s["ultimo"] is None or f["fecha"] > s["ultimo"]:
            s["ultimo"], s["aves_cierre"] = f["fecha"], 0
        if f["fecha"] == s["ultimo"]:
            s["aves_cierre"] += f["ex_final"] or 0

    unidades = sorted(seccion, key=lambda x: (len(x), x))
    renglones = []
    for uid in unidades:
        celdas = [cubo.get((uid, c)) if (uid, c) in con_dato else None for c in columnas]
        s = seccion[uid]
        renglones.append({
            "unidad_id": uid, "nombre": nombres.get(uid, uid), "celdas": celdas,
            "total": sum(c for c in celdas if c is not None) if any(c is not None for c in celdas) else None,
            "pct": round(s["piezas_pct"] / s["aves_dia"] * 100, 2) if s["aves_dia"] else None,
            "mortalidad": s["mort"], "alimento": round(s["alim"]), "aves_cierre": s["aves_cierre"],
            "dias_con_hoja": len(s["dias"]), "firmados": s["firmados"], "n": s["n"]})
    totales = []
    for i, c in enumerate(columnas):
        vivos = [x["celdas"][i] for x in renglones if x["celdas"][i] is not None]
        totales.append(sum(vivos) if vivos else None)
    gran = sum(t for t in totales if t is not None) if any(t is not None for t in totales) else None

    # ---- lo que importa de cada sección, con sus umbrales en Configuración ----
    # Postura: contra el estándar si hay uno cargado; si no, contra la propia
    # sección en las N semanas anteriores (inventar un estándar es peor que no
    # tenerlo). Mortalidad: % diario por ave, contra el mismo umbral del día.
    semanas_ref = config_int("tablero.semanas_referencia", 4)
    banda = _num("tablero.banda_amarilla_pct", "5")
    alerta_mor = _num("tablero.alerta_mortalidad_pct", "0.15")
    ref = {}
    if semanas_ref > 0:
        for f in _universo(r["desde"] - _td(days=7 * semanas_ref), r["desde"] - _td(days=1),
                           False, ambito(u)):
            if f["piezas_total"] is not None and f["ex_final"]:
                x = ref.setdefault(f["unidad_id"], [0, 0])
                x[0] += f["piezas_total"]
                x[1] += f["ex_final"]
    estandar = {}
    for f in universo:
        if f["estandar_pct_postura"] is not None and f["ex_final"]:
            x = estandar.setdefault(f["unidad_id"], [0.0, 0])
            x[0] += float(f["estandar_pct_postura"]) * f["ex_final"]
            x[1] += f["ex_final"]
    dias_pasados = max(0, min(r["dias"], (r["hoy"] - r["desde"]).days + 1))
    for x in renglones:
        s = seccion[x["unidad_id"]]
        e, rr = estandar.get(x["unidad_id"]), ref.get(x["unidad_id"])
        if e and e[1]:
            x["referencia"], x["ref_tipo"] = round(e[0] / e[1], 2), "estándar"
        elif rr and rr[1]:
            x["referencia"], x["ref_tipo"] = round(rr[0] / rr[1] * 100, 2), f"{semanas_ref} sem. antes"
        else:
            x["referencia"], x["ref_tipo"] = None, None
        x["semaforo"] = _semaforo(x["pct"], x["referencia"], banda)
        x["pct_mort"] = (round(s["mort"] / s["aves_todas"] * 100, 3) if s["aves_todas"] else None)
        x["mort_alta"] = x["pct_mort"] is not None and x["pct_mort"] > alerta_mor
        x["dias_sin_hoja"] = max(0, dias_pasados - x["dias_con_hoja"])

    # cobertura: cuántos días-sección tienen hoja, contra los que podría haber
    produccion = todos("""SELECT unidad_id FROM alze.dim_unidad WHERE activa AND tipo='produccion'
                          AND (%s::text IS NULL OR unidad_id = %s::text)""", (ambito(u), ambito(u)))
    posibles = len(produccion) * r["dias"]
    con_hoja = len({(f["unidad_id"], f["fecha"]) for f in universo})
    reportes = todos("""
        SELECT r.reporte_id, r.unidad_id, r.fecha, r.estado, (r.cotejado_en IS NOT NULL) cotejado,
               (SELECT count(*) FROM alze.validacion v WHERE v.reporte_id = r.reporte_id
                  AND NOT v.resuelta AND v.nivel IN ('warn','error')) dudas
        FROM alze.reporte r
        WHERE r.fecha BETWEEN %s AND %s AND (%s::text IS NULL OR r.unidad_id = %s::text)
        ORDER BY r.fecha, r.unidad_id""", (r["desde"], r["hasta"], ambito(u), ambito(u)))
    q = f"desde={r['desde']}&hasta={r['hasta']}"
    col = "semana_iso" if por_semanas else "fecha"
    return plantillas.TemplateResponse(request, "reporte_semana.html", ctx(
        request, u, rango=r, titulos=titulos, renglones=renglones, totales=totales, gran=gran,
        por_semanas=por_semanas, reportes=reportes, posibles=posibles, con_hoja=con_hoja,
        banda=banda, alerta_mor=alerta_mor, semanas_ref=semanas_ref, dias_pasados=dias_pasados,
        sin_firmar=sum(1 for f in universo if not f["firmado"]), universo=len(universo),
        excel_url=f"/tablero/pivote.xlsx?fila=unidad_id&columna={col}&medida=piezas_total&{q}",
        dinamica_url=f"/tablero/pivote?fila=unidad_id&columna={col}&medida=piezas_total&{q}",
        exportar_url="/exportar",
        puede_publicar="reportes.publicar" in u["permisos"]))


@app.post("/reporte/publicar")
async def publicar_reporte_del_rango(request: Request, u=Depends(requiere("reportes.publicar"))):
    """
    Publica el reporte del rango sin salir de la pantalla: el mismo Excel de la
    tabla dinámica (piezas por sección y día, más el universo del que salió)
    queda en Reportes publicados con un título que dice de qué semana es.
    """
    import exportador
    d = await request.form()
    r = _rango(d.get("semana"), d.get("desde"), d.get("hasta"))
    universo = _universo(r["desde"], r["hasta"], False, ambito(u))
    if not universo:
        return RedirectResponse(f"/reporte?desde={r['desde']}&hasta={r['hasta']}&msg=No hay ninguna "
                                "hoja leída en este rango: no hay nada que publicar.", 303)
    columna = "semana_iso" if r["dias"] > 14 else "fecha"
    pivote = pivotar(universo, "unidad_id", columna, "piezas_total")
    datos = exportador.libro_pivote(universo, pivote, DIMENSIONES, MEDIDAS, "unidad_id", columna,
                                    "piezas_total", r["desde"], r["hasta"], False)
    etiqueta = r["etiqueta"]
    titulo = "Producción · " + etiqueta[0].lower() + etiqueta[1:]
    sin_firmar = sum(1 for f in universo if not f["firmado"])
    descripcion = (f"Piezas por sección y {'semana' if columna == 'semana_iso' else 'día'}, "
                   f"del {r['desde']} al {r['hasta']}. {len(universo)} renglones (parvada × día)"
                   + (f", {sin_firmar} sin firmar (provisionales)." if sin_firmar else ", todos firmados.")
                   + " Publicado desde el reporte.")
    nombre = f"ALZE-produccion-{r['desde']}-a-{r['hasta']}.xlsx"
    aid = _guardar_publicado(nombre, datos, titulo, descripcion, u["usuario"])
    auditar(u, "reportes_publicar", "reporte_publicado", str(aid),
            despues={"desde": str(r["desde"]), "hasta": str(r["hasta"]), "renglones": len(universo),
                     "sin_firmar": sin_firmar}, ip=ip_de(request))
    return RedirectResponse(f"/reportes/publicados?msg=Publicado «{titulo}». "
                            "Ya lo puede descargar quien tenga acceso.", 303)


# ===================================================================== F17
# CIERRE DE SEMANA CONTRA EL ESTÁNDAR
#
# Victor, 30-nov-2026: «hay un estándar de la raza para validar por sección si
# estamos por encima, en línea con la raza o por debajo de la producción… y
# reportes que hay que hacer para consultar en la aplicación». Lo que Control
# de Producción arma a mano en el Excel del cierre, calculado desde v_universo.
# El cálculo vive en cierre.py (sin base, probado con cifras); aquí sólo se
# leen los renglones y los parámetros y se entregan a la plantilla o al Excel.
# =====================================================================
def _datos_cierre(r, u):
    import cierre
    parametros = {"por_caja": config_int("huevo.piezas_por_caja", 360),
                  "por_extra": config_int("huevo.piezas_por_caja_extra", 240),
                  "banda": _num("tablero.banda_amarilla_pct", 0),
                  "n_semanas": max(1, min(26, config_int("cierre.semanas_historico", 8))),
                  "desglose_minimo": _num("cierre.desglose_minimo_pct", 0),
                  "postura_max": _num("cierre.postura_maxima_pct", 0),
                  "mort_max": _num("cierre.mortalidad_maxima_pct", 0)}
    unidad = ambito(u)
    universo = _universo(r["desde"], r["hasta"], False, unidad)
    historico = _universo(r["desde"] - _td(days=7 * (parametros["n_semanas"] - 1)), r["hasta"],
                          False, unidad)
    nombres = {x["unidad_id"]: x["nombre"] for x in todos("SELECT unidad_id, nombre FROM alze.dim_unidad")}
    produccion = todos("""SELECT unidad_id FROM alze.dim_unidad WHERE activa AND tipo='produccion'
                          AND (%s::text IS NULL OR unidad_id = %s::text)""", (unidad, unidad))
    datos = cierre.armar(universo, historico, r, parametros, nombres, len(produccion),
                         secciones=[x["unidad_id"] for x in produccion])
    # renglones leídos que no entran a ninguna tabla porque su caseta no está en el censo (V12)
    sin_parvada = todos("""
        SELECT rp.unidad_id, v.fila_etiqueta etiqueta, count(*) renglones, count(DISTINCT v.reporte_id) hojas
        FROM alze.validacion v JOIN alze.reporte rp ON rp.reporte_id = v.reporte_id
        WHERE v.regla = 'V12' AND NOT v.resuelta AND rp.fecha BETWEEN %s AND %s
          AND (%s::text IS NULL OR rp.unidad_id = %s::text)
        GROUP BY 1, 2 ORDER BY 1, 2""", (r["desde"], r["hasta"], unidad, unidad))
    # una etiqueta que no es un número de caseta («?», «CASETA») es ilegible: se corrige en Dudas, no se da de alta
    import re as _re
    censo, ilegible = [], {}
    for x in sin_parvada:
        if _re.fullmatch(r"\d+(\.\d+)?", _etiqueta_normal(x["etiqueta"])):
            censo.append(x)
        else:
            y = ilegible.setdefault(x["unidad_id"], {"unidad_id": x["unidad_id"], "renglones": 0, "hojas": set()})
            y["renglones"] += x["renglones"]
            y["hojas"].add(x["etiqueta"])          # se cuenta abajo por reporte, no por etiqueta
    if ilegible:
        por_unidad = todos("""
            SELECT rp.unidad_id, count(DISTINCT v.reporte_id) hojas
            FROM alze.validacion v JOIN alze.reporte rp ON rp.reporte_id = v.reporte_id
            WHERE v.regla = 'V12' AND NOT v.resuelta AND rp.fecha BETWEEN %s AND %s
            GROUP BY 1""", (r["desde"], r["hasta"]))
        hojas = {x["unidad_id"]: x["hojas"] for x in por_unidad}
        for y in ilegible.values():
            y["hojas"] = hojas.get(y["unidad_id"], 0)
    datos["sin_parvada_censo"] = censo
    datos["sin_parvada_ilegible"] = sorted(ilegible.values(), key=lambda y: y["unidad_id"])
    datos["sin_parvada"] = sin_parvada
    datos["hay_estandar"] = uno("SELECT count(*) n FROM alze.estandar")["n"] > 0
    datos["razas"] = {x["raza"]: x["nombre"] for x in todos("SELECT raza, nombre FROM alze.dim_raza")}
    datos["dia_corto"] = {d: DIAS_ES[d.weekday()][:2] for d in datos["dias"]}
    datos["fuentes_estandar"] = [x["fuente"] for x in todos(
        "SELECT DISTINCT fuente FROM alze.estandar WHERE fuente IS NOT NULL ORDER BY 1")]
    return datos


@app.get("/cierre", response_class=HTMLResponse)
def cierre_de_semana(request: Request, semana: str = None, u=Depends(requiere("reportes.ver"))):
    """Siempre una semana completa (lunes a domingo): es lo que Control de Producción cierra."""
    r = _rango(semana)
    datos = _datos_cierre(r, u)
    return plantillas.TemplateResponse(request, "cierre.html", ctx(request, u, rango=r, **datos))


@app.get("/cierre.xlsx")
def cierre_excel(request: Request, semana: str = None, u=Depends(requiere("reportes.ver"))):
    from fastapi.responses import Response
    import exportador
    r = _rango(semana)
    datos = _datos_cierre(r, u)
    libro = exportador.libro_cierre(datos, r)
    auditar(u, "cierre_excel", "cierre", str(r["desde"]), ip=ip_de(request),
            despues={"renglones": datos["renglones"]})
    nombre = f"ALZE-cierre-{r['desde']}-a-{r['hasta']}.xlsx"
    return Response(libro, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{nombre}"'})


# ===================================================================== F16
# VIDEO GUÍA, SIN SESIÓN
#
# Victor, 28-nov-2026: «lo puedes poner en el mismo subdominio en una carpeta,
# para que sea consultado, no es necesario estar logueado». Es material de
# consulta —un reproductor y el mp4—, no datos: por eso es la única ruta
# pública además de /entrar y /salud. La carpeta es parámetro (video.carpeta);
# si no existe, /video/ contesta 404 y la aplicación arranca igual.
# =====================================================================
def _carpeta_video():
    try:
        return config("video.carpeta", "/opt/avicola/publico/video") or "/opt/avicola/publico/video"
    except Exception:
        return "/opt/avicola/publico/video"


if os.path.isdir(_carpeta_video()):
    app.mount("/video", StaticFiles(directory=_carpeta_video(), html=True), name="video")
else:
    # Sin carpeta no hay 500: se dice qué falta. Falla abierto, porque no protege nada.
    @app.get("/video/{resto:path}")
    def video_no_publicado(resto: str = ""):
        raise HTTPException(404, detail="El video guía todavía no está publicado en esta carpeta "
                                        f"({_carpeta_video()}). Sistemas lo copia ahí y reinicia la aplicación.")
