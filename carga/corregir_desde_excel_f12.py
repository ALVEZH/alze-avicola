"""
F12 — corrige desde el Excel de Control de Producción el TOTAL de las casetas que la lectura
dejó mal (13-nov-2026): TOTAL ilegible («?»), TOTAL vacío con columnas mal sumadas, o cajas
mal leídas (diferencia de 360 piezas o más contra el Excel).

Entrada: un CSV con las columnas
  reporte_id, fila, caseta, clase, total_cajas_antes, total_restos_antes, piezas_app,
  piezas_excel, total_cajas_nuevo, total_restos_nuevo
(lo produce el careo de _AGENT/herramientas/carear_excel.py y su clasificación).

Qué hace, por renglón: UPDATE alze.raw_produccion SET total_cajas, total_restos; un renglón
en alze.correccion por celda cambiada (origen 'excel_control_produccion', con el valor
anterior); al final vuelve a normalizar y validar cada hoja tocada. Sólo toca hojas que no
estén validadas (firmadas).

Reversa (--reversa): devuelve cada celda a su valor_anterior usando alze.correccion con ese
origen, borra esos renglones de correccion, y reprocesa.

uso (en la VM):
  cd /opt/avicola/app && sudo -u avicola /opt/avicola/venv/bin/python /opt/avicola/carga/corregir_desde_excel_f12.py /opt/avicola/carga/correcciones_excel.csv [--reversa] [--ensayo]
"""
import csv
import sys
from collections import Counter

sys.path.insert(0, "/opt/avicola/app")
import psycopg  # noqa: E402
from psycopg.rows import dict_row  # noqa: E402

import interprete  # noqa: E402
from validador import DSN  # noqa: E402

ORIGEN = "excel_control_produccion"
MOTIVO = ("Careo contra PRODUCCION GENERAL AVES (Excel de Control de Producción, datos al 10-nov-2026): "
          "la lectura dejó el TOTAL ilegible, vacío o con las cajas mal; se toma el dato del Excel")


def corregir(cx, ruta, ensayo):
    res, tocadas = Counter(), set()
    for r in csv.DictReader(open(ruta, encoding="utf-8")):
        rep, fila = r["reporte_id"], int(r["fila"])
        estado = cx.execute("SELECT estado FROM alze.reporte WHERE reporte_id=%s", (rep,)).fetchone()
        if not estado:
            res["hoja_no_existe"] += 1
            continue
        if estado["estado"] == "validado":
            res["hoja_firmada_no_se_toca"] += 1
            continue
        actual = cx.execute("SELECT total_cajas, total_restos FROM alze.raw_produccion "
                            "WHERE reporte_id=%s AND fila=%s", (rep, fila)).fetchone()
        if not actual:
            res["renglon_no_existe"] += 1
            continue
        cambios = 0
        for campo, nuevo in (("total_cajas", r["total_cajas_nuevo"]), ("total_restos", r["total_restos_nuevo"])):
            if (actual[campo] or "") == nuevo:
                continue
            if not ensayo:
                cx.execute(f"UPDATE alze.raw_produccion SET {campo}=%s WHERE reporte_id=%s AND fila=%s",
                           (nuevo, rep, fila))
                cx.execute("""INSERT INTO alze.correccion
                    (tabla,llave,campo,valor_anterior,valor_nuevo,motivo,origen,corregido_por)
                    VALUES ('alze.raw_produccion',%s,%s,%s,%s,%s,%s,'agente')""",
                           (f"{rep}|{fila}", campo, actual[campo], nuevo,
                            f"{MOTIVO} · {r['clase']} · Excel {r['piezas_excel']} piezas, lectura {r['piezas_app']}",
                            ORIGEN))
            cambios += 1
        res["celdas_corregidas" if not ensayo else "celdas_que_se_corregirian"] += cambios
        if cambios:
            tocadas.add(rep)
    return res, tocadas


def revertir(cx):
    res, tocadas = Counter(), set()
    for c in cx.execute("SELECT * FROM alze.correccion WHERE origen=%s ORDER BY correccion_id DESC",
                        (ORIGEN,)).fetchall():
        rep, fila = c["llave"].split("|")
        cx.execute(f"UPDATE alze.raw_produccion SET {c['campo']}=%s WHERE reporte_id=%s AND fila=%s",
                   (c["valor_anterior"], rep, int(fila)))
        cx.execute("DELETE FROM alze.correccion WHERE correccion_id=%s", (c["correccion_id"],))
        res["celdas_devueltas"] += 1
        tocadas.add(rep)
    return res, tocadas


if __name__ == "__main__":
    ruta = next((a for a in sys.argv[1:] if not a.startswith("--")), None)
    reversa, ensayo = "--reversa" in sys.argv, "--ensayo" in sys.argv
    with psycopg.connect(DSN, row_factory=dict_row) as cx:
        res, tocadas = revertir(cx) if reversa else corregir(cx, ruta, ensayo)
        if ensayo:
            cx.rollback()
        else:
            cx.commit()
    print("resultado:", dict(res), "| hojas tocadas:", len(tocadas))
    if ensayo:
        sys.exit(0)
    errores = 0
    for rep in sorted(tocadas):
        e = interprete.reprocesar(rep)
        if e:
            errores += 1
            print("  falló", rep, e)
    print(f"reprocesadas {len(tocadas)} hojas, {errores} con error")
