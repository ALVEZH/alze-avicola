#!/bin/bash
# ===================================================================
# Respaldo de ALZE Avícola
#
# Base de datos y fotos. Corre con prioridad baja para no estorbarle a
# Odoo, que comparte la máquina.
#
# Lo importante no es respaldar: es poder restaurar. Por eso este guion
# **verifica cada respaldo restaurándolo** en una base temporal y
# comparando conteos. Un respaldo que nunca se restauró es una hipótesis.
# ===================================================================
set -uo pipefail

DESTINO=${DESTINO:-/opt/avicola/respaldos}
DIAS=${DIAS:-14}
# El DSN llega por el ambiente del servicio: el usuario postgres NO puede leer
# el .env de la aplicacion, y esta bien que no pueda.
DSN=${AVICOLA_DB_DSN:-}
if [ -z "$DSN" ]; then
    echo "ROJO: falta AVICOLA_DB_DSN en el ambiente del servicio"
    exit 2
fi
SELLO=$(date +%Y-%m-%d_%H%M)
BASE=dbavicola

mkdir -p "$DESTINO"
cd "$DESTINO" || exit 2

echo "=== Respaldo $SELLO ==="

# ---- 1. la base ----
ARCHIVO="$DESTINO/dbavicola-$SELLO.dump"
if ! nice -n 15 ionice -c3 pg_dump -Fc -d "$DSN" -f "$ARCHIVO"; then
    echo "ROJO: falló el respaldo de la base"
    exit 1
fi
echo "Base:  $(du -h "$ARCHIVO" | cut -f1)  $ARCHIVO"

# ---- 2. las fotos ----
# Se cuentan en disco y dentro del tar, y tienen que cuadrar. Antes el error de
# tar se mandaba a /dev/null: el usuario postgres no podía leer las fotos (son
# 440 avicola:avicola) y cada noche quedaba un tar vacío de 45 bytes reportado
# como respaldo (H24, 2026-10-22). La lectura la da SupplementaryGroups=avicola
# en la unidad; si alguien la quita, esto lo dice en ROJO.
FOTOS="$DESTINO/fotos-$SELLO.tar.gz"
FOTOS_OK=1
if [ -d /opt/avicola/datos/imagenes ]; then
    EN_DISCO=$(find /opt/avicola/datos/imagenes -type f 2>/dev/null | wc -l)
    if nice -n 15 ionice -c3 tar -czf "$FOTOS" -C /opt/avicola/datos imagenes; then
        EN_TAR=$(tar -tzf "$FOTOS" | grep -vc '/$')
    else
        EN_TAR=-1
    fi
    if [ "$EN_TAR" -ge 0 ] && [ "$EN_TAR" = "$EN_DISCO" ]; then
        echo "Fotos: $(du -h "$FOTOS" | cut -f1)  $FOTOS  ($EN_TAR archivo(s), cuadra con el disco)"
    else
        echo "ROJO: el respaldo de fotos no cuadra (en disco $EN_DISCO, en el tar $EN_TAR)"
        FOTOS_OK=0
    fi
fi

# ---- 3. la prueba que importa: restaurar de verdad ----
TEMPORAL="restaura_prueba_$$"
echo "Verificando: se restaura en una base temporal y se comparan conteos..."
psql -d "$DSN" -qtc "SELECT 1" > /dev/null || { echo "ROJO: sin conexión"; exit 1; }
createdb "$TEMPORAL" 2>/dev/null || { echo "ROJO: no se pudo crear la base temporal"; exit 1; }

if nice -n 15 pg_restore -d "$TEMPORAL" "$ARCHIVO" > /dev/null 2>&1; then
    LEER='SELECT (SELECT count(*) FROM alze.reporte) || "/" || (SELECT count(*) FROM alze.fact_produccion) || "/" || (SELECT count(*) FROM app.usuario)'
    LEER=${LEER//\"/\'}
    ORIGINAL=$(psql -d "$DSN" -qtAc "$LEER" 2>/dev/null)
    COPIA=$(psql -d "$TEMPORAL" -qtAc "$LEER" 2>/dev/null)
    dropdb "$TEMPORAL" 2>/dev/null
    if [ -n "$ORIGINAL" ] && [ "$ORIGINAL" = "$COPIA" ]; then
        echo "VERDE: la copia restaura y cuadra ($ORIGINAL reportes/hechos/usuarios)"
    else
        echo "ROJO: la copia restauró pero NO cuadra (original $ORIGINAL, copia $COPIA)"
        exit 1
    fi
else
    dropdb "$TEMPORAL" 2>/dev/null
    echo "ROJO: el respaldo no se pudo restaurar. NO sirve."
    exit 1
fi

# ---- 4. tirar lo viejo ----
BORRADOS=$(find "$DESTINO" -maxdepth 1 -name 'dbavicola-*.dump' -mtime +"$DIAS" -print -delete | wc -l)
BORRADOS=$((BORRADOS + $(find "$DESTINO" -maxdepth 1 -name 'fotos-*.tar.gz' -mtime +"$DIAS" -print -delete | wc -l)))
echo "Rotación: $BORRADOS archivo(s) de más de $DIAS días borrados"
echo "En disco: $(ls -1 "$DESTINO"/dbavicola-*.dump 2>/dev/null | wc -l) respaldo(s), $(du -sh "$DESTINO" | cut -f1)"

# ---- 5. dejarlo anotado donde la aplicación lo vea ----
if [ "$FOTOS_OK" = 1 ]; then
    NIVEL=info;  MENSAJE='Respaldo verificado: restaura y cuadra'
else
    NIVEL=error; MENSAJE='Respaldo incompleto: la base restaura y cuadra, las fotos no'
fi
psql -d "$DSN" -qc "INSERT INTO app.bitacora (nivel,origen,mensaje,detalle)
  VALUES ('$NIVEL','respaldo','$MENSAJE',
          'archivo: $ARCHIVO');" > /dev/null 2>&1

echo "=== Listo ==="
[ "$FOTOS_OK" = 1 ] || exit 1
