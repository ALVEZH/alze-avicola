#!/bin/bash
# Ensayo de F31 (al releer, las dudas R5 abiertas son las de la lectura nueva) y de sql_f31 (retira las que sobran).
# Copia fresca de producción + candidato. Mide antes, corre sql_f31 dos veces y comprueba:
#   · lo retirado = lo que sobraba antes · la segunda corrida no retira nada · ya no sobra ninguna
#   · las R5 resueltas y las marcas de la hoja firmada no cambian
# Luego las pruebas de F31 y la regresión de F30.
#   correr_f31.sh CARPETA [sabotaje]
#   sabotaje: ninguno | sin_borrar | borra_resueltas | borra_otras_reglas | sql_borra_de_mas | sql_borra_resueltas
# Cada sabotaje rompe una protección a propósito; el ensayo tiene que salir en rojo con un mensaje que diga cuál.
set -uo pipefail
D=${1:?carpeta del cambio}; S=${2:-ninguno}; E=/opt/avicola-ensayo/app
PY=/opt/avicola/venv/bin/python; ROJO=0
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
q() { sudo -u postgres psql -d dbavicola_ensayo -XAtqc "$1"; }
SOBRAN="WITH ultima AS (SELECT DISTINCT ON (reporte_id) reporte_id, discrepancias FROM alze.interpretacion
          ORDER BY reporte_id, corrida_en DESC NULLS LAST, interpretacion_id DESC),
        abiertas AS (SELECT v.validacion_id, row_number() OVER (PARTITION BY v.reporte_id ORDER BY v.validacion_id DESC) n,
          u.discrepancias FROM alze.validacion v JOIN ultima u USING (reporte_id) JOIN alze.reporte r USING (reporte_id)
          WHERE v.regla='R5' AND NOT v.resuelta AND r.estado <> 'validado')
        SELECT count(*) FROM abiertas WHERE n > discrepancias"
ABIERTAS="SELECT count(*) FROM alze.validacion WHERE regla='R5' AND NOT resuelta"
RESUELTAS="SELECT count(*) FROM alze.validacion WHERE regla='R5' AND resuelta"
FIRMADAS="SELECT coalesce(md5(string_agg(v::text, '|' ORDER BY v.validacion_id)), 'ninguna') FROM alze.validacion v
          JOIN alze.reporte r USING (reporte_id) WHERE r.estado='validado'"
SQL=$D/nuevo/esquema/sql_f31.sql
case $S in
  sql_borra_de_mas) cp $SQL /tmp/sql_f31_sab.sql; SQL=/tmp/sql_f31_sab.sql
     sab $SQL 'SELECT validacion_id FROM abiertas WHERE n > discrepancias)' 'SELECT validacion_id FROM abiertas WHERE n >= discrepancias)' ;;
  sql_borra_resueltas) cp $SQL /tmp/sql_f31_sab.sql; SQL=/tmp/sql_f31_sab.sql
     sab $SQL "WHERE v.regla = 'R5' AND NOT v.resuelta AND r.estado <> 'validado')" "WHERE v.regla = 'R5' AND r.estado <> 'validado')" ;;
esac
# Caso plantado: una R5 RESUELTA en una hoja sin firmar a la que no le sobra ninguna. Con los datos reales no hay hoja
# que junte resueltas y sobrantes, y sin este caso un sql_f31 que contara las resueltas pasaba en verde (visto el 30-dic).
q "WITH ultima AS (SELECT DISTINCT ON (reporte_id) reporte_id, discrepancias FROM alze.interpretacion
     ORDER BY reporte_id, corrida_en DESC NULLS LAST, interpretacion_id DESC),
   c AS (SELECT reporte_id, count(*) n FROM alze.validacion WHERE regla='R5' AND NOT resuelta GROUP BY 1)
   INSERT INTO alze.validacion (reporte_id, regla, nivel, entidad, mensaje, resuelta)
   SELECT u.reporte_id, 'R5', 'warn', 'PRUEBA-F31', 'R5 resuelta plantada por el ensayo', TRUE
     FROM ultima u JOIN c USING (reporte_id) JOIN alze.reporte r USING (reporte_id)
    WHERE r.estado <> 'validado' AND c.n = u.discrepancias AND u.discrepancias > 0
    ORDER BY u.reporte_id LIMIT 1" >/dev/null
echo "--- plantada: $(q "SELECT count(*) || ' R5 resuelta en ' || min(reporte_id) FROM alze.validacion WHERE entidad='PRUEBA-F31'")"
s0=$(q "$SOBRAN"); a0=$(q "$ABIERTAS"); r0=$(q "$RESUELTAS"); f0=$(q "$FIRMADAS")
echo "--- antes: R5 que sobran $s0 · abiertas $a0 · resueltas $r0 · marcas de firmadas $f0"
echo "--- sql_f31, 1.a corrida"; sudo -u postgres psql -d dbavicola_ensayo -X -v ON_ERROR_STOP=1 -f - < $SQL 2>&1 | tr '\n' ' '; echo
t1=$(q "SELECT count(*) FROM alze.validacion_r5_retirada_f31")
echo "--- sql_f31, 2.a corrida"; sudo -u postgres psql -d dbavicola_ensayo -X -v ON_ERROR_STOP=1 -f - < $SQL 2>&1 | tr '\n' ' '; echo
t2=$(q "SELECT count(*) FROM alze.validacion_r5_retirada_f31")
s1=$(q "$SOBRAN"); a1=$(q "$ABIERTAS"); r1=$(q "$RESUELTAS"); f1=$(q "$FIRMADAS")
echo "--- después: retiradas $t1 (2.a corrida: $t2) · sobran $s1 · abiertas $a1 · resueltas $r1 · marcas de firmadas $f1"
[ "$t1" = "$s0" ] || { echo "ROJO: se retiraron $t1 y sobraban $s0"; ROJO=1; }
[ "$t2" = "$t1" ] || { echo "ROJO: la segunda corrida retiró $((t2 - t1)) más (no es idempotente)"; ROJO=1; }
[ "$s1" = 0 ] || { echo "ROJO: después siguen sobrando $s1"; ROJO=1; }
[ "$a1" = "$((a0 - s0))" ] || { echo "ROJO: abiertas $a1 y se esperaban $((a0 - s0))"; ROJO=1; }
[ "$r1" = "$r0" ] || { echo "ROJO: las R5 resueltas cambiaron $r0 → $r1"; ROJO=1; }
[ "$f1" = "$f0" ] || { echo "ROJO: cambiaron las marcas de una hoja firmada"; ROJO=1; }
case $S in
  ninguno|sql_borra_de_mas|sql_borra_resueltas) ;;
  sin_borrar) sab $E/interprete.py "    cx.execute(\"DELETE FROM alze.validacion WHERE reporte_id=%s AND regla='R5' AND NOT resuelta\", (reporte_id,))" "    pass" ;;
  borra_resueltas) sab $E/interprete.py "WHERE reporte_id=%s AND regla='R5' AND NOT resuelta\", (reporte_id,))" "WHERE reporte_id=%s AND regla='R5'\", (reporte_id,))" ;;
  borra_otras_reglas) sab $E/interprete.py "WHERE reporte_id=%s AND regla='R5' AND NOT resuelta\", (reporte_id,))" "WHERE reporte_id=%s AND NOT resuelta\", (reporte_id,))" ;;
  *) echo "sabotaje desconocido"; exit 2 ;;
esac
find $E -name __pycache__ -prune -exec rm -rf {} +
cd $D/nuevo
set -a; . $D/ensayo.env; set +a
export AVICOLA_APP=$E
echo "--- pruebas (sabotaje: $S)"
$PY -m pytest -q -rfs -p no:cacheprovider pruebas/test_lectura_f31_ensayo.py pruebas/test_lectura_f30.py 2>&1 \
    | grep -E "^FAILED|^SKIPPED|^ERROR|passed|failed|error|skipped" | cut -c1-260 | tail -20
[ $ROJO = 0 ] && echo "comprobaciones de sql_f31: VERDE" || echo "comprobaciones de sql_f31: ROJO"
