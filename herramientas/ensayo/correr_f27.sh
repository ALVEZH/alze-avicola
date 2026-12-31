#!/bin/bash
# Ensayo de F27 (lector claude-opus-5-6, regla de piezas y V14): copia fresca de producción + sql_f27 (dos veces) +
# candidato + pruebas del cambio y la regresión de «=».
#   correr_f27.sh [sabotaje]
#   sabotaje: ninguno | suma_ignorada | pisa_corregido | v14_sin_correr | v14_marca_corregidos | sin_reintento
#             | sin_parametro
# Cada sabotaje rompe una protección a propósito; el ensayo tiene que salir en rojo con un mensaje que diga cuál.
set -uo pipefail
D=/root/avicola-cambio-20261230-f27; S=${1:-ninguno}; E=/opt/avicola-ensayo/app
PY=/opt/avicola/venv/bin/python
$D/preparar_ensayo.sh $D nuevo | grep -v '^superpuesto' || exit 3
cd /tmp
echo "--- sql_f27, 1.a corrida"; sudo -u postgres psql -d dbavicola_ensayo -X -v ON_ERROR_STOP=1 -f - < $D/nuevo/esquema/sql_f27.sql 2>&1 | tr '\n' ' '; echo
echo "--- sql_f27, 2.a corrida"; sudo -u postgres psql -d dbavicola_ensayo -X -v ON_ERROR_STOP=1 -f - < $D/nuevo/esquema/sql_f27.sql 2>&1 | tr '\n' ' '; echo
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
  suma_ignorada) sab $E/normalizador.py 'if regla == REGLA_SUMA and declarado != suma_comp and not total_corregido:' 'if False:' ;;
  pisa_corregido) sab $E/normalizador.py 'and declarado != suma_comp and not total_corregido:' 'and declarado != suma_comp:' ;;
  v14_sin_correr) sab $E/validador.py '("V14", "v14_tipos_contra_total"), ' '' ;;
  v14_marca_corregidos) sab $E/validador.py '            if f["fila"] in corregidos:
                continue
            par = tipos_contra_total' '            par = tipos_contra_total' ;;
  sin_reintento) sab $E/interprete.py '"503",
                            "schema_enforcement_failed"))' '"503"))' ;;
  sin_parametro) sudo -u postgres psql -d dbavicola_ensayo -XAtqc "DELETE FROM app.configuracion WHERE clave='normalizacion.piezas_si_no_cuadra'"; echo "SABOTAJE aplicado en la base" ;;
  *) echo "sabotaje desconocido"; exit 2 ;;
esac
find $E -name __pycache__ -prune -exec rm -rf {} +
cd $D/nuevo
set -a; . $D/ensayo.env; set +a
export AVICOLA_APP=$E
echo "--- pruebas (sabotaje: $S)"
$PY -m pytest -q -rfs -p no:cacheprovider pruebas/test_lectura_f27.py pruebas/test_lectura_f27_ensayo.py \
    pruebas/test_igual_vale_nada.py 2>&1 | grep -E "^FAILED|^SKIPPED|^ERROR|passed|failed|error|skipped" | cut -c1-260 | tail -20
