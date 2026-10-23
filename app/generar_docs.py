"""
Genera la documentación técnica LEYENDO EL SISTEMA, no a mano.

El catálogo de rutas, el modelo de datos, las reglas, la configuración y la
matriz de permisos salen del código y de la base en el momento de correr esto.
Una documentación escrita a mano envejece en silencio; esta se regenera y se
nota enseguida si algo cambió.
"""
import os
import sys

sys.path.insert(0, "/opt/avicola/app")
os.environ.setdefault("AVICOLA_DB_DSN", next(
    l.split("=", 1)[1].strip() for l in open("/opt/avicola/.env", encoding="utf-8")
    if l.startswith("AVICOLA_DB_DSN=")))

import psycopg
from psycopg.rows import dict_row

import main

DSN = os.environ["AVICOLA_DB_DSN"]
SALIDA = "/opt/avicola/docs"


def cx():
    return psycopg.connect(DSN, row_factory=dict_row, autocommit=True)


def endpoints():
    filas = []
    for r in main.app.routes:
        ruta = getattr(r, "path", None)
        metodos = sorted(getattr(r, "methods", []) or [])
        if not ruta or ruta.startswith("/estaticos"):
            continue
        permiso = None
        for dep in getattr(getattr(r, "dependant", None), "dependencies", []) or []:
            permiso = getattr(dep.call, "permiso_exigido", None) or permiso
        fn = getattr(r, "endpoint", None)
        doc = ((fn.__doc__ or "").strip().split("\n")[0] if fn else "")
        filas.append({"ruta": ruta,
                      "metodos": ",".join(m for m in metodos
                                          if m not in ("HEAD", "OPTIONS")),
                      "permiso": permiso, "doc": doc})
    return sorted(filas, key=lambda f: f["ruta"])


def escribir():
    os.makedirs(SALIDA, exist_ok=True)
    c = cx()

    # ---------------------------------------------------- catálogo de rutas
    eps = endpoints()
    sin_permiso = [e for e in eps if not e["permiso"]]
    with open(os.path.join(SALIDA, "ENDPOINTS.md"), "w", encoding="utf-8") as f:
        f.write("# Catálogo de rutas y permisos\n\n")
        f.write("> Generado leyendo la aplicación, no escrito a mano.\n\n")
        f.write(f"**{len(eps)} rutas.** {len(eps) - len(sin_permiso)} exigen un permiso; "
                f"{len(sin_permiso)} no.\n\n")
        f.write("| Ruta | Métodos | Permiso | Qué hace |\n|---|---|---|---|\n")
        for e in eps:
            per = "`" + e["permiso"] + "`" if e["permiso"] else "—"
            f.write(f"| `{e['ruta']}` | {e['metodos']} | {per} | {e['doc'][:110]} |\n")
        f.write("\n## Rutas sin permiso declarado\n\n"
                "El acceso, la salud, los archivos estáticos y el webhook — que se "
                "protege con token en vez de sesión.\n\n")
        for e in sin_permiso:
            f.write(f"- `{e['ruta']}`\n")

    # ------------------------------------------------------ modelo de datos
    with open(os.path.join(SALIDA, "MODELO-DATOS.md"), "w", encoding="utf-8") as f:
        f.write("# Modelo de datos\n\n> Generado desde la base.\n\n")
        f.write("Dos esquemas, separados a propósito: **`alze`** es el negocio —lo que "
                "pasa en las granjas— y **`app`** es la aplicación —usuarios, "
                "configuración, tareas—. Un cambio en cómo opera el sistema no debería "
                "poder tocar los datos de producción.\n")
        for esquema in ("alze", "app"):
            tablas = c.execute(
                "SELECT c.relname AS tabla, obj_description(c.oid) AS nota, c.relkind "
                "FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace "
                "WHERE n.nspname=%s AND c.relkind IN ('r','v') "
                "ORDER BY c.relkind DESC, c.relname", (esquema,)).fetchall()
            f.write(f"\n## Esquema `{esquema}`\n\n")
            f.write(f"{sum(1 for t in tablas if t['relkind'] == 'r')} tablas y "
                    f"{sum(1 for t in tablas if t['relkind'] == 'v')} vistas.\n\n")
            for t in tablas:
                tipo = "vista" if t["relkind"] == "v" else "tabla"
                f.write(f"### `{esquema}.{t['tabla']}` ({tipo})\n\n")
                if t["nota"]:
                    f.write(f"> {t['nota']}\n\n")
                cols = c.execute(
                    "SELECT a.attname col, format_type(a.atttypid,a.atttypmod) tipo, "
                    "a.attnotnull nn, col_description(a.attrelid,a.attnum) nota "
                    "FROM pg_attribute a WHERE a.attrelid=%s::regclass AND a.attnum>0 "
                    "AND NOT a.attisdropped ORDER BY a.attnum",
                    (f"{esquema}.{t['tabla']}",)).fetchall()
                f.write("| Columna | Tipo | | Nota |\n|---|---|---|---|\n")
                for col in cols:
                    obl = "obligatoria" if col["nn"] else ""
                    f.write(f"| `{col['col']}` | {col['tipo']} | {obl} | "
                            f"{col['nota'] or ''} |\n")
                f.write("\n")

    # ----------------------------------------------------------- las reglas
    with open(os.path.join(SALIDA, "REGLAS.md"), "w", encoding="utf-8") as f:
        f.write("# Reglas de validación\n\n> Generado desde `app.regla_validacion`.\n\n")
        f.write("Las reglas **no están escritas en el código**: viven en la base y se "
                "pueden apagar o ajustar sin tocar un archivo. Una regla que solo existe "
                "en el código no se puede desactivar cuando estorba.\n\n")
        f.write("| Código | Nombre | Nivel | Bloque | Activa | Qué revisa |\n"
                "|---|---|---|---|---|---|\n")
        for r in c.execute("SELECT * FROM app.regla_validacion ORDER BY bloque, codigo"):
            f.write(f"| `{r['codigo']}` | {r['nombre']} | {r['nivel']} | {r['bloque']} | "
                    f"{'sí' if r['activa'] else 'no'} | {r['descripcion']} |\n")

    # ------------------------------------------------------ la configuración
    with open(os.path.join(SALIDA, "CONFIGURACION.md"), "w", encoding="utf-8") as f:
        f.write("# Parámetros de configuración\n\n> Generado desde `app.configuracion`.\n\n")
        f.write("Todo lo que se puede cambiar sin tocar código. Los secretos no se "
                "muestran completos ni aquí ni en pantalla.\n")
        grupo = None
        for r in c.execute("SELECT * FROM app.configuracion ORDER BY grupo, orden, clave"):
            if r["grupo"] != grupo:
                grupo = r["grupo"]
                f.write(f"\n## {grupo}\n\n| Clave | Por omisión | Quién puede | Qué es |\n"
                        "|---|---|---|---|\n")
            defecto = "(secreto)" if r["tipo"] == "secreto" else (r["valor_default"] or "—")
            f.write(f"| `{r['clave']}` | {defecto} | {r['nivel_edicion']} | "
                    f"{r['descripcion']} |\n")

    # -------------------------------------------------- permisos por rol
    with open(os.path.join(SALIDA, "PERMISOS.md"), "w", encoding="utf-8") as f:
        f.write("# Permisos por rol\n\n> Generado desde `app.permiso` y `app.rol_permiso`.\n\n")
        roles = [r["rol_id"] for r in c.execute("SELECT rol_id FROM app.rol ORDER BY orden")]
        f.write("| Permiso | " + " | ".join(roles) + " | Qué autoriza |\n")
        f.write("|---" * (len(roles) + 2) + "|\n")
        for p in c.execute("SELECT * FROM app.permiso ORDER BY modulo, accion"):
            marcas = []
            for rol in roles:
                tiene = c.execute("SELECT 1 FROM app.rol_permiso WHERE rol_id=%s "
                                  "AND permiso=%s", (rol, p["permiso"])).fetchone()
                marcas.append("sí" if tiene else "—")
            sensible = " (sensible)" if p["sensible"] else ""
            f.write(f"| `{p['permiso']}`{sensible} | " + " | ".join(marcas) +
                    f" | {p['descripcion']} |\n")

    c.close()
    generados = sorted(os.listdir(SALIDA))
    for g in generados:
        print(f"  {g:22s} {os.path.getsize(os.path.join(SALIDA, g)):>9,} bytes")
    return generados


if __name__ == "__main__":
    escribir()
