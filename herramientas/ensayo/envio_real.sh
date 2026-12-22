#!/bin/bash
# Prueba de envío REAL de la fase 5: los dos resúmenes, a UN número de prueba, desde la copia de ensayo con el bot de
# verdad (NEUTRALIZAR=no). Producción no se toca: ni la base, ni la simulación, ni sus alertas.
#   DESTINO=52122xxxxxxxx envio_real.sh      (el número no vive en git: el repositorio es público)
# Al terminar: limpiar_ensayo.sh CARPETA, para que no quede un ensayo con el bot real.
set -euo pipefail
DESTINO=${DESTINO:?falta DESTINO=numero de prueba}
D=/root/avicola-cambio-20261222-f25; E=/opt/avicola-ensayo/app; PY=/opt/avicola/venv/bin/python
NEUTRALIZAR=no $D/preparar_ensayo.sh $D nuevo | grep -v '^superpuesto'
cd /tmp
sudo -u postgres psql -d dbavicola_ensayo -X -v ON_ERROR_STOP=1 -f - < $D/nuevo/esquema/sql_f25.sql > /dev/null
sudo -u postgres psql -d dbavicola_ensayo -qX -c "UPDATE app.alerta SET activa=false;
  UPDATE app.alerta SET activa=true, hora=NULL, destinos='$DESTINO', destino=NULL
   WHERE alerta_id IN ('resumen_cotejo','resumen_direccion');
  UPDATE app.configuracion SET valor='false' WHERE clave='alertas.solo_simular';"
set -a; . $D/ensayo.env; set +a
AVICOLA_APP=$E $PY - <<'PY'
import json, os, sys
sys.path.insert(0, os.environ["AVICOLA_APP"])
import alertas
with alertas._cx() as cx:
    k = alertas.contexto(cx)
    print("silencio:", k["silencio"], "· simulando:", k["solo_simular"], "· hora:", k["ahora"].strftime("%H:%M"))
    previas = {a: alertas.vista_previa(a)["decisiones"] for a in ("resumen_cotejo", "resumen_direccion")}
for a, ds in previas.items():
    for d in ds:
        print("VISTA PREVIA", a, d["accion"], d["mandar_a"], len(d["mensaje"]), "caracteres")
r = alertas.revisar()
print(json.dumps({x: r[x] for x in ("evaluadas", "disparadas", "enviadas", "fallidas", "simuladas", "en_silencio")}))
with alertas._cx() as cx:
    for f in cx.execute("""SELECT alerta_id, destino, simulada, entregada, left(respuesta, 230) r, mensaje
                           FROM app.alerta_enviada ORDER BY envio_id""").fetchall():
        igual = f["mensaje"] == next(d["mensaje"] for d in previas[f["alerta_id"]])
        print("ENVIADA", f["alerta_id"], f["destino"], "simulada" if f["simulada"] else "real",
              "entregada" if f["entregada"] else "NO entregada", "· mismo texto que la vista previa:", igual)
        print("   acuse:", f["r"])
PY
