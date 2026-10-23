#!/bin/bash
# Toma las capturas de la Guía contra la instancia de ENSAYO (127.0.0.1:8079), no contra
# producción: capturas.py crea un usuario temporal, su sesión y renglones de auditoría en la
# base a la que apunta, y así nada de eso cae en dbavicola.
#
#   tomar_capturas.sh CARPETA      (después de preparar_ensayo.sh CARPETA nuevo|antes)
#
# Deja las imágenes en CARPETA/capturas-nuevas/. Copiarlas a producción es otro paso.
set -euo pipefail
D=${1:?carpeta del cambio}
E=/opt/avicola-ensayo
OUT=$E/capturas-nuevas
grep -q '^AVICOLA_DB_DSN=.*/dbavicola_ensayo$' "$D/ensayo.env" || { echo "ALTO: el ambiente no apunta al ensayo"; exit 3; }

rm -rf "$OUT"; install -d -o avicola -g avicola "$OUT"
sed -e 's#^BASE = .*#BASE = "http://127.0.0.1:8079"#' \
    -e "s#^DESTINO = .*#DESTINO = \"$OUT\"#" "$E/app/capturas.py" > "$E/app/capturas_ensayo.py"
grep -q '^BASE = "http://127.0.0.1:8079"$' "$E/app/capturas_ensayo.py" \
  && grep -q "^DESTINO = \"$OUT\"$" "$E/app/capturas_ensayo.py" \
  || { echo "ALTO: no se pudo apuntar capturas.py al ensayo"; exit 3; }
chown avicola:avicola "$E/app/capturas_ensayo.py"

# El DSN viaja en el EnvironmentFile, no en la línea de comandos.
systemd-run --quiet --wait --pipe --uid=avicola --gid=avicola \
    --property=EnvironmentFile="$D/ensayo.env" --working-directory="$E/app" \
    --property=Nice=15 \
    /opt/avicola/venv/bin/python -I capturas_ensayo.py

rm -rf "$D/capturas-nuevas"; cp -a "$OUT" "$D/capturas-nuevas"
ls -la "$D/capturas-nuevas"
