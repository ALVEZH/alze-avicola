#!/bin/bash
# =====================================================================
# LA MITAD DEL DESPLIEGUE QUE CORRE EN 10.0.0.9 — como root
#
#     bash aplicar-en-servidor.sh CARPETA COMMIT solo-ensayo|va REINICIA
#
# No se corre a mano: la llama desplegar-desde-git.sh, que la manda DENTRO
# del paquete de `git archive`. Así esta mitad también sale de git y no de
# una copia que alguien dejó en el servidor.
#
# CARPETA trae:
#   paquete/        los archivos pendientes, con la estructura del repositorio
#   pendientes.txt  repositorio <TAB> ruta en el servidor <TAB> modo en git
#
# Orden, y por qué es éste:
#   1. el código candidato se levanta en una COPIA DESECHABLE de la base
#      (dbavicola_ensayo, 127.0.0.1:8079) y se le pide /salud y /entrar.
#      Un .py roto sólo truena al importarse: compilar no lo descubre, y en
#      alze-alimento producción se cayó dos veces por eso.
#   2. respaldo de TODO lo que se va a pisar, antes de pisar nada.
#   3. instalación conservando dueño y permisos de lo que ya está.
#   4. reinicio y /salud. Sólo si contesta se escribe el SELLO.
# =====================================================================
set -uo pipefail

D=${1:?carpeta}; COMMIT=${2:?commit}; MODO=${3:?solo-ensayo|va}; REINICIA=${4:?0|1}
RAIZ=/opt/avicola
SELLO=$RAIZ/.corriendo-produccion
ENSAYO=$D/paquete/herramientas/ensayo

# Dos despliegues a la vez se pisarían el respaldo y el sello.
exec 9>/run/avicola-despliegue.lock
flock -n 9 || { echo "⛔ HAY OTRO DESPLIEGUE EN CURSO. No se tocó nada."; exit 3; }

TAB=$'\t'
toca_app=0; grep -q "^app/" "$D/pendientes.txt" && toca_app=1

# ---- 1 · el candidato, en la copia desechable ----------------------
if [ $toca_app -eq 1 ] || [ "$REINICIA" = 1 ]; then
    echo "  1 · probando el candidato en una copia desechable (127.0.0.1:8079)..."
    E=$D/ensayo; rm -rf "$E"; mkdir -p "$E/cand"
    tar -C $RAIZ --exclude=__pycache__ --exclude=app/estaticos/capturas -cf - app | tar -C "$E/cand" -xf -
    while IFS="$TAB" read -r repo srv modo; do
        case "$repo" in app/*) install -D -m 644 "$D/paquete/$repo" "$E/cand/$repo" ;; esac
    done < "$D/pendientes.txt"
    tar -czf "$E/app.tgz" -C "$E/cand" app
    (cd /tmp && sudo -u postgres pg_dump -Fc -d dbavicola) > "$E/db.dump"
    SALUD=""; ENTRAR=""
    if bash "$ENSAYO/preparar_ensayo.sh" "$E" antes > "$E/preparar.log" 2>&1; then
        SALUD=$(curl -s -m 10 http://127.0.0.1:8079/salud)
        ENTRAR=$(curl -s -o /dev/null -m 10 -w '%{http_code}' http://127.0.0.1:8079/entrar)
    fi
    bash "$ENSAYO/limpiar_ensayo.sh" "$E" > "$E/limpiar.log" 2>&1
    rm -rf "$E/cand" "$E/app.tgz" "$E/db.dump"   # el volcado es de datos reales: no se queda
    echo "      /salud:  ${SALUD:-(no contestó)}"
    echo "      /entrar: ${ENTRAR:-(no contestó)}"
    case "$SALUD" in
        *'"servicio":"avicola"'*'"ok":true'*) [ "$ENTRAR" = 200 ] || SALUD="" ;;
        *) SALUD="" ;;
    esac
    if [ -z "$SALUD" ]; then
        echo
        echo "⛔ EL CANDIDATO NO LEVANTÓ EN LA COPIA DESECHABLE."
        echo "   **PRODUCCIÓN NO SE TOCÓ** y sigue corriendo lo de antes."
        echo "   Lo que dijo al arrancar:"
        tail -25 "$E/preparar.log" | sed 's/^/      /'
        grep -E "bases|escuchas|unidad" "$E/limpiar.log" | sed 's/^/      limpieza: /'
        exit 1
    fi
    grep -E "bases|escuchas|unidad" "$E/limpiar.log" | sed 's/^/      limpieza: /'
fi
if [ "$MODO" = solo-ensayo ]; then
    echo
    echo "EL CANDIDATO $COMMIT LEVANTA. **PRODUCCIÓN NO SE TOCÓ** (--solo-ensayo)."
    exit 0
fi

# ---- 2 · respaldo de todo lo que se va a pisar, ANTES de pisar ----
B=$D/antes; mkdir -p "$B"; : > "$B/nuevos.txt"
while IFS="$TAB" read -r repo srv modo; do
    if [ -e "$srv" ]; then
        mkdir -p "$B$(dirname "$srv")" && cp -a "$srv" "$B$srv" || {
            echo "⛔ NO SE PUDO RESPALDAR $srv. No se instaló nada."; exit 1; }
    else
        echo "$srv" >> "$B/nuevos.txt"
    fi
done < "$D/pendientes.txt"
# El sello anterior se guarda DENTRO de este respaldo: si fuera un archivo común, la
# reversa de un despliegue viejo restauraría el sello del último.
cp -a "$SELLO" "$B/sello.antes" 2>/dev/null || true
cat > "$D/revertir.sh" <<REVERSA
#!/bin/bash
# Deja el servidor como estaba antes de desplegar $COMMIT.
set -uo pipefail
cd "$B" && find . -type f ! -name nuevos.txt ! -name sello.antes | while read -r f; do cp -a "\$f" "/\${f#./}"; done
while read -r f; do [ -n "\$f" ] && rm -f "\$f"; done < "$B/nuevos.txt"
if [ -f "$B/sello.antes" ]; then cp -a "$B/sello.antes" "$SELLO"; else rm -f "$SELLO"; fi
systemctl daemon-reload
systemctl restart avicola
echo "revertido a lo de antes de $COMMIT; sello: \$(cat $SELLO 2>/dev/null || echo 'sin sello')"
REVERSA
echo "  2 · respaldo de lo que se pisa: $B   (reversa: bash $D/revertir.sh)"

# ---- 3 · instalar, conservando dueño y permisos ---------------------
# Lo que ya existe guarda los suyos: git no conserva el bit de ejecución ni
# el dueño, y respaldo.sh es root 755 mientras app/ es avicola 664.
n=0; toca_systemd=0
while IFS="$TAB" read -r repo srv modo; do
    if [ -e "$srv" ]; then
        dueno=$(stat -c %U "$srv"); grupo=$(stat -c %G "$srv"); permisos=$(stat -c %a "$srv")
    else
        case "$srv" in
            /etc/*|$RAIZ/respaldo.sh) dueno=root; grupo=root; permisos=644
                                      [ "$srv" = $RAIZ/respaldo.sh ] && permisos=755 ;;
            *) dueno=avicola; grupo=avicola; permisos=664 ;;
        esac
        padre=$(dirname "$srv"); [ -d "$padre" ] || install -d -o "$dueno" -g "$grupo" "$padre"
    fi
    install -m "$permisos" -o "$dueno" -g "$grupo" "$D/paquete/$repo" "$srv" || {
        echo "⛔ FALLÓ LA INSTALACIÓN DE $srv. Para volver: bash $D/revertir.sh"; exit 1; }
    if ! cmp -s "$D/paquete/$repo" "$srv"; then
        echo "⛔ $srv QUEDÓ DISTINTO A LO DE GIT. Para volver: bash $D/revertir.sh"; exit 1
    fi
    case "$srv" in /etc/systemd/*) toca_systemd=1 ;; esac
    n=$((n+1))
done < "$D/pendientes.txt"
echo "  3 · instalados: $n, cada uno comparado contra el paquete"
[ $toca_systemd -eq 1 ] && systemctl daemon-reload && echo "      systemd: daemon-reload"

# ---- 4 · reinicio, /salud y sello -------------------------------------
if [ "$REINICIA" = 1 ]; then
    ODOO=$(systemctl show -p MainPID --value odoo19)
    echo "  4 · reiniciando avicola (avicola-tareas reinicia con él: PartOf)..."
    systemctl restart avicola
    SALUD=""
    for i in $(seq 1 30); do
        SALUD=$(curl -s -m 5 http://127.0.0.1:8070/salud 2>/dev/null)
        case "$SALUD" in *'"ok":true'*) break ;; esac
        SALUD=""; sleep 1
    done
    if [ -z "$SALUD" ]; then
        echo
        echo "⛔ PRODUCCIÓN NO CONTESTÓ /salud DESPUÉS DE REINICIAR. El sello NO se escribió."
        echo "   Para volver: bash $D/revertir.sh"
        journalctl -u avicola -n 25 --no-pager | sed 's/^/      /'
        exit 1
    fi
    echo "      /salud tras ${i}s: $SALUD"
    # El sello se escribe DESPUÉS de que el proceso nuevo contestó, nunca antes:
    # es lo que dice qué código está en memoria, no qué archivos hay en disco.
    echo "$COMMIT" > "$SELLO"
    echo "      sello: $(cat "$SELLO")"
    echo "      odoo19: $(systemctl is-active odoo19), PID $ODOO -> $(systemctl show -p MainPID --value odoo19)"
fi
echo
echo "APLICADO $COMMIT en el servidor."
