#!/bin/bash
# =====================================================================
# DESPLEGAR DESDE EL REPOSITORIO — NUNCA DESDE UNA COPIA DE TRABAJO
#
#     bash despliegue/desplegar-desde-git.sh                 # dice qué haría; no toca nada
#     bash despliegue/desplegar-desde-git.sh --solo-ensayo   # prueba el candidato en una
#                                                            #   copia desechable; producción no
#     bash despliegue/desplegar-desde-git.sh --va            # despliega origin/main
#
# Se corre desde la máquina de trabajo (Git Bash), con la llave de root de la VM. El
# servidor no puede leer el repositorio: ALVEZH tiene desactivadas las llaves de despliegue.
#
# POR QUÉ EXISTE
# ==============
# Victor, 21 de octubre de 2026, para alze-alimento, y vale igual aquí:
#
#     «impactas en el git con merge y de ahí lo del git lo impactas en el server»
#
# ⛔ LO QUE SE COPIA SALE DE `git archive origin/main`, NO DEL DISCO. Si saliera del
#    disco, un cambio sin registrar llegaría al servidor sin que nadie lo sepa.
#
# ⛔ LOS ARCHIVOS AL DÍA NO SIGNIFICAN QUE EL SITIO CORRA ESO. Python se carga al
#    arrancar. Por eso queda un SELLO, /opt/avicola/.corriendo-produccion, con el commit
#    que de verdad arrancó, escrito DESPUÉS de reiniciar y de que /salud contestara.
#
# ⚠ ANTES DE TOCAR PRODUCCIÓN, EL CANDIDATO SE LEVANTA EN UNA COPIA DESECHABLE de la
#   base (dbavicola_ensayo, 127.0.0.1:8079, con herramientas/ensayo/). Un .py roto sólo
#   truena al importarse; si ahí no contesta /salud, producción no se toca.
#
# LO QUE NO HACE, A PROPÓSITO
#   · No borra nada del servidor: lo que se borre de git se queda allá hasta que alguien
#     lo retire a mano (comprobar_contra_vm.py lo marca).
#   · No aplica .sql a la base: los copia a /opt/avicola/carga/, nada más.
#   · No toca Odoo, PostgreSQL ni alimento. Al final dice si odoo19 conservó su PID.
#
# Variables: SERVIDOR (root@10.0.0.9), LLAVE (~/.ssh/id_ed25519_alze). REF=<commit> sólo
# vale con --solo-ensayo, para probar algo que todavía no está en main.
# =====================================================================
set -uo pipefail

SERVIDOR=${SERVIDOR:-root@10.0.0.9}
LLAVE=${LLAVE:-$HOME/.ssh/id_ed25519_alze}
SELLO=/opt/avicola/.corriendo-produccion
MODO=ensayo
case "${1:-}" in
    "")             ;;
    --solo-ensayo)  MODO=solo-ensayo ;;
    --va)           MODO=va ;;
    *) echo "uso: bash despliegue/desplegar-desde-git.sh [--solo-ensayo | --va]"; exit 2 ;;
esac
SSH=(ssh -i "$LLAVE" -o StrictHostKeyChecking=no -o BatchMode=yes -o ConnectTimeout=15)
SCP=(scp -q -i "$LLAVE" -o StrictHostKeyChecking=no -o BatchMode=yes)

cd "$(dirname "$0")/.." || exit 2
git fetch -q origin main || { echo "NO SE PUDO LEER EL REPOSITORIO (¿gh auth?). No se tocó nada."; exit 2; }
REF=${REF:-origin/main}
if [ "$MODO" = va ] && [ "$REF" != origin/main ]; then
    echo "⛔ --va sólo despliega origin/main: lo publicado y revisado con merge."
    echo "   Para probar $REF sin tocar producción: REF=$REF bash $0 --solo-ensayo"
    exit 2
fi
COMMIT=$(git rev-parse --short "$REF" 2>/dev/null) || { echo "NO EXISTE $REF."; exit 2; }

TMP=$(mktemp -d); trap 'rm -rf "$TMP"' EXIT

# Dónde vive en el servidor cada archivo del repositorio (en DESTINO). Lo mismo que usa
# comprobar_contra_vm.py; lo que no tiene lugar allá es sólo del repositorio. Asigna en vez
# de imprimir: una subconsola por archivo costaba segundos en Windows.
destino() {
    case "$1" in
        app/*|pruebas/*|carga/*|docs/*)              DESTINO="/opt/avicola/$1" ;;
        esquema/dbavicola-esquema.sql)               DESTINO="" ;;
        esquema/*.sql)                               DESTINO="/opt/avicola/carga/${1#esquema/}" ;;
        operacion/respaldo.sh)                       DESTINO="/opt/avicola/respaldo.sh" ;;
        operacion/*.service|operacion/*.timer)       DESTINO="/etc/systemd/system/${1#operacion/}" ;;
        operacion/avicola-respaldo.service.d/*.conf) DESTINO="/etc/systemd/system/${1#operacion/}" ;;
        *)                                           DESTINO="" ;;
    esac
}

# Compara el alcance de REF contra el servidor y deja en $TMP/pendientes.txt lo que difiere.
# Las rutas viajan por la entrada estándar: en el servidor no se escribe nada.
comparar() {
    git ls-tree -r "$REF" | while IFS=$'\t' read -r meta ruta; do
        destino "$ruta"; [ -n "$DESTINO" ] && printf '%s\t%s\t%s\n' "$ruta" "$DESTINO" "${meta%% *}"
    done > "$TMP/mapa.txt"
    cut -f2 "$TMP/mapa.txt" | "${SSH[@]}" "$SERVIDOR" \
        'while IFS= read -r f; do if [ -f "$f" ]; then
             printf "%s %s\n" "$(sha256sum < "$f" | cut -d" " -f1)" "$(sed "s/\r\$//" "$f" | sha256sum | cut -d" " -f1)"
           else echo "FALTA FALTA"; fi; done' > "$TMP/huellas.txt" || {
        echo "NO SE PUDO HABLAR CON EL SERVIDOR. No se tocó nada."; exit 2; }
    [ "$(wc -l < "$TMP/mapa.txt")" -eq "$(wc -l < "$TMP/huellas.txt")" ] || {
        echo "⛔ EL SERVIDOR NO CONTESTÓ POR CADA ARCHIVO. No se tocó nada."; exit 2; }
    # Las huellas de git salen de UN `git archive` —exactamente lo que se mandaría—, no de
    # un `git cat-file` por archivo: así tardaba más de un minuto en Windows.
    rm -rf "$TMP/arbol"; mkdir "$TMP/arbol"
    # shellcheck disable=SC2046
    git archive --format=tar "$REF" -- $(cut -f1 "$TMP/mapa.txt") | tar -x -C "$TMP/arbol" || {
        echo "NO SE PUDO LEER $REF DESDE GIT. No se tocó nada."; exit 2; }
    (cd "$TMP/arbol" && cut -f1 "$TMP/mapa.txt" | xargs -d '\n' sha256sum | cut -d' ' -f1) > "$TMP/huellas-git.txt"
    [ "$(wc -l < "$TMP/mapa.txt")" -eq "$(wc -l < "$TMP/huellas-git.txt")" ] || {
        echo "⛔ GIT NO DEVOLVIÓ CADA ARCHIVO DEL ALCANCE. No se tocó nada."; exit 2; }
    : > "$TMP/pendientes.txt"; : > "$TMP/solo-eol.txt"
    paste "$TMP/mapa.txt" "$TMP/huellas.txt" "$TMP/huellas-git.txt" | while IFS=$'\t' read -r ruta d modo huellas g; do
        crudo=${huellas%% *}; normal=${huellas#* }
        [ "$g" = "$crudo" ] && continue
        printf '%s\t%s\t%s\n' "$ruta" "$d" "$modo" >> "$TMP/pendientes.txt"
        [ "$g" = "$normal" ] && echo "$ruta" >> "$TMP/solo-eol.txt"
    done
}

CORRE=$("${SSH[@]}" "$SERVIDOR" "cat $SELLO 2>/dev/null" </dev/null)
echo "=== desplegar desde el repositorio ==="
echo "    de       : $REF ($COMMIT)  $(git log -1 --format=%s "$REF" | cut -c1-70)"
echo "    a        : $SERVIDOR"
echo "    corre hoy: ${CORRE:-(sin sello: nunca se desplegó con este guion)}"
case "$MODO" in
    ensayo)      echo "    MODO     : sólo mirar. No se toca nada. --solo-ensayo o --va para que ocurra." ;;
    solo-ensayo) echo "    MODO     : probar en copia desechable. Producción no se toca." ;;
    va)          echo "    MODO     : DESPLEGAR A PRODUCCIÓN." ;;
esac
echo

comparar
CUANTOS=$(wc -l < "$TMP/pendientes.txt")
REINICIA=0
[ "${CORRE:-}" != "$COMMIT" ] && REINICIA=1
grep -q $'^app/' "$TMP/pendientes.txt" && REINICIA=1
echo "    archivos del alcance : $(wc -l < "$TMP/mapa.txt")"
echo "    distintos al servidor: $CUANTOS"
while IFS=$'\t' read -r ruta d modo; do
    if grep -qxF "$ruta" "$TMP/solo-eol.txt"; then echo "      · $ruta   (sólo fin de línea)"
    else echo "      · $ruta"; fi
done < "$TMP/pendientes.txt"
if [ "$CUANTOS" -eq 0 ] && [ $REINICIA -eq 0 ]; then
    echo
    echo "NADA QUE DESPLEGAR: los archivos y el sello dicen $COMMIT."
    exit 0
fi
[ "$CUANTOS" -eq 0 ] && echo "      (los archivos ya están; falta que el sitio ARRANQUE con ellos)"
[ $REINICIA -eq 1 ] && echo "    ⚠ hay que reiniciar avicola: el sello no dice $COMMIT o cambia código de app/"
echo

if [ "$MODO" = ensayo ]; then
    echo "NO SE TOCÓ NADA. Para probarlo:   bash despliegue/desplegar-desde-git.sh --solo-ensayo"
    echo "                 para desplegarlo: bash despliegue/desplegar-desde-git.sh --va"
    exit 0
fi

# El paquete sale de git: los pendientes, más esta misma maquinaria en la versión de REF.
LISTA=$(cut -f1 "$TMP/pendientes.txt" | tr '\n' ' ')
# shellcheck disable=SC2086
git archive --format=tar "$REF" -- $LISTA despliegue/aplicar-en-servidor.sh herramientas/ensayo \
    > "$TMP/paquete.tar" || { echo "NO SE PUDO ARMAR EL PAQUETE DESDE GIT. No se tocó nada."; exit 2; }
CARPETA=/root/avicola-despliegues/$COMMIT-$(date -u +%Y%m%d-%H%M%SZ)   # UTC, como el servidor
"${SSH[@]}" "$SERVIDOR" "mkdir -p -m 700 /root/avicola-despliegues && mkdir -m 700 $CARPETA" </dev/null &&
"${SCP[@]}" "$TMP/paquete.tar" "$TMP/pendientes.txt" "$SERVIDOR:$CARPETA/" || {
    echo "NO SE PUDO MANDAR EL PAQUETE. No se tocó nada."; exit 2; }
"${SSH[@]}" "$SERVIDOR" "mkdir $CARPETA/paquete && tar -xf $CARPETA/paquete.tar -C $CARPETA/paquete && rm $CARPETA/paquete.tar && bash $CARPETA/paquete/despliegue/aplicar-en-servidor.sh $CARPETA $COMMIT $MODO $REINICIA" </dev/null
R=$?
[ $R -ne 0 ] && exit $R
[ "$MODO" = solo-ensayo ] && exit 0

# ⛔ NO ME CREAS: se vuelve a comparar todo el alcance y el sello, desde cero.
echo
echo "=== comprobación después de desplegar ==="
comparar
CORRE=$("${SSH[@]}" "$SERVIDOR" "cat $SELLO 2>/dev/null" </dev/null)
QUEDAN=$(wc -l < "$TMP/pendientes.txt")
echo "    distintos al servidor: $QUEDAN"
echo "    sello                : ${CORRE:-(sin sello)}"
if [ "$QUEDAN" -eq 0 ] && [ "$CORRE" = "$COMMIT" ]; then
    echo "VERDE · el servidor corre exactamente $COMMIT de origin/main."
    exit 0
fi
echo "ROJO · el servidor y el repositorio NO dicen lo mismo. Reversa: bash $CARPETA/revertir.sh"
exit 1
