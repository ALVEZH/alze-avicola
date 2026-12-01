"""
Pruebas del A6 — importador.
Lo que se prueba de verdad: que la SIMULACION no escriba nada, que un archivo
con errores no se aplique a medias, y que la curva Hy-Line (P-03) se pueda
cargar completa de un solo archivo.
"""
import io

import httpx
import pytest

from test_bloque_a import BASE, db, entrar, usuarios_de_prueba  # noqa: F401


def subir(cliente, clave, texto, nombre="prueba.csv", modo="simulacion"):
    return cliente.post(f"/catalogos/{clave}/importar",
                        files={"archivo": (nombre, io.BytesIO(texto.encode("utf-8")), "text/csv")},
                        data={"modo": modo}, follow_redirects=False)


def id_de(html):
    """Saca el importacion_id del formulario de aplicar."""
    marca = 'name="importacion_id" value="'
    if marca not in html:
        return None
    return html.split(marca)[1].split('"')[0]


def aplicar(cliente, clave, imp_id):
    return cliente.post(f"/catalogos/{clave}/importar",
                        data={"modo": "aplicar", "importacion_id": imp_id},
                        follow_redirects=False)


# ------------------------------------------------------------- disponibilidad
def test_pantalla_de_importar_abre():
    c, _ = entrar("pr_oper")
    r = c.get("/catalogos/razas/importar", follow_redirects=False)
    assert r.status_code == 200
    assert "Simular" in r.text


def test_consulta_no_puede_importar():
    c, _ = entrar("pr_cons")
    assert c.get("/catalogos/razas/importar", follow_redirects=False).status_code == 403
    assert subir(c, "razas", "raza,nombre\nx,y\n").status_code == 403


# ------------------------------------------------- la simulacion no escribe
def test_la_simulacion_no_escribe_nada():
    c, _ = entrar("pr_oper")
    with db() as cx:
        cx.execute("DELETE FROM alze.estandar WHERE raza='hyline_w80' AND semana IN (101,102)")
    csv = ("raza,semana,pct_postura,consumo_g_ave_dia\n"
           "hyline_w80,101,61.1,105.0\n"
           "hyline_w80,102,60.2,104.8\n")
    r = subir(c, "estandares", csv)
    assert r.status_code == 200
    assert "Insertaria" in r.text
    with db() as cx:
        n = cx.execute("SELECT count(*) FROM alze.estandar WHERE semana IN (101,102)").fetchone()[0]
    assert n == 0, "La simulacion escribio en la base"


def test_aplicar_si_escribe():
    c, _ = entrar("pr_oper")
    with db() as cx:
        cx.execute("DELETE FROM alze.estandar WHERE raza='hyline_w80' AND semana IN (101,102)")
    csv = ("raza,semana,pct_postura,consumo_g_ave_dia\n"
           "hyline_w80,101,61.1,105.0\n"
           "hyline_w80,102,60.2,104.8\n")
    r = subir(c, "estandares", csv)
    imp = id_de(r.text)
    assert imp, "No se ofrecio el boton de aplicar"
    r2 = aplicar(c, "estandares", imp)
    assert r2.status_code == 200
    with db() as cx:
        filas = cx.execute("SELECT semana, pct_postura FROM alze.estandar "
                           "WHERE raza='hyline_w80' AND semana IN (101,102) ORDER BY semana").fetchall()
        cx.execute("DELETE FROM alze.estandar WHERE raza='hyline_w80' AND semana IN (101,102)")
    assert len(filas) == 2 and float(filas[0][1]) == 61.1


# ------------------------------------------- un archivo con errores no aplica
def test_archivo_con_errores_no_aplica_a_medias():
    c, _ = entrar("pr_oper")
    with db() as cx:
        cx.execute("DELETE FROM alze.estandar WHERE raza='hyline_w80' AND semana IN (103,104)")
    csv = ("raza,semana,pct_postura\n"
           "hyline_w80,103,59.0\n"
           "raza_que_no_existe,104,58.0\n")     # <- renglon malo
    r = subir(c, "estandares", csv)
    assert "Rechazadas" in r.text
    assert id_de(r.text) is None, "Se ofrecio aplicar un archivo con errores"
    with db() as cx:
        n = cx.execute("SELECT count(*) FROM alze.estandar WHERE semana IN (103,104)").fetchone()[0]
    assert n == 0, "Se aplico parcialmente un archivo con errores"


def test_el_motivo_del_rechazo_se_explica():
    c, _ = entrar("pr_oper")
    r = subir(c, "estandares", "raza,semana,pct_postura\nno_existe,50,10\n")
    assert "rechaza" in r.text
    assert "estandar_raza_fkey" in r.text or "llave" in r.text.lower() or "foreign" in r.text.lower()


def test_llave_faltante_se_rechaza_con_mensaje():
    c, _ = entrar("pr_oper")
    r = subir(c, "estandares", "raza,pct_postura\nhyline_w80,50\n")
    assert "Rechazadas" in r.text
    assert "semana" in r.text


# ---------------------------------------------------------- actualizar vs crear
def test_si_la_llave_existe_actualiza():
    c, _ = entrar("pr_oper")
    with db() as cx:
        cx.execute("DELETE FROM alze.estandar WHERE raza='hyline_w80' AND semana=105")
        cx.execute("INSERT INTO alze.estandar (raza,semana,pct_postura) VALUES ('hyline_w80',105,10)")
    r = subir(c, "estandares", "raza,semana,pct_postura\nhyline_w80,105,88.8\n")
    imp = id_de(r.text)
    assert "Actualizaria" in r.text
    aplicar(c, "estandares", imp)
    with db() as cx:
        v = cx.execute("SELECT pct_postura FROM alze.estandar "
                       "WHERE raza='hyline_w80' AND semana=105").fetchone()[0]
        cx.execute("DELETE FROM alze.estandar WHERE raza='hyline_w80' AND semana=105")
    assert float(v) == 88.8


def test_sin_cambios_no_cuenta_como_actualizacion():
    c, _ = entrar("pr_oper")
    r = subir(c, "razas", "raza,nombre,color_huevo\nhyline_w80,Hy-Line W-80,blanco\n")
    assert "Sin cambio" in r.text


# ---------------------------------------------------------------- formatos
def test_columnas_desconocidas_se_ignoran_y_se_avisa():
    c, _ = entrar("pr_oper")
    r = subir(c, "razas", "raza,nombre,color_huevo,columna_inventada\n"
                          "hyline_w80,Hy-Line W-80,blanco,basura\n")
    assert "columna_inventada" in r.text


def test_separador_punto_y_coma():
    c, _ = entrar("pr_oper")
    r = subir(c, "razas", "raza;nombre;color_huevo\nhyline_w80;Hy-Line W-80;blanco\n")
    assert r.status_code == 200
    assert "Rechazadas" in r.text and ">0<" in r.text.replace(" ", "")


def test_archivo_vacio_da_mensaje():
    c, _ = entrar("pr_oper")
    r = subir(c, "razas", "raza,nombre\n")
    assert r.status_code == 400
    assert "renglones" in r.text.lower()


def test_formato_no_soportado():
    c, _ = entrar("pr_oper")
    r = subir(c, "razas", "cualquier cosa", nombre="archivo.pdf")
    assert r.status_code == 400
    assert "soportado" in r.text.lower()


def test_excel_se_lee():
    from openpyxl import Workbook
    c, _ = entrar("pr_oper")
    wb = Workbook(); hoja = wb.active
    hoja.append(["raza", "semana", "pct_postura"])
    hoja.append(["hyline_w80", 106, 77.7])
    buf = io.BytesIO(); wb.save(buf); buf.seek(0)
    r = c.post("/catalogos/estandares/importar",
               files={"archivo": ("curva.xlsx", buf,
                      "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
               data={"modo": "simulacion"}, follow_redirects=False)
    assert r.status_code == 200
    assert "Insertaria" in r.text
    with db() as cx:
        n = cx.execute("SELECT count(*) FROM alze.estandar WHERE semana=106").fetchone()[0]
    assert n == 0


# -------------------------------------------------- P-03: la curva completa
def test_p03_curva_completa_en_un_archivo():
    """
    El caso real: cargar la curva Hy-Line W-80 de semana 18 a 100.

    Desde el 30-nov-2026 la curva real de Hy-Line ya está en alze.estandar (F17). Esta prueba la
    pisaba —la importación ACTUALIZA las semanas que existen y les pone su fuente— y después la
    borraba por esa fuente: corrida en producción, se llevaba las 82 semanas de verdad. Ahora
    guarda lo que había y lo devuelve al terminar, pase lo que pase.
    """
    c, _ = entrar("pr_oper")
    with db() as cx:
        cur = cx.execute("SELECT * FROM alze.estandar WHERE raza='hyline_w80' AND semana BETWEEN 18 AND 100")
        columnas = [d.name for d in cur.description]
        respaldo = cur.fetchall()
        cx.execute("DELETE FROM alze.estandar WHERE raza='hyline_w80' AND semana BETWEEN 18 AND 100")
    try:
        _curva_completa(c)
    finally:
        with db() as cx:
            cx.execute("DELETE FROM alze.estandar WHERE raza='hyline_w80' AND semana BETWEEN 18 AND 100")
            for fila in respaldo:
                cx.execute(f"INSERT INTO alze.estandar ({','.join(columnas)}) "
                           f"VALUES ({','.join(['%s'] * len(columnas))})", fila)
            n = cx.execute("SELECT count(*) FROM alze.estandar WHERE raza='hyline_w80' "
                           "AND semana BETWEEN 18 AND 100").fetchone()[0]
        assert n == len(respaldo), f"La curva real no quedó como estaba: {n} contra {len(respaldo)}"


def _curva_completa(c):
    lineas = ["raza,semana,pct_postura,consumo_g_ave_dia,fuente"]
    for sem in range(18, 101):
        # el CHECK de la tabla exige 0..100: la curva se topa en 96
        pct = round(min(96.0, max(30.0, 95.0 - (sem - 30) * 0.55)), 2)
        lineas.append(f"hyline_w80,{sem},{pct},106.5,carga masiva de prueba")
    r = subir(c, "estandares", "\n".join(lineas) + "\n", nombre="hyline_w80.csv")
    assert "Rechazadas" in r.text
    imp = id_de(r.text)
    assert imp, "La curva completa deberia poder aplicarse"
    aplicar(c, "estandares", imp)
    with db() as cx:
        n = cx.execute("SELECT count(*) FROM alze.estandar "
                       "WHERE raza='hyline_w80' AND fuente='carga masiva de prueba'").fetchone()[0]
        cx.execute("DELETE FROM alze.estandar WHERE fuente='carga masiva de prueba'")
    assert n == 83, f"Se esperaban 83 semanas, se cargaron {n}"


# ---------------------------------------------------------------- bitacora
def test_toda_importacion_queda_registrada():
    c, _ = entrar("pr_oper")
    with db() as cx:
        antes = cx.execute("SELECT count(*) FROM app.importacion").fetchone()[0]
    subir(c, "razas", "raza,nombre,color_huevo\nhyline_w80,Hy-Line W-80,blanco\n")
    with db() as cx:
        despues = cx.execute("SELECT count(*) FROM app.importacion").fetchone()[0]
        ultima = cx.execute("SELECT modo, tabla, usuario_id FROM app.importacion "
                            "ORDER BY importacion_id DESC LIMIT 1").fetchone()
    assert despues == antes + 1
    assert ultima[0] == "simulacion" and ultima[1] == "alze.dim_raza" and ultima[2] is not None


def test_aplicar_sin_simulacion_previa_falla():
    c, _ = entrar("pr_oper")
    r = c.post("/catalogos/estandares/importar",
               data={"modo": "aplicar", "importacion_id": "999999"}, follow_redirects=False)
    assert r.status_code == 400
    assert "simulación previa" in r.text or "simulacion previa" in r.text
