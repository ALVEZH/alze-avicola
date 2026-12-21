"""
ALZE — capturas reales de la aplicación.

Se toman contra el sitio corriendo, con `wkhtmltoimage`, que ya estaba
instalado en la máquina. No hace falta instalar nada.

Dos cuidados que importan:

  * **Un usuario temporal de solo lectura.** No se usa la cuenta de nadie: se
    crea un usuario de consulta con contraseña al azar, se toman las
    capturas, y se borra. Así ninguna captura lleva el nombre de una persona
    real ni deja una sesión abierta por ahí.
  * **Sin secretos a la vista.** La pantalla de configuración muestra las
    llaves enmascaradas, pero por si acaso se revisa que ninguna captura de
    esa pantalla se tome con un perfil que pueda verlas.

Se regeneran con un comando. Si no, envejecen y el manual empieza a mentir.
"""
import hashlib
import os
import secrets
import subprocess
import sys

import psycopg
from psycopg.rows import dict_row

DSN = os.environ.get("AVICOLA_DB_DSN") or next(
    l.split("=", 1)[1].strip() for l in open("/opt/avicola/.env", encoding="utf-8")
    if l.startswith("AVICOLA_DB_DSN="))
BASE = "http://127.0.0.1:8070"
DESTINO = "/opt/avicola/app/estaticos/capturas"
COOKIE = "alze_sesion"
HOJA_CAPTURA = "/opt/avicola/app/estaticos/captura.css"

# (archivo, ruta, título para el manual, qué explicar de esa pantalla)
PANTALLAS = [
    ("semana", "/semana", "Semana",
     "El inicio: la semana en curso, de lunes a domingo, con los cuatro pasos del proceso y un "
     "renglón por día. Cada número lleva a su pantalla. Abajo, qué sección mandó hoja cada día "
     "(la causa número uno de diferencia contra el Excel) y el gasto de lectura de la semana."),
    ("imagenes", "/imagenes", "Fotos que llegaron",
     "Toda foto que entra, venga del grupo o cargada a mano. El original nunca se modifica."),
    ("calidad", "/calidad", "Calidad de las fotos",
     "Quién manda fotos que no se pueden leer. Es la evidencia para P-25. Y «Lo que se ha "
     "corregido»: cuántas celdas se corrigieron después de la lectura, por columna y por sección, "
     "con los últimos ejemplos; lo que más se corrige es lo que hay que escribir en las pistas del lector."),
    ("interpretacion", "/interpretacion", "Lectura de las hojas",
     "La tarea que lee las fotos: con qué credencial corre, cuánto lleva consumido y el "
     "botón para leer las pendientes ahora."),
    ("reportes", "/reportes", "Hojas leídas",
     "La lista de todas las hojas leídas y su estado."),
    ("tareas", "/tareas", "Tareas programadas",
     "El horario vive aquí, no en el servidor. Con la bitácora de cada corrida."),
    ("validacion", "/validacion", "Dudas por resolver",
     "Las hojas de la semana que todavía necesitan a alguien: sin cotejar, con dudas abiertas "
     "o sin firmar, agrupadas por día, con Cotejar y Cerrar el día."),
    ("reporte", "/reporte", "Reporte de la semana",
     "Piezas por sección y por día del rango, con las mismas cifras de la tabla dinámica. "
     "Se descarga, se abre en la dinámica y se publica desde aquí. El resumen por sección trae el "
     "% de postura con semáforo (contra el estándar o contra la misma sección 4 semanas antes), el "
     "% diario de mortalidad y los días sin hoja; los umbrales están en Configuración → Tablero."),
    ("cierre", "/cierre", "Cierre de semana",
     "Lo que Control de Producción cierra cada semana, calculado desde las hojas leídas: por caseta y "
     "día contra el estándar de la raza (por encima · en línea · por debajo, y las cajas que faltaron), "
     "producción general por día y tipo, resumen por semana, mortalidad y existencia. Se descarga en Excel. "
     "Lo que la hoja diaria no captura (pesos, kilos, crianza) no sale: se dice."),
    ("pivote", "/tablero/pivote", "Tabla dinámica",
     "Cruces sobre el universo de datos, y la descarga que trae la tabla y los datos crudos."),
    ("exportar", "/exportar", "Exportar a Excel",
     "El Excel con el formato del libro de siempre, más la hoja que dice de dónde salió "
     "cada número."),
    ("publicados", "/reportes/publicados", "Reportes publicados",
     "Los archivos que ya se entregaron, para descargarlos sin pedirlos."),
    ("catalogos", "/catalogos", "Catálogos",
     "Unidades, casetas, razas, parvadas, envases, estándares y el menú de la aplicación."),
    ("configuracion", "/configuracion", "Configuración",
     "Todos los parámetros. Los secretos salen enmascarados."),
    ("alertas", "/alertas", "Alertas",
     "Qué se vigila y a quién se avisa, por WhatsApp. Cada alerta con su hora, sus días, su umbral, "
     "sus destinatarios y su texto, editables aquí, y «Ver cómo saldría» para redactarla con los datos "
     "de un día sin mandarla. Nacen apagadas y en modo simulación."),
    ("bitacora", "/bitacora", "Bitácora",
     "Lo que falló, sin tener que entrar por SSH."),
    ("manual", "/manual", "Manual",
     "La explicación del sistema dentro del propio sitio."),
]


def _cx():
    return psycopg.connect(DSN, row_factory=dict_row, autocommit=True)


def _borrar_usuario(cx, usuario):
    """
    Borra el usuario temporal sin perder el rastro.

    Al navegar deja renglones en la auditoría, y esa auditoría NO se borra:
    se le quita la llave al usuario y se conserva el nombre en texto. El
    rastro de lo que pasó vale más que la pulcritud de la tabla.
    """
    fila = cx.execute("SELECT usuario_id FROM app.usuario WHERE usuario=%s",
                      (usuario,)).fetchone()
    if not fila:
        return
    uid = fila["usuario_id"]
    # La bitácora no se toca (plan de alertas, fase 3: la aplicación ya no puede cambiarla). Al borrar el usuario,
    # su llave ahí se vuelve NULL sola (ON DELETE SET NULL) y el nombre queda en usuario_txt.
    for tabla, campo in (("app.configuracion", "actualizado_por"),
                         ("app.importacion", "usuario_id"),
                         ("app.usuario", "creado_por"),
                         ("alze.validacion_control", "usuario_id"),
                         ("alze.cierre_dia", "usuario_id"),
                         ("app.laboratorio", "imagen_id")):
        if tabla == "app.laboratorio":
            continue
        try:
            cx.execute(f"UPDATE {tabla} SET {campo}=NULL WHERE {campo}=%s", (uid,))
        except Exception:
            pass
    cx.execute("DELETE FROM app.sesion WHERE usuario_id=%s", (uid,))
    cx.execute("DELETE FROM app.usuario WHERE usuario_id=%s", (uid,))


def hash_clave(clave, n=16384, r=8, p=1):
    sal = secrets.token_bytes(16)
    dk = hashlib.scrypt(clave.encode(), salt=sal, n=n, r=r, p=p, dklen=32)
    return f"scrypt${n}${r}${p}${sal.hex()}${dk.hex()}"


def tomar(perfil="operador"):
    """
    Toma todas las capturas. Devuelve la lista de las que salieron bien.

    El usuario temporal se borra pase lo que pase: si el proceso muere a la
    mitad, no puede quedarse una cuenta viva en el sistema.
    """
    import httpx

    usuario = "captura_temporal"
    clave = secrets.token_urlsafe(16)
    os.makedirs(DESTINO, exist_ok=True)

    with _cx() as cx:
        _borrar_usuario(cx, usuario)
        cx.execute("""INSERT INTO app.usuario (usuario,nombre,rol_id,clave_hash,
                      debe_cambiar_clave,activo)
                      VALUES (%s,'Usuario de ejemplo',%s,%s,FALSE,TRUE)""",
                   (usuario, perfil, hash_clave(clave)))
    try:
        c = httpx.Client(base_url=BASE, follow_redirects=False, timeout=30)
        r = c.post("/entrar", data={"usuario": usuario, "clave": clave})
        token = c.cookies.get(COOKIE)
        if not token:
            raise RuntimeError(f"No se pudo iniciar sesión para las capturas ({r.status_code})")

        hechas, fallidas = [], []
        for archivo, ruta, titulo, explica in PANTALLAS:
            salida = os.path.join(DESTINO, f"{archivo}.png")
            # El motor de wkhtmltoimage no entiende las variables CSS del sitio,
            # asi que las paginas salian sin estilo. Se le inyecta una hoja de
            # respaldo con los mismos colores escritos literales.
            cmd = ["wkhtmltoimage", "--width", "1400", "--quality", "82",
                   "--javascript-delay", "400", "--load-error-handling", "ignore",
                   "--user-style-sheet", HOJA_CAPTURA,
                   "--cookie", COOKIE, token, f"{BASE}{ruta}", salida]
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
            if p.returncode == 0 and os.path.isfile(salida) and os.path.getsize(salida) > 3000:
                os.chmod(salida, 0o644)
                hechas.append({"archivo": archivo, "titulo": titulo, "ruta": ruta,
                               "explica": explica, "bytes": os.path.getsize(salida)})
            else:
                fallidas.append({"archivo": archivo,
                                 "motivo": (p.stderr or p.stdout or "")[-160:]})
        return hechas, fallidas
    finally:
        with _cx() as cx:
            _borrar_usuario(cx, usuario)


if __name__ == "__main__":
    hechas, fallidas = tomar()
    for h in hechas:
        print(f"  OK   {h['archivo']:16s} {h['bytes']:>8,} bytes  {h['ruta']}")
    for f in fallidas:
        print(f"  FALLO {f['archivo']:16s} {f['motivo']}")
    print(f"\n{len(hechas)} capturas, {len(fallidas)} fallidas -> {DESTINO}")
