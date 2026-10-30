"""
Ajustes compartidos de la suite.

Las pruebas de lectura usan siempre la hoja «S03 del 2 de enero de 2026», con
fotos que se cargan hoy. Desde sql_f4 la fecha leída se carea contra el día de
la foto, y esas pruebas quedarían apartadas por «llegar» meses después. Aquí
se les da la llegada como desconocida, que es el caso que la revisión deja
pasar; la revisión de fecha de verdad se prueba aparte, en
test_revision_previa.py, marcada con `fecha_real`.
"""
import sys

import pytest

sys.path.insert(0, "/opt/avicola/app")


def pytest_configure(config):
    config.addinivalue_line(
        "markers", "fecha_real: la prueba carea la fecha contra la llegada de verdad")


@pytest.fixture(autouse=True)
def _llegada_desconocida(request, monkeypatch):
    if request.node.get_closest_marker("fecha_real"):
        yield
        return
    import interprete
    monkeypatch.setattr(interprete, "fecha_de_llegada", lambda img, zona=None: (None, None))
    yield
