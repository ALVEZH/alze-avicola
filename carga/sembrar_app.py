"""
Siembra la capa de aplicacion: permisos, roles, matriz, configuracion,
reglas de validacion y el usuario root inicial.
Idempotente. Se ejecuta DENTRO de la VM.
"""
import hashlib
import os
import secrets
import psycopg

BASE = "/opt/avicola/carga"
DSN = next(l.split("=", 1)[1].strip() for l in open("/opt/avicola/.env", encoding="utf-8")
           if l.startswith("AVICOLA_DB_DSN="))


def log(m):
    print(m, flush=True)


def hash_clave(clave: str) -> str:
    """scrypt de la biblioteca estandar. Sin dependencias externas."""
    sal = secrets.token_bytes(16)
    n, r, p = 16384, 8, 1
    dk = hashlib.scrypt(clave.encode(), salt=sal, n=n, r=r, p=p, dklen=32)
    return f"scrypt${n}${r}${p}${sal.hex()}${dk.hex()}"


# ===========================================================================
# PERMISOS — modulo, accion, descripcion, sensible
# ===========================================================================
PERMISOS = [
    ("tablero.ver",          "tablero",   "ver",        "Ver el tablero de indicadores", False),
    ("reportes.ver",         "reportes",  "ver",        "Ver reportes y su captura", False),
    ("reportes.cargar",      "reportes",  "cargar",     "Subir fotos de reportes a mano", False),
    ("reportes.transcribir", "reportes",  "transcribir","Ejecutar la transcripcion automatica", False),
    ("reportes.corregir",    "reportes",  "corregir",   "Corregir celdas de una captura", False),
    ("reportes.validar",     "reportes",  "validar",    "FIRMAR la validacion: convierte el dato en real", True),
    ("catalogos.ver",        "catalogos", "ver",        "Ver unidades, casetas, razas, alimentos, envases", False),
    ("catalogos.editar",     "catalogos", "editar",     "Crear y modificar catalogos", False),
    ("catalogos.importar",   "catalogos", "importar",   "Importar catalogos desde archivo", False),
    ("parvadas.ver",         "parvadas",  "ver",        "Ver el censo de parvadas", False),
    ("parvadas.editar",      "parvadas",  "editar",     "Editar el censo de parvadas", False),
    ("estandares.ver",       "estandares","ver",        "Ver las curvas de estandar por genetica", False),
    ("estandares.editar",    "estandares","editar",     "Editar curvas de estandar", False),
    ("estandares.importar",  "estandares","importar",   "Importar curvas desde archivo", False),
    ("config.ver",           "config",    "ver",        "Ver la configuracion del sistema", False),
    ("config.editar",        "config",    "editar",     "Cambiar configuracion de nivel operador", False),
    ("config.editar_root",   "config",    "editar_root","Cambiar llaves de API y parametros criticos", True),
    ("validaciones.ver",     "validaciones","ver",      "Ver las reglas de validacion", False),
    ("validaciones.editar",  "validaciones","editar",   "Activar, desactivar y ajustar reglas", False),
    ("usuarios.ver",         "usuarios",  "ver",        "Ver usuarios", False),
    ("usuarios.administrar", "usuarios",  "administrar","Crear, editar y desactivar usuarios", True),
    ("roles.ver",            "roles",     "ver",        "Ver roles y permisos", False),
    ("roles.administrar",    "roles",     "administrar","Crear roles y cambiar la matriz de permisos", True),
    ("auditoria.ver",        "auditoria", "ver",        "Ver la bitacora de cambios", False),
    ("sistema.ejecutar",     "sistema",   "ejecutar",   "Disparar procesos manualmente y ver el estado", True),
]

ROLES = [
    ("root",     "Root",      "Control total del sistema, incluidas llaves y matriz de permisos", 1),
    ("operador", "Operador",  "Opera el dia a dia: usuarios, catalogos, captura y validacion", 2),
    ("consulta", "Consulta",  "Solo lectura de tablero, reportes y catalogos", 3),
]

# operador: todo menos matriz de permisos y llaves criticas
OPERADOR_NO = {"roles.administrar", "config.editar_root"}

# ===========================================================================
# CONFIGURACION
# ===========================================================================
CONFIG = [
    # clave, grupo, etiqueta, descripcion, default, tipo, nivel, requerido, opciones
    ("evolution.url", "WhatsApp", "URL de Evolution API",
     "Direccion base de la instancia de Evolution", "http://10.0.0.1:3800", "texto", "root", True, None),
    ("evolution.instancia", "WhatsApp", "Nombre de la instancia",
     "Instancia de Evolution vinculada al numero bot", "ALZE BOT", "texto", "root", True, None),
    ("evolution.api_key", "WhatsApp", "Llave de API",
     "Llave global de Evolution. Solo root la puede cambiar", None, "secreto", "root", True, None),
    ("evolution.grupo_nombre", "WhatsApp", "Nombre del grupo",
     "Grupo de WhatsApp del que se toman las fotos de reporte", None, "texto", "operador", True, None),
    ("evolution.grupo_jid", "WhatsApp", "Identificador del grupo",
     "JID del grupo, termina en @g.us. Se puede detectar automaticamente", None, "texto", "operador", False, None),
    ("evolution.solo_grupo", "WhatsApp", "Aceptar solo del grupo",
     "Descartar imagenes que no vengan del grupo configurado", "true", "booleano", "operador", False, None),

    ("captura.hora_proceso", "Captura", "Hora del proceso nocturno",
     "Hora a la que corre la transcripcion automatica", "00:00", "hora", "operador", True, None),
    ("captura.zona_horaria", "Captura", "Zona horaria",
     "Zona horaria de la operacion", "America/Mexico_City", "texto", "operador", True, None),
    ("captura.hora_cierre_dia", "Captura", "Hora de cierre del dia",
     "Hora en que cierra la produccion en campo", "17:00", "hora", "operador", False, None),
    ("captura.doble_lectura", "Captura", "Doble lectura independiente",
     "Interpretar cada foto dos veces y comparar. Mas exacto, cuesta el doble", "true", "booleano", "operador", False, None),
    ("captura.autoaprobar_perfectos", "Captura", "Aprobar solo los que cierran perfecto",
     "Si TODAS las validaciones dan ok, marcar como validado sin intervencion", "false", "booleano", "root", False, None),
    ("captura.dias_retencion_imagen", "Captura", "Dias de retencion de imagenes",
     "0 = conservar siempre", "0", "entero", "operador", False, None),

    ("modelo.nombre", "Interpretacion", "Modelo de vision",
     "Modelo que interpreta las fotos", "claude-opus-5", "opcion", "root", True,
     "claude-opus-5|claude-sonnet-5"),
    ("modelo.api_key", "Interpretacion", "Llave de API del modelo",
     "Llave de Anthropic. Vacia = usar la suscripcion", None, "secreto", "root", False, None),
    ("modelo.esfuerzo", "Interpretacion", "Nivel de esfuerzo",
     "Mas esfuerzo = mas exactitud y mas costo", "high", "opcion", "root", False,
     "low|medium|high|xhigh"),

    ("huevo.piezas_por_caja", "Reglas de negocio", "Piezas por caja",
     "Piezas que contiene una caja normal", "360", "entero", "root", True, None),
    ("huevo.piezas_por_caja_extra", "Reglas de negocio", "Piezas por caja de EXTRA",
     "La caja de huevo extra NO es de 360. Confirmado contra S04 y S11", "240", "entero", "root", True, None),
    ("huevo.cajas_por_cono", "Reglas de negocio", "Cajas que rinde un cono",
     "Para el cuadre de envases", "10", "entero", "operador", False, None),
    ("huevo.cajas_por_cinta", "Reglas de negocio", "Cajas que rinde una cinta",
     "Para el cuadre de envases", "85", "entero", "operador", False, None),

    ("semaforo.margen_amarillo", "Indicadores", "Margen del semaforo amarillo",
     "Puntos por debajo del estandar antes de marcar rojo", "5", "decimal", "operador", False, None),
    ("semaforo.tolerancia_valor_unico", "Indicadores", "Tolerancia para estandar de valor unico",
     "Bovans publica un valor por semana, no un rango. Puntos de tolerancia", "2", "decimal", "operador", False, None),
    ("alerta.mortalidad_diaria_pct", "Indicadores", "Alerta de mortalidad diaria",
     "Porcentaje diario que dispara aviso", "0.15", "decimal", "operador", False, None),
    ("alerta.hora_sin_reporte", "Indicadores", "Hora limite para reportar",
     "Si una unidad no reporto a esta hora, se avisa", "21:30", "hora", "operador", False, None),

    ("empresa.nombre", "General", "Nombre de la empresa",
     None, "Union Agropecuaria ALZE SA de CV", "texto", "operador", False, None),
    ("seguridad.minutos_sesion", "General", "Duracion de la sesion",
     "Minutos de inactividad antes de cerrar sesion", "480", "entero", "root", False, None),
    ("seguridad.intentos_max", "General", "Intentos fallidos antes de bloquear",
     None, "5", "entero", "root", False, None),
]

# ===========================================================================
# REGLAS DE VALIDACION
# ===========================================================================
REGLAS = [
    ("V1", "Balance de aves por caseta", "existencia", "error",
     "ex_inicial + entradas - mortalidad - salidas = ex_final", {}),
    ("V2", "Suma de casetas igual al TOTAL", "general", "error",
     "La suma de las casetas debe reproducir el renglon TOTAL del papel", {}),
    ("V3", "% de postura declarado vs calculado", "produccion", "warn",
     "El % escrito a mano debe reproducir las piezas leidas", {"tolerancia_puntos": 0.02}),
    ("V4", "Balance de cada silo", "alimento", "error",
     "ex_inicial + entrada - consumo = ex_final, por silo", {}),
    ("V5", "Consumo de casetas vs suma de silos", "alimento", "warn",
     "La suma del consumo de casetas iguala la de TODOS los silos", {"tolerancia_kg": 1}),
    ("V6", "Cuadre de envases", "envases", "warn",
     "ex_inicial + recibido - consumo = ex_final", {}),
    ("V7", "Arrastre entre dias", "existencia", "error",
     "La existencia final del dia N es la inicial del dia N+1", {}),
    ("V8", "Avance de la edad", "existencia", "error",
     "La edad avanza exactamente los dias transcurridos. Dia va de 0 a 6", {}),
    ("V8b", "Fecha de nacimiento consistente", "existencia", "warn",
     "La fecha de nacimiento derivada es igual desde cualquier reporte", {}),
    ("V9", "Aves dentro de la capacidad", "existencia", "warn",
     "La suma de parvadas de una caseta no supera su capacidad fisica", {}),
    ("V10", "Mortalidad sin division por cero", "existencia", "error",
     "Si ex_inicial = 0 el % de mortalidad es null, nunca cero", {}),
    ("V11", "Existencia final no negativa", "existencia", "error",
     "ex_final nunca puede ser negativa", {}),
    ("V12", "Parvada resoluble", "general", "error",
     "Cada renglon debe resolver a una parvada del censo; sin ella no hay raza ni estandar", {}),
    ("R4", "Alineacion del bloque derecho", "produccion", "warn",
     "YEMA, B1, EXTRA y TOTAL suelen venir corridos un renglon. Se realinea por aritmetica, nunca por posicion", {}),
]

# ===========================================================================
with psycopg.connect(DSN, autocommit=True) as cx:

    log("1. Esquema de aplicacion")
    cx.execute(open(os.path.join(BASE, "schema_app.sql"), encoding="utf-8").read())
    log("   ok")

    log("\n2. Permisos")
    for i, (p, m, a, d, s) in enumerate(PERMISOS):
        cx.execute("""INSERT INTO app.permiso (permiso,modulo,accion,descripcion,sensible,orden)
                      VALUES (%s,%s,%s,%s,%s,%s)
                      ON CONFLICT (permiso) DO UPDATE
                        SET descripcion=EXCLUDED.descripcion, sensible=EXCLUDED.sensible,
                            orden=EXCLUDED.orden""", (p, m, a, d, s, i))
    log(f"   {len(PERMISOS)} permisos")

    log("\n3. Roles")
    for rid, nom, desc, orden in ROLES:
        cx.execute("""INSERT INTO app.rol (rol_id,nombre,descripcion,es_sistema,orden)
                      VALUES (%s,%s,%s,TRUE,%s)
                      ON CONFLICT (rol_id) DO UPDATE SET descripcion=EXCLUDED.descripcion""",
                   (rid, nom, desc, orden))
    log(f"   {len(ROLES)} roles de sistema")

    log("\n4. Matriz de permisos")
    cx.execute("DELETE FROM app.rol_permiso WHERE rol_id IN ('root','operador','consulta')")
    for p, m, a, d, s in PERMISOS:
        cx.execute("INSERT INTO app.rol_permiso VALUES ('root',%s)", (p,))
        if p not in OPERADOR_NO:
            cx.execute("INSERT INTO app.rol_permiso VALUES ('operador',%s)", (p,))
        if a == "ver":
            cx.execute("INSERT INTO app.rol_permiso VALUES ('consulta',%s)", (p,))
    for rid in ("root", "operador", "consulta"):
        n = cx.execute("SELECT count(*) FROM app.rol_permiso WHERE rol_id=%s", (rid,)).fetchone()[0]
        log(f"   {rid:10s} {n:2d} permisos")

    log("\n5. Configuracion")
    nuevas = 0
    for i, (clave, grupo, etiq, desc, val, tipo, nivel, req, opts) in enumerate(CONFIG):
        r = cx.execute("""INSERT INTO app.configuracion
              (clave,grupo,etiqueta,descripcion,valor,valor_default,tipo,nivel_edicion,requerido,opciones,orden)
              VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
              ON CONFLICT (clave) DO UPDATE
                SET etiqueta=EXCLUDED.etiqueta, descripcion=EXCLUDED.descripcion,
                    tipo=EXCLUDED.tipo, nivel_edicion=EXCLUDED.nivel_edicion,
                    opciones=EXCLUDED.opciones, orden=EXCLUDED.orden
              RETURNING (xmax = 0) AS insertado""",
              (clave, grupo, etiq, desc, val, val, tipo, nivel, req, opts, i)).fetchone()
        nuevas += 1 if r and r[0] else 0
    total_cfg = cx.execute("SELECT count(*) FROM app.configuracion").fetchone()[0]
    log(f"   {total_cfg} parametros ({nuevas} nuevos)")
    for g, n in cx.execute("SELECT grupo, count(*) FROM app.configuracion GROUP BY grupo ORDER BY 1").fetchall():
        log(f"     {g:20s} {n}")

    log("\n6. Reglas de validacion")
    import json
    for i, (cod, nom, bloque, nivel, formula, params) in enumerate(REGLAS):
        cx.execute("""INSERT INTO app.regla_validacion
              (codigo,nombre,descripcion,formula,bloque,nivel,parametros,orden)
              VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
              ON CONFLICT (codigo) DO UPDATE
                SET nombre=EXCLUDED.nombre, descripcion=EXCLUDED.descripcion,
                    formula=EXCLUDED.formula, bloque=EXCLUDED.bloque, orden=EXCLUDED.orden""",
              (cod, nom, formula, formula, bloque, nivel, json.dumps(params), i))
    log(f"   {len(REGLAS)} reglas")

    log("\n7. Usuario root inicial")
    existe = cx.execute("SELECT count(*) FROM app.usuario").fetchone()[0]
    if existe:
        log(f"   ya hay {existe} usuario(s), no se crea ninguno")
        clave_inicial = None
    else:
        clave_inicial = "Alze." + secrets.token_urlsafe(9)
        cx.execute("""INSERT INTO app.usuario
              (usuario,nombre,correo,rol_id,clave_hash,debe_cambiar_clave,activo)
              VALUES ('victor','Victor Matus','encargadoti@uaalze.com','root',%s,TRUE,TRUE)""",
              (hash_clave(clave_inicial),))
        log("   usuario 'victor' creado con rol root")

    log("\n" + "=" * 66)
    log("MATRIZ DE PERMISOS")
    log("=" * 66)
    log(f"  {'PERMISO':24s} {'ROOT':>5s} {'OPER':>5s} {'CONS':>5s}   DESCRIPCION")
    for mod, acc, per, desc, ro, op, co in cx.execute(
            "SELECT * FROM app.v_matriz_permisos").fetchall():
        marca = lambda b: "  X  " if b else "  -  "
        log(f"  {per:24s} {marca(ro)}{marca(op)}{marca(co)}   {desc[:38]}")

    log("\n" + "=" * 66)
    log("TABLAS DEL ESQUEMA app")
    log("=" * 66)
    for t, in cx.execute("SELECT table_name FROM information_schema.tables "
                         "WHERE table_schema='app' AND table_type='BASE TABLE' ORDER BY 1").fetchall():
        n = cx.execute(f"SELECT count(*) FROM app.{t}").fetchone()[0]
        log(f"  {t:22s} {n:5d}")

    if clave_inicial:
        log("\n" + "=" * 66)
        log(f"  USUARIO:    victor")
        log(f"  CONTRASENA: {clave_inicial}")
        log("  (se pide cambiarla en el primer acceso)")
        log("=" * 66)
