# Levantar el sistema desde cero

> Probado siguiendo estos pasos sobre la instalación real. Lo que no se pudo
> comprobar viene marcado como **sin probar**.

## Lo que hace falta

- Ubuntu 24.04 con PostgreSQL 16 y Python 3.12
- `npm` (para el cliente de sesión) y `wkhtmltoimage` (para las capturas)
- Salida a internet hacia `api.anthropic.com` y `nodejs.org`
- Un IIS que publique el subdominio, si se quiere acceso desde fuera

## 1 · Usuario, carpetas y base

```sh
sudo useradd -r -m -d /opt/avicola -s /usr/sbin/nologin avicola
sudo mkdir -p /opt/avicola/{app,pruebas,carga,datos/imagenes/{originales,canonicas,trabajo},respaldos,docs}
sudo chown -R avicola:avicola /opt/avicola
sudo chmod 750 /opt/avicola/datos/imagenes

sudo -u postgres createuser avicola --pwprompt
sudo -u postgres createdb dbavicola -O avicola
```

El rol **no** debe tener privilegios sobre las bases de Odoo. Se comprueba con:

```sh
sudo -u postgres psql -d dbodoo -c "SET ROLE avicola; SELECT 1 FROM res_users LIMIT 1;"
# tiene que fallar con "permission denied"
```

## 2 · El entorno de Python

```sh
sudo -u avicola python3 -m venv /opt/avicola/venv
sudo -u avicola /opt/avicola/venv/bin/pip install \
  fastapi uvicorn jinja2 "psycopg[binary]" pillow httpx openpyxl pytest python-multipart
```

## 3 · Las credenciales

`/opt/avicola/.env`, propiedad de `avicola`, permisos **600**:

```
AVICOLA_DB_DSN=postgresql://avicola:LA-CONTRASEÑA@127.0.0.1:5432/dbavicola
EVOLUTION_URL=http://10.0.0.1:3800
EVOLUTION_INSTANCE_NAME=ALZE BOT
GLOBAL_EVOLUTION_API_KEY=...
```

## 4 · El esquema

En orden. Cada archivo es idempotente: se puede volver a correr.

```sh
cd /opt/avicola/carga
for f in schema_postgres.sql schema_app.sql persona.sql sql_b4.sql sql_b5.sql sql_b6.sql \
         sql_b7.sql sql_c1.sql sql_c5.sql sql_c6.sql sql_f2.sql sql_f3.sql \
         sql_candado.sql; do
  sudo -u avicola /opt/avicola/venv/bin/python -c "
import psycopg,sys
dsn=next(l.split('=',1)[1].strip() for l in open('/opt/avicola/.env') if l.startswith('AVICOLA_DB_DSN='))
psycopg.connect(dsn,autocommit=True).execute(open(sys.argv[1]).read())" "$f"
done
```

Después, el sembrado de permisos, roles y configuración:

```sh
sudo -u avicola /opt/avicola/venv/bin/python /opt/avicola/carga/sembrar_app.py
```

Eso crea el usuario root inicial y **imprime su contraseña una sola vez**. Anótala:
no se puede recuperar, solo restablecer.

## 5 · Los servicios

Cuatro unidades en `/etc/systemd/system/`:

| Unidad | Qué hace |
|---|---|
| `avicola.service` | El sitio, en el puerto 8070 |
| `avicola-tareas.service` | El planificador, con `Nice=15` y E/S ociosa |
| `avicola-respaldo.service` + `.timer` | Respaldo verificado, diario a las 02:30 |

```sh
sudo systemctl daemon-reload
sudo systemctl enable --now avicola avicola-tareas avicola-respaldo.timer
sudo systemctl is-active avicola avicola-tareas odoo19
```

El respaldo necesita el DSN sin poder leer el `.env` de la aplicación:

```sh
sudo grep '^AVICOLA_DB_DSN=' /opt/avicola/.env > /etc/avicola-respaldo.env
sudo chown root:postgres /etc/avicola-respaldo.env
sudo chmod 640 /etc/avicola-respaldo.env
```

Y necesita **leer las fotos**, que son `440 avicola:avicola`. Sin este paso el tar de fotos sale
vacío cada noche —así estuvo hasta el 2026-10-22— y `respaldo.sh` lo reporta en ROJO. El grupo
se le da sólo a la unidad, no al usuario `postgres` del sistema:

```sh
sudo mkdir -p /etc/systemd/system/avicola-respaldo.service.d
sudo tee /etc/systemd/system/avicola-respaldo.service.d/fotos.conf > /dev/null <<'EOF'
[Service]
SupplementaryGroups=avicola
ReadOnlyPaths=/opt/avicola/herramientas /opt/avicola/.npm
EOF
sudo systemctl daemon-reload
sudo systemctl start avicola-respaldo.service
sudo journalctl -u avicola-respaldo.service -n 12 --no-pager   # debe decir «cuadra con el disco»
```

## 6 · La credencial del modelo

Sin llave de API — la suscripción no genera factura:

```sh
# Node 22 propio, sin tocar el del sistema
sudo -u avicola bash -c 'cd /opt/avicola && curl -fsSL -o /tmp/n.tar.xz \
  https://nodejs.org/dist/v22.14.0/node-v22.14.0-linux-x64.tar.xz && \
  mkdir -p node && tar -xJf /tmp/n.tar.xz -C node --strip-components=1'

sudo -u avicola env HOME=/opt/avicola npm install \
  --prefix /opt/avicola/herramientas @anthropic-ai/claude-code

sudo -u avicola env HOME=/opt/avicola PATH=/opt/avicola/node/bin:$PATH \
  /opt/avicola/herramientas/node_modules/.bin/claude auth login --claudeai
```

El último comando imprime una liga: se abre en un navegador, se autoriza, y se pega el
código de vuelta. **El código caduca en un par de minutos**, así que hay que tenerlo a
la mano.

Se comprueba con `claude auth status` → `"loggedIn": true`.

## 7 · IIS *(sin probar en una máquina limpia)*

En el servidor Windows, un sitio nuevo con **URL Rewrite** y **Application Request
Routing**, apuntando `avicola.uaalze.com` a `http://10.0.0.9:8070/`, con
`preserveHostHeader` encendido. Es la misma receta del sitio de Odoo, que ya funciona.

## 8 · Comprobar que quedó

```sh
curl -s http://127.0.0.1:8070/salud            # {"ok":true,...}
sudo -u avicola /opt/avicola/pruebas/correr.sh # tiene que decir VERDE
systemctl is-active odoo19                     # el vecino sigue vivo
```

---

## Restaurar desde un respaldo

Los respaldos viven en `/opt/avicola/respaldos`, y **cada uno ya se verificó
restaurándose** cuando se tomó.

```sh
sudo systemctl stop avicola avicola-tareas

sudo -u postgres dropdb dbavicola
sudo -u postgres createdb dbavicola -O avicola
sudo -u postgres pg_restore -d dbavicola /opt/avicola/respaldos/dbavicola-FECHA.dump

sudo tar -xzf /opt/avicola/respaldos/fotos-FECHA.tar.gz -C /opt/avicola/datos
sudo chown -R avicola:avicola /opt/avicola/datos/imagenes

sudo systemctl start avicola avicola-tareas
```

---

## Si el servicio no arranca

Primero, siempre: `journalctl -u avicola -n 40 --no-pager`.

| Lo que dice | Qué pasa |
|---|---|
| `KeyError: 'AVICOLA_DB_DSN'` | El servicio no está leyendo el `.env`. Revisa `EnvironmentFile` en la unidad |
| `psycopg.OperationalError: password authentication failed` | La contraseña del `.env` no es la del rol. Vuelve a ponerla con `ALTER ROLE avicola PASSWORD ...` |
| `ModuleNotFoundError` | Falta un paquete en el venv, o el servicio no usa `/opt/avicola/venv/bin/python` |
| `Address already in use` | Algo más tiene el 8070. `ss -lntp \| grep 8070` |
| `jinja2.TemplateNotFound` | Faltan plantillas en `/opt/avicola/app/plantillas` |
| Arranca pero todo da 500 | Mira `/bitacora` en el sitio, o `app.bitacora` en la base: ahí queda la traza |

**Si Odoo se ve afectado**, es independiente: `systemctl status odoo19` y
`journalctl -u odoo19`. Nada de lo de aquí debería tocarlo — si lo tocó, fue un
`apt` disparando `needrestart`, y por eso no se usa `apt` en esa máquina.
