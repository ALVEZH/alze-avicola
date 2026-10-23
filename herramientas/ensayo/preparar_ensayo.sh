#!/bin/bash
# Copia desechable de AVI-001: base dbavicola_ensayo + instancia en 127.0.0.1:8079.
#
#   preparar_ensayo.sh CARPETA antes|nuevo
#
# CARPETA (en la VM, de root) trae:
#   app.tgz   tar de /opt/avicola/app con la raíz «app/»   (tar -czf app.tgz -C /opt/avicola app)
#   db.dump   pg_dump -Fc de dbavicola
#   nuevo/    sólo para «nuevo»: los archivos cambiados en su ruta relativa a /opt/avicola,
#             p. ej. nuevo/app/plantillas/guia.html. Se superponen los de nuevo/app/.
#
# NEUTRALIZAR=no deja la configuración de Evolution como en producción. Sólo para recorrer
# pantallas con GET (las capturas); por omisión Evolution apunta a un puerto muerto, porque la
# instancia es compartida con otros proyectos.
#
# Nunca toca dbavicola ni el servicio avicola.
set -euo pipefail
D=${1:?carpeta del cambio}
VERSION=${2:?antes|nuevo}
E=/opt/avicola-ensayo
NEUTRALIZAR=${NEUTRALIZAR:-si}
[ -f "$D/app.tgz" ] && [ -f "$D/db.dump" ] || { echo "ALTO: faltan $D/app.tgz o $D/db.dump"; exit 3; }

systemctl stop avicola-ensayo 2>/dev/null || true
systemctl reset-failed avicola-ensayo 2>/dev/null || true

# ---- base ----
cd /tmp
sudo -u postgres dropdb --if-exists dbavicola_ensayo
sudo -u postgres createdb dbavicola_ensayo
sudo -u postgres pg_restore -d dbavicola_ensayo < "$D/db.dump"
if [ "$NEUTRALIZAR" = si ]; then
    sudo -u postgres psql -d dbavicola_ensayo -qc "UPDATE app.configuracion
       SET valor = CASE WHEN clave='evolution.url' THEN 'http://127.0.0.1:9' ELSE '' END,
           valor_default = CASE WHEN clave='evolution.url' THEN 'http://127.0.0.1:9' ELSE '' END
     WHERE clave IN ('evolution.url','evolution.api_key','evolution.instancia')"
fi

# ---- código ----
rm -rf "$E"; mkdir -p "$E"
tar -xzf "$D/app.tgz" -C "$E" app
if [ "$VERSION" = nuevo ]; then
    [ -d "$D/nuevo/app" ] || { echo "ALTO: no hay $D/nuevo/app"; exit 3; }
    (cd "$D/nuevo" && find app -type f) | while read -r f; do
        install -D -m 644 "$D/nuevo/$f" "$E/$f"; echo "superpuesto: $f"
    done
fi
find "$E" -name __pycache__ -prune -exec rm -rf {} +
chown -R avicola:avicola "$E"

# ---- ambiente: el de producción con la base y el puerto del ensayo ----
umask 077
sed -E 's#^(AVICOLA_DB_DSN=.*)/dbavicola$#\1/dbavicola_ensayo#;
        s#^AVICOLA_PORT=.*#AVICOLA_PORT=8079#' /opt/avicola/.env > "$D/ensayo.env"
if [ "$NEUTRALIZAR" = si ]; then
    sed -i -E 's#^EVOLUTION_URL=.*#EVOLUTION_URL=http://127.0.0.1:9#;
               s#^GLOBAL_EVOLUTION_API_KEY=.*#GLOBAL_EVOLUTION_API_KEY=#' "$D/ensayo.env"
fi
grep -q '^AVICOLA_DB_DSN=.*/dbavicola_ensayo$' "$D/ensayo.env" || { echo "ALTO: el DSN del ensayo no quedó en dbavicola_ensayo"; exit 3; }

systemd-run --quiet --unit=avicola-ensayo --uid=avicola --gid=avicola \
    --property=EnvironmentFile="$D/ensayo.env" --working-directory="$E" \
    --property=Nice=15 \
    /opt/avicola/venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8079

for i in $(seq 1 30); do
    if curl -fsS -o /dev/null http://127.0.0.1:8079/salud 2>/dev/null; then
        echo "ensayo $VERSION arriba en 127.0.0.1:8079 tras ${i}s (neutralizar=$NEUTRALIZAR)"; exit 0
    fi
    sleep 1
done
echo "ROJO: la instancia de ensayo no respondió"; journalctl -u avicola-ensayo -n 30 --no-pager; exit 1
