# ALZE Avícola

Captura de los reportes diarios de granja de ALZE. El encargado manda la foto del reporte en
papel; el sistema la guarda intacta, un modelo la transcribe bloque por bloque, se pasan 15
revisiones, Control de Producción la coteja contra la foto («Doy OK») y cierra el día firmando.
**Nada es dato real hasta que se firma.**

| | |
|---|---|
| **Qué es** | FastAPI + Jinja2 + PostgreSQL 16, sin ORM. La lectura de fotos usa el cliente de Claude Code sobre la suscripción —sin llave de API, sin factura nueva— |
| **Dónde corre** | `avicola.uaalze.com` → IIS en `10.0.0.1` → VM `10.0.0.9`, puerto 8070, servicio `avicola`, carpeta `/opt/avicola`, base `dbavicola` |
| **Con quién comparte la VM** | Odoo 19 (8069) y ALZE Alimento (8071). **Odoo va primero**: el planificador y el respaldo corren con prioridad baja |
| **Estado al 2026-10-22** | Desplegado y respondiendo, **pero nunca ha operado un día real**: 0 cierres, 0 firmas. Falta iniciar la sesión del modelo en la VM, conectar el grupo de WhatsApp y dar de alta a la gente |

---

## Cómo está organizado

Cada carpeta corresponde a un lugar del servidor:

| Carpeta | En el servidor | Qué es |
|---|---|---|
| `app/` | `/opt/avicola/app` | El sitio, la interpretación, el planificador, las alertas, el exportador. 34 plantillas |
| `pruebas/` | `/opt/avicola/pruebas` | La suite y `correr.sh`. **Leer el aviso de abajo antes de correrla** |
| `carga/` | `/opt/avicola/carga` | Catálogos (`dim_*.csv`, `parvada.csv`) y los guiones con que se sembró la base |
| `esquema/` | `/opt/avicola/carga/*.sql` | Los `.sql` en orden de aplicación, más `dbavicola-esquema.sql`: un `pg_dump -s`, la estructura completa sin datos |
| `docs/` | `/opt/avicola/docs` | Lo que muestra la Wiki: operación diaria, arquitectura, modelo de datos, rutas, reglas, parámetros, permisos, despliegue |
| `operacion/` | `/etc/systemd/system/` y `/opt/avicola/respaldo.sh` | Las cuatro unidades, el drop-in de fotos del respaldo, el guion de respaldo y las plantillas de los dos archivos de ambiente |
| `herramientas/ensayo/` | no vive en el servidor | Cómo probar un cambio en una **copia desechable** de la base, nunca en `dbavicola`. Ver su `LEEME.md` |

## Lo que no está, y por qué

Está explicado renglón por renglón en `.gitignore`. En corto: **credenciales** (sólo las
plantillas, sin valores), **volcados con datos**, las **capturas** de la Guía —muestran datos
reales y un PNG en el historial no se puede retirar— y las **transcripciones de los reportes
reales** de agosto. Todo eso vive en el servidor y entra en el respaldo nocturno.

---

## Cómo se cambia algo

Desde el 2026-10-22, igual que en `alze-alimento`: **el orden es git → servidor, nunca al
revés.**

1. Se trabaja en una **rama**, no en `main`.
2. Se prueba en la copia desechable con `herramientas/ensayo/` —primero con el código de antes,
   donde la prueba nueva **tiene que fallar**, después con el nuevo—.
3. Entra a `main` con **merge**.
4. El servidor se actualiza **desde `origin/main`**, con el guion:

```sh
bash despliegue/desplegar-desde-git.sh                 # dice qué haría; no toca nada
bash despliegue/desplegar-desde-git.sh --solo-ensayo   # prueba el candidato en una copia desechable
bash despliegue/desplegar-desde-git.sh --va            # despliega
```

Lo que manda sale de `git archive`, nunca del disco. Antes de tocar producción levanta el
código candidato en una copia desechable de la base y le pide `/salud`; si no contesta, se
detiene. Respalda lo que va a pisar (con su `revertir.sh`), reinicia `avicola`, y sólo si
`/salud` contesta escribe el sello `/opt/avicola/.corriendo-produccion` con el commit que
arrancó. Al final vuelve a comparar todo: termina en VERDE sólo si el servidor es `main` byte
por byte. No borra nada ni aplica `.sql` a la base. Se corre desde Git Bash con la llave de
root de la VM: el servidor no puede leer el repositorio.

Para probar un commit que todavía no está en `main`: `REF=<commit> bash despliegue/desplegar-desde-git.sh --solo-ensayo`.

**Cuatro cosas que no cambian aunque haya git:** no se usa `apt` en `10.0.0.9`; ningún secreto va
en la línea de comandos; se respalda antes de sobrescribir; y al cerrar cada bloque de trabajo
se comprueba que `odoo19` siga `active`.

## Avisos que cuestan caro si se ignoran

- ⛔ **`pruebas/correr.sh` corre contra `dbavicola` de producción** y usa los reportes reales del
  05, 07 y 08 de agosto: sus fixtures borran `cierre_dia` y `validacion_control` y regresan los
  hechos a provisional. En cuanto haya una firma real, la suite la deshace. Para probar, la copia
  desechable.
- ⚠ **La sesión del modelo se comprueba con una llamada real**, no con `claude auth status`: ése
  sólo mira que exista el archivo de credenciales, y la aplicación tampoco sabe distinguir una
  sesión vencida.
- ⚠ **Las capturas de `app/estaticos/capturas/` se sirven sin sesión**: cualquiera con la
  dirección las abre desde internet.

## Reconstruir desde cero

`docs/DESPLIEGUE.md`. La estructura de la base sale de `esquema/`; los datos, del respaldo
nocturno de la VM (`/opt/avicola/respaldos/dbavicola-AAAA-MM-DD_HHMM.dump`, restaurado y
comparado cada noche).
