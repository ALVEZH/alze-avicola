#!/bin/bash
# Retira todo lo del ensayo: la instancia, la base, el código y el ambiente.
#   limpiar_ensayo.sh CARPETA
D=${1:?carpeta del cambio}
systemctl stop avicola-ensayo 2>/dev/null || true
systemctl reset-failed avicola-ensayo 2>/dev/null || true
cd /tmp
sudo -u postgres dropdb --if-exists dbavicola_ensayo
rm -rf /opt/avicola-ensayo
shred -u "$D/ensayo.env" 2>/dev/null || rm -f "$D/ensayo.env"
echo "--- comprobación ---"
echo "bases dbavicola_ensayo: $(sudo -u postgres psql -qAt -c "SELECT count(*) FROM pg_database WHERE datname='dbavicola_ensayo'")"
echo "escuchas en :8079: $(ss -ltn | grep -c ':8079 ' || true)"
echo "carpeta /opt/avicola-ensayo: $([ -e /opt/avicola-ensayo ] && echo existe || echo no existe)"
echo "unidad avicola-ensayo: $(systemctl is-active avicola-ensayo 2>/dev/null || true)"
echo "ambiente del ensayo: $([ -e "$D/ensayo.env" ] && echo existe || echo borrado)"
