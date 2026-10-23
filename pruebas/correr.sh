#!/bin/bash
# Un solo comando que dice verde o rojo.
#
#   sudo -u avicola /opt/avicola/pruebas/correr.sh
#
# Comprueba primero que el sitio esté arriba: casi todas las pruebas hablan
# con él por HTTP, y una suite en rojo porque el servicio está caído
# desorienta más de lo que ayuda.
set -uo pipefail
cd /opt/avicola/pruebas || exit 2

echo "=== ALZE · pruebas automatizadas ==="
date '+%F %T %Z'
echo

if ! curl -fsS --max-time 10 http://127.0.0.1:8070/salud > /dev/null; then
    echo "ROJO: el sitio no responde en 127.0.0.1:8070."
    echo "      Arráncalo con: sudo systemctl start avicola"
    exit 2
fi
echo "Sitio arriba."

if ! systemctl is-active --quiet odoo19; then
    echo "AVISO: odoo19 no está activo. Las pruebas siguen, pero revísalo."
fi

/opt/avicola/venv/bin/python -m pytest -q "$@"
CODIGO=$?

echo
if [ $CODIGO -eq 0 ]; then
    echo "VERDE · todo pasó."
else
    echo "ROJO · algo falló. El detalle está arriba."
fi

echo -n "odoo19 después de las pruebas: "
systemctl is-active odoo19
exit $CODIGO
