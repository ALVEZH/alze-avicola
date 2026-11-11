"""
F11 — migración de datos (11-nov-2026): las celdas que ya estaban en duda pasan a «?».

Hasta F10 el intérprete dejaba en null tanto la celda vacía como la que no pudo leer.
Desde F11 null es «vacío = cero» y «?» es «ilegible». Las hojas ya leídas no
distinguen las dos cosas, pero sí sabemos cuáles celdas quedaron en duda: cada una
tiene su R5 en alze.validacion («Las dos lecturas no coincidieron en «campo»»).

Qué hace, sólo sobre hojas NO validadas:
  1. R5 de es_silo / tinta cuyos dos valores son equivalentes (vacío = no, vacío =
     negra) → se marca resuelta por «sistema», con nota «F11».
  2. R5 de cualquier otro campo con la celda hoy en null → la celda pasa a «?» y el
     mensaje dice «se marcó ilegible («?»)».
  3. Se vuelve a normalizar y validar cada hoja tocada (y todas las no validadas, para
     que «vacío = cero» recalcule V2 y R4 en todas).

Reversa (--reversa): las celdas que este guion puso en «?» vuelven a null (se
reconocen por el mensaje de su R5) y las R5 resueltas con nota «F11» se reabren.
Después se vuelve a normalizar y validar.

Se corre en la VM, con el entorno de la aplicación:
  cd /opt/avicola/app && sudo -u avicola /opt/avicola/venv/bin/python /opt/avicola/carga/migrar_ilegibles_f11.py [--reversa] [--solo-contar]
"""
import re
import sys
from collections import Counter

sys.path.insert(0, "/opt/avicola/app")
import psycopg  # noqa: E402
from psycopg.rows import dict_row  # noqa: E402

import interprete  # noqa: E402
from interprete import EQUIVALENTES, ILEGIBLE, MAPA_BLOQUE, NO_SON_DATO, _llave_renglon, _valor_para_comparar  # noqa: E402
from validador import DSN  # noqa: E402

MARCA = "se marcó ilegible («?»)"
NOTA_F11 = "F11: las dos lecturas decían lo mismo (vacío equivale a «no» / «negra»)"
RE_ENT = re.compile(r"^(\w+) · renglón (.+)$")
RE_CAMPO = re.compile(r"«([^»]+)»")


def conteo(cx):
    return {(r["regla"], r["nivel"]): r["n"] for r in cx.execute("""
        SELECT v.regla, v.nivel, count(*) n FROM alze.validacion v
        JOIN alze.reporte r ON r.reporte_id=v.reporte_id
        WHERE r.estado<>'validado' AND NOT v.resuelta GROUP BY 1,2""").fetchall()}


def imprimir(titulo, c):
    print(f"--- {titulo}: {sum(c.values())} abiertas")
    for (regla, nivel), n in sorted(c.items(), key=lambda x: -x[1])[:12]:
        print(f"   {n:6}  {regla:4} {nivel}")


def renglones_con_llave(cx, tabla, col_etiqueta, llave, reporte_id):
    """
    Los renglones crudos con la misma llave que usó _con_llave al comparar las dos
    lecturas: la etiqueta normalizada y, si se repite (o no hay etiqueta), «#n».
    Las R5 guardan esa llave en «renglón …», y los renglones se escribieron en ese
    mismo orden, así que la numeración coincide.
    """
    salida, vistas = [], {}
    for f in cx.execute(f"SELECT fila, {col_etiqueta} e FROM {tabla} WHERE reporte_id=%s ORDER BY fila",
                        (reporte_id,)).fetchall():
        k = _llave_renglon(f["e"], llave)
        vistas[k] = vistas.get(k, 0) + 1
        salida.append({"fila": f["fila"], "k": f"{k}#{vistas[k]}" if vistas[k] > 1 else str(k)})
    return salida


def migrar(cx):
    r5 = cx.execute("""SELECT v.* FROM alze.validacion v JOIN alze.reporte r ON r.reporte_id=v.reporte_id
                       WHERE v.regla='R5' AND NOT v.resuelta AND r.estado<>'validado'""").fetchall()
    res = Counter()
    tocadas = set()
    for v in r5:
        m = RE_ENT.match(v["entidad"] or "")
        mc = RE_CAMPO.search(v["mensaje"] or "")
        if not m or not mc:
            res["sin_forma"] += 1
            continue
        bloque, fila, campo = m.group(1), m.group(2), mc.group(1)
        if campo == "(renglón completo)":
            res["renglon_completo"] += 1
            continue
        a, b = v["valor_esperado"], v["valor_hallado"]
        a = None if a in (None, "None") else a
        b = None if b in (None, "None") else b
        if campo in NO_SON_DATO:
            if _valor_para_comparar(a, campo) == _valor_para_comparar(b, campo):
                cx.execute("""UPDATE alze.validacion SET resuelta=true, resuelta_en=now(),
                              resuelta_por='sistema', nota_resolucion=%s WHERE validacion_id=%s""",
                           (NOTA_F11, v["validacion_id"]))
                res["equivalentes_resueltas"] += 1
            else:
                res["no_son_dato_reales"] += 1
            continue
        if bloque not in MAPA_BLOQUE:
            res["bloque_desconocido"] += 1
            continue
        tabla, col_etiqueta, llave = MAPA_BLOQUE[bloque]
        destino = [f for f in renglones_con_llave(cx, tabla, col_etiqueta, llave, v["reporte_id"])
                   if f["k"] == fila]
        if len(destino) != 1:
            res["renglon_no_hallado"] += 1
            continue
        cols = {r["column_name"] for r in cx.execute(
            "SELECT column_name FROM information_schema.columns WHERE table_schema='alze' AND table_name=%s",
            (tabla.split(".")[1],)).fetchall()}
        if campo not in cols:
            res["campo_no_existe"] += 1
            continue
        actual = cx.execute(f"SELECT {campo} v FROM {tabla} WHERE reporte_id=%s AND fila=%s",
                            (v["reporte_id"], destino[0]["fila"])).fetchone()["v"]
        if actual is None:
            cx.execute(f"UPDATE {tabla} SET {campo}=%s WHERE reporte_id=%s AND fila=%s",
                       (ILEGIBLE, v["reporte_id"], destino[0]["fila"]))
            cx.execute("UPDATE alze.validacion SET mensaje=%s WHERE validacion_id=%s",
                       (f"Las dos lecturas no coincidieron en «{campo}»: {MARCA}", v["validacion_id"]))
            tocadas.add(v["reporte_id"])
            res["celdas_a_ilegible"] += 1
        else:
            res["ya_corregida_a_mano"] += 1
    return res, tocadas


def revertir(cx):
    res = Counter()
    n = cx.execute("""UPDATE alze.validacion SET resuelta=false, resuelta_en=NULL, resuelta_por=NULL,
                      nota_resolucion=NULL WHERE regla='R5' AND nota_resolucion=%s""", (NOTA_F11,)).rowcount
    res["r5_reabiertas"] = n
    for v in cx.execute("SELECT * FROM alze.validacion WHERE regla='R5' AND mensaje LIKE %s",
                        (f"%{MARCA}",)).fetchall():
        m, mc = RE_ENT.match(v["entidad"] or ""), RE_CAMPO.search(v["mensaje"] or "")
        if not m or not mc or m.group(1) not in MAPA_BLOQUE:
            continue
        tabla, col_etiqueta, llave = MAPA_BLOQUE[m.group(1)]
        campo = mc.group(1)
        for f in renglones_con_llave(cx, tabla, col_etiqueta, llave, v["reporte_id"]):
            if f["k"] == m.group(2):
                cx.execute(f"UPDATE {tabla} SET {campo}=NULL WHERE reporte_id=%s AND fila=%s AND {campo}=%s",
                           (v["reporte_id"], f["fila"], ILEGIBLE))
        cx.execute("UPDATE alze.validacion SET mensaje=%s WHERE validacion_id=%s",
                   (f"Las dos lecturas no coincidieron en «{campo}»: se dejó en null", v["validacion_id"]))
        res["celdas_a_null"] += 1
    return res


if __name__ == "__main__":
    reversa = "--reversa" in sys.argv
    solo_contar = "--solo-contar" in sys.argv
    with psycopg.connect(DSN, row_factory=dict_row) as cx:
        antes = conteo(cx)
        imprimir("antes", antes)
        if solo_contar:
            sys.exit(0)
        res = revertir(cx) if reversa else migrar(cx)[0]
        cx.commit()
        print("resultado:", dict(res))
        pendientes = [r["reporte_id"] for r in cx.execute(
            "SELECT reporte_id FROM alze.reporte WHERE estado<>'validado' ORDER BY fecha").fetchall()]
    errores = 0
    for rid in pendientes:
        e = interprete.reprocesar(rid)
        if e:
            errores += 1
            print("  falló", rid, e)
    print(f"reprocesadas {len(pendientes)} hojas, {errores} con error")
    with psycopg.connect(DSN, row_factory=dict_row) as cx:
        imprimir("después", conteo(cx))
