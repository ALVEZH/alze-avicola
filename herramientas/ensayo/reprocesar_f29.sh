#!/bin/bash
# Ensayo de volver a normalizar y validar hojas NO firmadas con F29, sobre la copia que deja correr_f29.sh.
#   reprocesar_f29.sh [ARCHIVO_DE_HOJAS]   (sin archivo: todas las no firmadas; nunca toca dbavicola)
# Mide con el mismo verificador antes y después: casetas iguales al Excel de Control de Producción (lo guardado),
# renglones de producción que cambian, marcas abiertas por regla, correcciones y la hoja firmada 26-12-14-S01.
set -uo pipefail
D=/root/avicola-cambio-20261231-f29; E=/opt/avicola-ensayo/app; PY=/opt/avicola/venv/bin/python
HOJAS=${1:-}
set -a; . $D/ensayo.env; set +a
case "$AVICOLA_DB_DSN" in */dbavicola_ensayo) ;; *) echo "ALTO: el DSN no es el del ensayo"; exit 3 ;; esac
q() { sudo -u postgres psql -d dbavicola_ensayo -XAtqc "$1"; }
marcas() { q "SELECT string_agg(regla||'='||n, ' ' ORDER BY regla) FROM (SELECT regla, count(*) n FROM alze.validacion WHERE NOT resuelta AND nivel <> 'ok' GROUP BY 1) x"; }
cd /tmp
echo "--- antes";  $PY $D/medir_almacenado.py /root/lectura/verdad.csv --detalle $D/almacenado_antes.csv
q "DROP TABLE IF EXISTS public._fp_antes; CREATE TABLE public._fp_antes AS
   SELECT reporte_id, parvada_id, piezas_total, bueno_piezas, roto1_piezas, roto2_piezas, manchado_piezas,
          fragil1_piezas, fragil2_piezas, yema_piezas, b1_piezas, extra_piezas, pct_prod_calculado
   FROM alze.fact_produccion WHERE vigente"
echo "correcciones antes: $(q 'SELECT count(*) FROM alze.correccion')"
echo "marcas abiertas antes, por regla: $(marcas)"
echo "firmada 26-12-14-S01 antes: $(q "SELECT md5(string_agg(t::text, '|' ORDER BY t::text)) FROM alze.fact_produccion t WHERE reporte_id='26-12-14-S01'")"
if [ -n "$HOJAS" ]; then cp "$HOJAS" $D/a_reprocesar.txt
else q "SELECT reporte_id FROM alze.reporte WHERE estado <> 'validado' ORDER BY fecha, unidad_id" > $D/a_reprocesar.txt; fi
echo "hojas a reprocesar: $(wc -l < $D/a_reprocesar.txt)"
inicio=$(date +%s)
AVICOLA_APP=$E $PY - $D/a_reprocesar.txt <<'PY'
import os, sys
sys.path.insert(0, os.environ["AVICOLA_APP"])
import normalizador, validador
ids = [l.strip() for l in open(sys.argv[1]) if l.strip()]
res = normalizador.normalizar(ids)
errores = [r for r in res if r.get("error")]
omitidas = [r for r in res if r.get("omitido")]
validador.validar(ids)
print(f"normalizadas {len(res) - len(errores) - len(omitidas)} · con error {len(errores)} · omitidas {len(omitidas)}")
for r in errores[:5]:
    print("  error:", r["reporte_id"], str(r["error"])[:150])
PY
echo "tardó $(( $(date +%s) - inicio )) s"
echo "--- después"; $PY $D/medir_almacenado.py /root/lectura/verdad.csv --detalle $D/almacenado_despues.csv
echo "renglones de producción con otro total: $(q "SELECT count(*) FROM alze.fact_produccion f JOIN public._fp_antes a USING (reporte_id, parvada_id) WHERE f.vigente AND f.piezas_total IS DISTINCT FROM a.piezas_total")"
echo "renglones con otro desglose por tipo: $(q "SELECT count(*) FROM alze.fact_produccion f JOIN public._fp_antes a USING (reporte_id, parvada_id) WHERE f.vigente AND (f.bueno_piezas, f.roto1_piezas, f.roto2_piezas, f.manchado_piezas, f.fragil1_piezas, f.fragil2_piezas, f.yema_piezas, f.b1_piezas, f.extra_piezas) IS DISTINCT FROM (a.bueno_piezas, a.roto1_piezas, a.roto2_piezas, a.manchado_piezas, a.fragil1_piezas, a.fragil2_piezas, a.yema_piezas, a.b1_piezas, a.extra_piezas)")"
echo "piezas totales antes / después: $(q "SELECT sum(piezas_total) FROM public._fp_antes") / $(q "SELECT sum(piezas_total) FROM alze.fact_produccion WHERE vigente")"
echo "marcas V14 abiertas: $(q "SELECT count(*) FROM alze.validacion WHERE regla='V14' AND nivel <> 'ok' AND NOT resuelta") en $(q "SELECT count(DISTINCT reporte_id) FROM alze.validacion WHERE regla='V14' AND nivel <> 'ok' AND NOT resuelta") hojas"
echo "correcciones después: $(q 'SELECT count(*) FROM alze.correccion')"
echo "marcas abiertas después, por regla: $(marcas)"
echo "firmada 26-12-14-S01 después: $(q "SELECT md5(string_agg(t::text, '|' ORDER BY t::text)) FROM alze.fact_produccion t WHERE reporte_id='26-12-14-S01'")"
sudo -u postgres psql -d dbavicola_ensayo -XAq -F, -c "SELECT f.reporte_id, p.etiqueta_reporte, a.piezas_total AS antes,
    f.piezas_total AS despues, a.pct_prod_calculado AS pct_antes, f.pct_prod_calculado AS pct_despues
  FROM alze.fact_produccion f JOIN public._fp_antes a USING (reporte_id, parvada_id)
  JOIN alze.parvada p ON p.parvada_id = f.parvada_id
  WHERE f.vigente AND f.piezas_total IS DISTINCT FROM a.piezas_total ORDER BY 1, 2" > $D/totales_cambiados.csv
echo "totales cambiados: $D/totales_cambiados.csv ($(( $(wc -l < $D/totales_cambiados.csv) - 1 )) renglones)"
q "DROP TABLE public._fp_antes"
