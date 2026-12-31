#!/bin/bash
# Ensayo de F30 (caché de prompt al leer una hoja). No llama a la API: las pruebas usan un SDK de mentira.
# Copia fresca de producción + candidato + sql_f30 dos veces (la segunda no debe cambiar nada) + pruebas de F30 y la
# regresión del cliente de la API (F14) y del candado de costo.
#   correr_f30.sh CARPETA [sabotaje]
#   sabotaje: ninguno | sin_marca | marca_siempre | costo_sin_cache | lectura_a_precio_entrada | respaldo_barato
#             | acumular_sin_cache | entrada_sin_cache | cualquier_valor_enciende | sin_parametro
# Cada sabotaje rompe una protección a propósito; el ensayo tiene que salir en rojo con un mensaje que diga cuál.
set -uo pipefail
D=${1:?carpeta del cambio}; S=${2:-ninguno}; E=/opt/avicola-ensayo/app
PY=/opt/avicola/venv/bin/python
$D/preparar_ensayo.sh $D nuevo | grep -v '^superpuesto' || exit 3
cd /tmp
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
echo "--- sql_f30, 1.a corrida"; sudo -u postgres psql -d dbavicola_ensayo -X -v ON_ERROR_STOP=1 -f - < $D/nuevo/esquema/sql_f30.sql 2>&1 | tr '\n' ' '; echo
echo "--- sql_f30, 2.a corrida"; sudo -u postgres psql -d dbavicola_ensayo -X -v ON_ERROR_STOP=1 -f - < $D/nuevo/esquema/sql_f30.sql 2>&1 | tr '\n' ' '; echo
case $S in
  ninguno) ;;
  sin_marca) sab $E/interprete.py '            foto["cache_control"] = {"type": "ephemeral"}' '            pass' ;;
  marca_siempre) sab $E/interprete.py '        if self.cache:
            # La marca va en la foto' '        if True:
            # La marca va en la foto' ;;
  costo_sin_cache) sab $E/interprete.py '            + uso.get("cache_escritura", 0) / 1e6 * pce + uso.get("cache_lectura", 0) / 1e6 * pcl, 4)' '            , 4)' ;;
  lectura_a_precio_entrada) sab $E/interprete.py 'uso.get("cache_lectura", 0) / 1e6 * pcl, 4)' 'uso.get("cache_lectura", 0) / 1e6 * pe, 4)' ;;
  respaldo_barato) sab $E/interprete.py '            self.precios_cache = (self.precios[0] * 1.25, self.precios[0] * 0.1)' '            self.precios_cache = (0.0, 0.0)' ;;
  acumular_sin_cache) sab $E/interprete.py 'CONSUMO = ("entrada", "salida", "cache_escritura", "cache_lectura")' 'CONSUMO = ("entrada", "salida")' ;;
  entrada_sin_cache) sab $E/interprete.py '    return sum(uso.get(llave, 0) or 0 for llave in ("entrada", "cache_escritura", "cache_lectura"))' '    return uso.get("entrada", 0)' ;;
  cualquier_valor_enciende) sab $E/interprete.py '"modelo.cache_prompt", "false") or "").strip().lower() == "true"' '"modelo.cache_prompt", "false") or "").strip().lower() != "false"' ;;
  sin_parametro) sudo -u postgres psql -d dbavicola_ensayo -XAtqc "DELETE FROM app.configuracion WHERE clave='modelo.cache_prompt'"; echo "SABOTAJE aplicado en la base" ;;
  *) echo "sabotaje desconocido"; exit 2 ;;
esac
find $E -name __pycache__ -prune -exec rm -rf {} +
cd $D/nuevo
set -a; . $D/ensayo.env; set +a
export AVICOLA_APP=$E
echo "--- pruebas (sabotaje: $S)"
$PY -m pytest -q -rfs -p no:cacheprovider pruebas/test_lectura_f30.py pruebas/test_lectura_f30_ensayo.py 2>&1 \
    | grep -E "^FAILED|^SKIPPED|^ERROR|passed|failed|error|skipped" | cut -c1-260 | tail -20
