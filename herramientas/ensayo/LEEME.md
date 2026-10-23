# Ensayo: probar un cambio sin tocar `dbavicola`

Todo corre **en la VM `10.0.0.9`, como root**. Se sube esta carpeta a una carpeta de cambio
(p. ej. `/root/avicola-cambio-AAAAMMDD-tema/`, permisos `700`) y se trabaja ahí. DEC-010.

## 1. Armar la carpeta del cambio

```sh
D=/root/avicola-cambio-AAAAMMDD-tema
mkdir -p $D/nuevo && chmod 700 $D
tar -czf $D/app.tgz -C /opt/avicola app                       # el código de hoy (y la reversa)
(cd /tmp && sudo -u postgres pg_dump -Fc -d dbavicola) > $D/db.dump
# los archivos cambiados, en su ruta relativa a /opt/avicola, CON FINES DE LÍNEA LF:
#   $D/nuevo/app/plantillas/guia.html, $D/nuevo/app/main.py, $D/nuevo/docs/X.md ...
```

## 2. Probar antes y después

```sh
$D/preparar_ensayo.sh $D antes      # el código de hoy  -> la prueba nueva DEBE fallar
python -I probar_....py ...
$D/preparar_ensayo.sh $D nuevo      # hoy + nuevo/app/  -> la prueba debe pasar
python -I probar_....py ...
$D/limpiar_ensayo.sh $D             # borra base, instancia, código y ambiente
```

| Guion | Qué prueba |
|---|---|
| `probar_ensayo.py ENV URL SALIDA` | Cotejo, cierre, firma, perfiles y Laboratorio (TEST-004, TEST-006). `LEER_REAL=no` evita llamar al modelo |
| `probar_docs.py ENV URL CARPETA_DOCS CODIGO_APP` | Que Manual, Guía, Operación diaria y Despliegue digan lo que hace el sistema (TEST-007) |
| `tomar_capturas.sh CARPETA` | Las 15 capturas de la Guía, tomadas contra el ensayo. Deja `CARPETA/capturas-nuevas/`; copiarlas a `/opt/avicola/app/estaticos/capturas` es otro paso (DEC-013) |

Los dos `probar_*.py` se niegan a correr si el DSN no termina en `_ensayo`, y se pueden correr
dos veces seguidas sobre la misma copia.

`NEUTRALIZAR=no preparar_ensayo.sh …` deja Evolution como en producción: **sólo** para recorrer
pantallas con GET (las capturas). Por omisión apunta a un puerto muerto.

**Límite conocido:** la Wiki lee `/opt/avicola/docs`, ruta fija; el ensayo no ve los `.md`
nuevos. `probar_docs.py` los convierte con el mismo `_md` de la aplicación.
