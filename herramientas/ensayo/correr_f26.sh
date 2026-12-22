#!/bin/bash
# Ensayo de la fase 6 (recorrido guiado, manual y guía): copia fresca de producción + sql_f26 (dos veces) + candidato
# + pruebas de las fases 1 a 6.
#   correr_f26.sh [sabotaje]
#   sabotaje: ninguno | textos_fijos | html_crudo | version_fija | guia_vieja | regla_sin_color | consulta_edita
#             | vista_abierta | historia_abierta | tarea_abierta | permiso_vacio
set -uo pipefail
D=/root/avicola-cambio-20261222-f26; S=${1:-ninguno}; E=/opt/avicola-ensayo/app
PY=/opt/avicola/venv/bin/python
$D/preparar_ensayo.sh $D nuevo | grep -v '^superpuesto' || exit 3
cd /tmp
echo "--- sql_f26, 1.a corrida"; sudo -u postgres psql -d dbavicola_ensayo -X -v ON_ERROR_STOP=1 -f - < $D/nuevo/esquema/sql_f26.sql 2>&1 | tr '\n' ' '; echo
echo "--- sql_f26, 2.a corrida"; sudo -u postgres psql -d dbavicola_ensayo -X -v ON_ERROR_STOP=1 -f - < $D/nuevo/esquema/sql_f26.sql 2>&1 | tr '\n' ' '; echo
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
  textos_fijos) sab $E/main.py 'recorrido=_recorrido("cotejo"),' 'recorrido={"pasos": [{"orden": 1, "donde": "centro", "titulo": "Cómo se coteja una hoja", "texto": "fijo"}], "version": "000000000000", "solo": True},' ;;
  html_crudo) sab $E/plantillas/validacion.html "      dest.appendChild(document.createTextNode(t));" "      dest.insertAdjacentHTML('beforeend', t);" ;;
  version_fija) sab $E/main.py '.encode("utf-8")).hexdigest()[:12]' '.encode("utf-8")).hexdigest()[:0] + "000000000000"' ;;
  guia_vieja) sab $E/plantillas/guia.html '<li>Las casillas marcadas son las dudas, y su color dice de dónde vienen:' '<li>Las celdas con un punto son las dudas: rojo, un error o una celda ilegible; ámbar, un aviso. Su color:' ;;
  regla_sin_color) sab $E/plantillas/guia.html '{% if r.origen and marcas_cat.get(r.origen) %}' '{% if false %}' ;;
  consulta_edita) sab $E/main.py '"orden": "pantalla, orden", "permiso_ver": "validaciones.ver", "permiso_editar": "validaciones.editar",' '"orden": "pantalla, orden", "permiso_ver": "validaciones.ver", "permiso_editar": "validaciones.ver",' ;;
  vista_abierta) sab $E/main.py '    if vista and not _permite(u, uno(' '    if False and not _permite(u, uno(' ;;
  historia_abierta) sab $E/main.py '        if not _permite(u, e):' '        if False:' ;;
  tarea_abierta) sab $E/main.py '    if not _permite(u, t):' '    if False:' ;;
  permiso_vacio) sudo -u postgres psql -d dbavicola_ensayo -XAtqc "UPDATE app.alerta SET permiso=NULL; UPDATE app.tarea SET permiso=NULL" ; echo "SABOTAJE aplicado en la base" ;;
  *) echo "sabotaje desconocido"; exit 2 ;;
esac
if [ "$S" != ninguno ]; then
  find $E -name __pycache__ -prune -exec rm -rf {} +
  systemctl restart avicola-ensayo
  for i in $(seq 1 30); do curl -fsS -o /dev/null http://127.0.0.1:8079/salud 2>/dev/null && break; sleep 1; done
fi
cd $D/nuevo
set -a; . $D/ensayo.env; . $D/tokens.env; set +a
export AVICOLA_APP=$E AVICOLA_ENSAYO_BASE=http://127.0.0.1:8079
echo "--- pruebas (sabotaje: $S)"
if [ "$S" = ninguno ]; then
  $PY -m pytest -q -rfs -p no:cacheprovider pruebas/test_recorrido_ensayo.py pruebas/test_resumenes_ensayo.py \
      pruebas/test_patrones_reglas.py pruebas/test_patrones_ensayo.py pruebas/test_causas_y_candado.py \
      pruebas/test_colores_por_origen.py pruebas/test_candado_de_firma.py pruebas/test_bitacora_y_ciego.py \
      pruebas/test_vigilancia_ensayo.py 2>&1 | tail -30
else
  $PY -m pytest -q -rf -p no:cacheprovider pruebas/test_recorrido_ensayo.py pruebas/test_vigilancia_ensayo.py 2>&1 \
      | grep -E "^FAILED|passed|failed|error" | cut -c1-220 | tail -12
fi
