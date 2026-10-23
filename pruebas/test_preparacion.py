"""
Preparación de la foto.

Todo se prueba con imágenes sintéticas: no gasta plan y no depende de que
haya fotos reales en la máquina. Lo que se comprueba es lo que costó caro
descubrir — que el giro va en el sentido correcto y que nunca se pierde la
imagen si algo falla.
"""
import io
import os
import sys

import pytest

sys.path.insert(0, "/opt/avicola/app")

import preparacion  # noqa: E402


def hoja(ancho=1600, alto=1100, girada=False, margen=60):
    """
    Una 'hoja' sintética: papel claro sobre mesa oscura, con rayas que cruzan
    a lo ancho, como el formato de ALZE.
    """
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (ancho, alto), (40, 30, 25))          # la mesa
    d = ImageDraw.Draw(im)
    d.rectangle([margen, margen, ancho - margen, alto - margen], fill=(250, 249, 247))
    for y in range(margen + 40, alto - margen, 45):             # las rayas
        d.line([(margen + 20, y), (ancho - margen - 20, y)], fill=(20, 20, 20), width=3)
    if girada:
        im = im.rotate(-90, expand=True)                        # como llega del celular
    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=90)
    return buf.getvalue()


def archivo(tmp_path, datos, nombre="hoja.jpg"):
    ruta = tmp_path / nombre
    ruta.write_bytes(datos)
    return str(ruta)


# ============================================================== enderezar
def test_una_hoja_de_lado_se_endereza(tmp_path):
    """El problema real de las fotos del grupo: llegan giradas 90°."""
    ruta = archivo(tmp_path, hoja(girada=True))
    datos, notas = preparacion.preparar(ruta)
    assert notas["preparada"] is True
    ancho, alto = (int(v) for v in notas["final"].split("x"))
    assert ancho > alto, "La hoja quedó de lado: el formato es apaisado"
    assert "girada 90" in notas["pasos"][0]


def test_una_hoja_derecha_no_se_toca(tmp_path):
    ruta = archivo(tmp_path, hoja(girada=False))
    _, notas = preparacion.preparar(ruta)
    assert "ya venía apaisada" in notas["pasos"][0]


def test_el_giro_va_en_el_sentido_correcto(tmp_path):
    """
    Se verificó mirando el resultado contra fotos reales: la primera versión
    giraba al revés y dejaba la hoja de cabeza. Aquí se fija el sentido con
    una marca que solo puede quedar arriba si el giro es el bueno.
    """
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (1600, 1100), (250, 249, 247))
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, 1600, 120], fill=(10, 10, 10))       # franja negra ARRIBA
    for y in range(200, 1100, 45):
        d.line([(40, y), (1560, y)], fill=(20, 20, 20), width=3)
    girada = im.rotate(-90, expand=True)                     # como la manda el celular

    enderezada, _ = preparacion.orientar(girada)
    g = enderezada.convert("L").resize((100, 100))
    px = g.load()
    arriba = sum(px[x, y] for x in range(100) for y in range(10)) / 1000
    abajo = sum(px[x, y] for x in range(100) for y in range(90, 100)) / 1000
    assert arriba < abajo, "La franja quedó abajo: el giro va al revés"


# ================================================================ recortar
def test_se_quita_la_mesa_de_alrededor(tmp_path):
    ruta = archivo(tmp_path, hoja(margen=200))
    _, notas = preparacion.preparar(ruta)
    assert any("recortada la hoja" in p for p in notas["pasos"])


def test_no_recorta_si_la_hoja_ya_llena_la_foto(tmp_path):
    ruta = archivo(tmp_path, hoja(margen=2))
    _, notas = preparacion.preparar(ruta)
    assert any("ya ocupa toda la foto" in p or "se dejó completa" in p
               for p in notas["pasos"])


def test_nunca_recorta_tanto_que_se_pierda_la_hoja(tmp_path):
    """Un recorte agresivo se comería columnas enteras del formato."""
    from PIL import Image
    im = Image.new("RGB", (1200, 900), (40, 30, 25))         # casi todo oscuro
    buf = io.BytesIO()
    im.save(buf, format="JPEG")
    ruta = archivo(tmp_path, buf.getvalue())
    datos, notas = preparacion.preparar(ruta)
    assert notas["preparada"] is True
    ancho, alto = (int(v) for v in notas["final"].split("x"))
    assert ancho > 300 and alto > 200, "Se comió la hoja"


# ============================================================ nunca falla
def test_un_archivo_que_no_abre_devuelve_el_original(tmp_path):
    """Preparar es una mejora, nunca un requisito."""
    ruta = archivo(tmp_path, b"\xff\xd8\xff esto no es una foto")
    datos, notas = preparacion.preparar(ruta)
    assert notas["preparada"] is False
    assert datos == b"\xff\xd8\xff esto no es una foto"
    assert notas.get("motivo")


def test_si_un_paso_truena_los_demas_siguen(tmp_path, monkeypatch):
    def truena(im):
        raise RuntimeError("a propósito")
    monkeypatch.setattr(preparacion, "recortar_papel", truena)
    ruta = archivo(tmp_path, hoja(girada=True))
    datos, notas = preparacion.preparar(ruta)
    assert notas["preparada"] is True, "Un paso roto no puede tumbar la preparación"
    assert any("falló" in p for p in notas["pasos"])
    assert len(datos) > 0


def test_no_se_agranda_una_foto_chica(tmp_path):
    ruta = archivo(tmp_path, hoja(ancho=800, alto=560, margen=10))
    _, notas = preparacion.preparar(ruta, lado_max=2576)
    ancho, _ = (int(v) for v in notas["final"].split("x"))
    assert ancho <= 800, "Estirar una foto no agrega información"


def test_una_foto_enorme_se_reduce_al_limite(tmp_path):
    ruta = archivo(tmp_path, hoja(ancho=4000, alto=2800, margen=10))
    _, notas = preparacion.preparar(ruta, lado_max=2576)
    assert max(int(v) for v in notas["final"].split("x")) <= 2576


def test_el_resultado_sigue_siendo_una_foto_legible(tmp_path):
    from PIL import Image
    ruta = archivo(tmp_path, hoja(girada=True))
    datos, _ = preparacion.preparar(ruta)
    im = Image.open(io.BytesIO(datos))
    assert im.format == "JPEG" and im.width > 100
