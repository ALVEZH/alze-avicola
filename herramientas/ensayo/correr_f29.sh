#!/bin/bash
# Ensayo de F29 («a+b»: la a es cajas sólo si es menor que el parámetro; vuelven la regla de la suma y V14).
# Copia fresca de producción + candidato + MEDICIÓN con el código real sobre las lecturas ya pagadas (cero costo),
# antes y después de sql_f29 (dos veces) + pruebas del cambio y la regresión de F27 y de «=».
#   correr_f29.sh [sabotaje]
#   sabotaje: ninguno | umbral_ignorado | menor_o_igual | validador_con_copia | sin_cargar | valor_raro_truena
#             | sin_parametro | suma_para_todos | lista_vacia_es_todos | v14_para_todos
# Cada sabotaje rompe una protección a propósito; el ensayo tiene que salir en rojo con un mensaje que diga cuál.
set -uo pipefail
D=/root/avicola-cambio-20261231-f29; S=${1:-ninguno}; E=/opt/avicola-ensayo/app
PY=/opt/avicola/venv/bin/python; M=/root/lectura/medicion-20261230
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
medir() {  # medir ETIQUETA [opciones de medir_con_codigo]
  local t=$1; shift
  echo "--- medición con el código del ensayo: $t"
  (set -a; . $D/ensayo.env; set +a; AVICOLA_APP=$E $PY $D/medir_con_codigo.py /root/lectura/verdad.csv \
      $M/base_opus55 $M/opus56_entera $M/opus56_entera_b $M/opus56_recorte "$@" 2>&1 | cut -c1-200)
}
[ "$S" = ninguno ] && medir "antes de sql_f29 (sin umbral: la cuenta de hoy)"
echo "--- sql_f29, 1.a corrida"; sudo -u postgres psql -d dbavicola_ensayo -X -v ON_ERROR_STOP=1 -f - < $D/nuevo/esquema/sql_f29.sql 2>&1 | tr '\n' ' '; echo
echo "--- sql_f29, 2.a corrida"; sudo -u postgres psql -d dbavicola_ensayo -X -v ON_ERROR_STOP=1 -f - < $D/nuevo/esquema/sql_f29.sql 2>&1 | tr '\n' ' '; echo
if [ "$S" = ninguno ]; then
  medir "después de sql_f29 (lo que diga la base)"
  medir "después, con la regla del TOTAL escrito" --regla total_escrito
fi
case $S in
  ninguno) ;;
  umbral_ignorado) sab $E/normalizador.py '(a * por_caja if tope is None or a < tope else a)' '(a * por_caja)' ;;
  menor_o_igual) sab $E/normalizador.py 'tope is None or a < tope' 'tope is None or a <= tope' ;;
  validador_con_copia) sab $E/validador.py '    return a_piezas(cajas, restos, por_caja)' '    c, r = _limpia(cajas), _limpia(restos)
    try:
        if "+" in str(r or ""):
            a, b = str(r).split("+", 1)
            return (int(float(c)) * por_caja if c else 0) + int(float(a)) * por_caja + int(float(b))
        return (int(float(c)) * por_caja if c else 0) + (int(float(r)) if r else 0)
    except ValueError:
        return None' ;;
  sin_cargar) sab $E/normalizador.py '    with psycopg.connect(DSN, row_factory=dict_row, autocommit=True) as cx:
        cargar_notacion(cx)' '    with psycopg.connect(DSN, row_factory=dict_row, autocommit=True) as cx:
        cargar_marcas_nada(cx)' ;;
  valor_raro_truena) sab $E/normalizador.py '    except ValueError:
        MAS_CAJAS_MENOR_QUE["valor"] = None' '    except KeyError:
        MAS_CAJAS_MENOR_QUE["valor"] = None' ;;
  sin_parametro) sudo -u postgres psql -d dbavicola_ensayo -XAtqc "DELETE FROM app.configuracion WHERE clave='lectura.mas_a_es_cajas_si_menor_que'"; echo "SABOTAJE aplicado en la base" ;;
  suma_para_todos) sab $E/normalizador.py 'return REGLA_SUMA if ultima and ultima["modelo"] in lectores else REGLA_TOTAL' 'return REGLA_SUMA' ;;
  lista_vacia_es_todos) sab $E/normalizador.py '    if not lectores:
        return REGLA_TOTAL' '    if not lectores:
        return REGLA_SUMA' ;;
  v14_para_todos) sab $E/validador.py '        if regla_de_la_hoja(self.cx, rep) != REGLA_SUMA:
            return' '        if False:
            return' ;;
  *) echo "sabotaje desconocido"; exit 2 ;;
esac
find $E -name __pycache__ -prune -exec rm -rf {} +
cd $D/nuevo
set -a; . $D/ensayo.env; set +a
export AVICOLA_APP=$E
echo "--- pruebas (sabotaje: $S)"
$PY -m pytest -q -rfs -p no:cacheprovider pruebas/test_lectura_f29.py pruebas/test_lectura_f29_ensayo.py \
    pruebas/test_lectura_f27.py pruebas/test_lectura_f27_ensayo.py pruebas/test_igual_vale_nada.py 2>&1 \
    | grep -E "^FAILED|^SKIPPED|^ERROR|passed|failed|error|skipped" | cut -c1-260 | tail -20
