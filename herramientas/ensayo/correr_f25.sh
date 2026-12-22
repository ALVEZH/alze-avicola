#!/bin/bash
# Ensayo de la fase 5 (resúmenes de la mañana): copia fresca de producción + sql_f25 (dos veces) + candidato + pruebas.
#   correr_f25.sh [sabotaje]
#   sabotaje: ninguno | vista_distinta | grupo_granjas | silencio_anota | rango_corrido | sin_tope | simulada_cuenta
#             | bitacora_alterada
set -uo pipefail
D=/root/avicola-cambio-20261222-f25; S=${1:-ninguno}; E=/opt/avicola-ensayo/app
PY=/opt/avicola/venv/bin/python
$D/preparar_ensayo.sh $D nuevo | grep -v '^superpuesto' || exit 3
cd /tmp
echo "--- sql_f25, 1.a corrida"; sudo -u postgres psql -d dbavicola_ensayo -X -v ON_ERROR_STOP=1 -f - < $D/nuevo/esquema/sql_f25.sql 2>&1 | tr '\n' ' '; echo
echo "--- sql_f25, 2.a corrida"; sudo -u postgres psql -d dbavicola_ensayo -X -v ON_ERROR_STOP=1 -f - < $D/nuevo/esquema/sql_f25.sql 2>&1 | tr '\n' ' '; echo
$D/sesiones.sh $D
sab() {  # sab ARCHIVO "texto viejo" "texto nuevo"
  $PY - "$1" "$2" "$3" <<'PY'
import sys
p, a, b = sys.argv[1:]
s = open(p, encoding="utf-8").read()
assert s.count(a) == 1, f"sabotaje: ancla {s.count(a)} veces en {p}"
open(p, "w", encoding="utf-8").write(s.replace(a, b))
print("SABOTAJE aplicado en", p)
PY
}
case $S in
  ninguno) ;;
  vista_distinta) sab $E/alertas.py 'decisiones = [decidir(cx, alerta, c, k) for c in regla(cx, alerta, hoy)]' 'decisiones = [decidir(cx, alerta, c, contexto(cx, True)) for c in regla(cx, alerta, hoy)]' ;;
  grupo_granjas) sab $E/alertas.py '    if grupo_granjas and d == grupo_granjas.strip():' '    if False:' ;;
  silencio_anota) sab $E/alertas.py 'r.update(accion="espera", motivo="horario de silencio: sale cuando termine")' 'r.update(accion="anotar", motivo="horario de silencio")' ;;
  rango_corrido) sab $E/alertas.py 'desde, hasta, ayer = hoy - timedelta(days=dias), hoy' 'desde, hasta, ayer = hoy - timedelta(days=dias + 1), hoy' ;;
  sin_tope) sab $E/alertas.py 'if f and f["fallas"] >= k["reintentos"]:' 'if f and f["fallas"] >= k["reintentos"] + 100:' ;;
  simulada_cuenta) sab $E/alertas.py 'bool_or(entregada AND NOT simulada) ok' 'bool_or(true) ok' ;;
  bitacora_alterada) sudo -u postgres psql -d dbavicola_ensayo -qX -c "ALTER TABLE app.auditoria DISABLE TRIGGER ALL; UPDATE app.auditoria SET nota = coalesce(nota,'') || ' (alterado)' WHERE auditoria_id = (SELECT auditoria_id FROM app.auditoria ORDER BY auditoria_id OFFSET 5 LIMIT 1); ALTER TABLE app.auditoria ENABLE TRIGGER ALL;" && echo "SABOTAJE: un renglón viejo de la bitácora cambiado" ;;
  *) echo "sabotaje desconocido"; exit 2 ;;
esac
case $S in vista_distinta|grupo_granjas|silencio_anota|rango_corrido|sin_tope|simulada_cuenta)
  find $E -name __pycache__ -prune -exec rm -rf {} +
  systemctl restart avicola-ensayo
  for i in $(seq 1 30); do curl -fsS -o /dev/null http://127.0.0.1:8079/salud 2>/dev/null && break; sleep 1; done ;;
esac
cd $D/nuevo
set -a; . $D/ensayo.env; . $D/tokens.env; set +a
export AVICOLA_APP=$E AVICOLA_ENSAYO_BASE=http://127.0.0.1:8079
echo "--- pruebas (sabotaje: $S)"
if [ "$S" = ninguno ]; then
  $PY -m pytest -q -rfs -p no:cacheprovider pruebas/test_resumenes_ensayo.py pruebas/test_patrones_reglas.py \
      pruebas/test_patrones_ensayo.py pruebas/test_causas_y_candado.py pruebas/test_colores_por_origen.py \
      pruebas/test_candado_de_firma.py pruebas/test_bitacora_y_ciego.py 2>&1 | tail -30
else
  $PY -m pytest -q -rf -p no:cacheprovider pruebas/test_resumenes_ensayo.py 2>&1 \
      | grep -E "^FAILED|passed|failed|error" | cut -c1-220 | tail -12
fi
