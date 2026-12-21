"""
Marcas del cotejo: de qué color se pinta cada casilla y qué falta para firmar.

Fase 1 del plan de alertas (21-dic-2026, _AGENT/prompts/2026-12-21-alertas-y-auditoria). Una sola fuente de verdad
para la grilla del cotejo, la bandeja de hojas y las pruebas: este módulo NO toca la base. Recibe ya leídos el
catálogo de colores (app.color_marca) y el origen de cada regla (app.regla_validacion.origen).

Por qué el orden manda (skill control-interno-y-fraude-operativo §4): se recorre lectura → papel → rango y la primera
que se cumple da el único color de la casilla. Mientras la máquina no esté segura de lo que leyó, todavía no se sabe si
el papel cuadra; pintar ámbar una casilla que en realidad está mal leída le cobraría a la granja un error de la máquina.

Por qué «puntos» y no marcas: una casilla «?» casi siempre trae también su marca R5 (las dos lecturas no coincidieron);
son la misma cosa que resolver. El globito rojo cuenta casillas, renglones o bloques por resolver, no renglones de la
tabla de validaciones. Antes la pantalla contaba las dos y una casilla valía doble.
"""

import re

# Si app.color_marca no existe o no responde, la pantalla sigue con estos valores (es presentación: falla abierta) y
# la página lo avisa. Son los mismos que siembra esquema/sql_f21.sql; la paleta se comprobó el 21-dic con
# check_contrast.py y check_palette.py (dataink): AA en texto y ΔE >= 22.9 entre las cuatro con daltonismo.
RESPALDO = {
    "lectura":  {"clave": "lectura", "nombre": "Lectura dudosa", "color": "#1d4ed8", "fondo": "#dbeafe",
                 "texto_color": "#1e40af", "forma": "circulo", "simbolo": "?", "orden": 1,
                 "detiene_firma": True, "en_casilla": True,
                 "descripcion": "La máquina no está segura de lo que leyó. Mira la foto y escribe lo que dice. "
                                "No cuenta contra nadie."},
    "papel":    {"clave": "papel", "nombre": "No cuadra", "color": "#a16207", "fondo": "#fef3c7",
                 "texto_color": "#713f12", "forma": "triangulo", "simbolo": "≠", "orden": 2,
                 "detiene_firma": True, "en_casilla": True,
                 "descripcion": "Las lecturas coinciden, pero la cuenta del propio papel no sale. Mira la foto y di "
                                "por qué: se leyó mal, o así lo escribió la granja."},
    "rango":    {"clave": "rango", "nombre": "Fuera de rango", "color": "#be185d", "fondo": "#fce7f3",
                 "texto_color": "#9d174d", "forma": "cuadro", "simbolo": "↕", "orden": 3,
                 "detiene_firma": False, "en_casilla": True,
                 "descripcion": "Cuadra, pero el valor no es posible o se sale de lo normal. Confírmalo con la foto. "
                                "No detiene la firma."},
    "firma":    {"clave": "firma", "nombre": "No deja firmar", "color": "#7f1d1d", "fondo": "#fee2e2",
                 "texto_color": "#7f1d1d", "forma": "candado", "simbolo": "", "orden": 0,
                 "detiene_firma": False, "en_casilla": False,
                 "descripcion": "Lo que falta para poder firmar la hoja: lecturas dudosas y cuentas que no cuadran."},
    "patron":   {"clave": "patron", "nombre": "Patrón a revisar", "color": "#1f2937", "fondo": "#f1f5f9",
                 "texto_color": "#334155", "forma": "serie", "simbolo": "", "orden": 4,
                 "detiene_firma": False, "en_casilla": False,
                 "descripcion": "Algo que se repite en la serie aunque cada hoja cuadre. Sólo lo ve Dirección."},
    "catalogo": {"clave": "catalogo", "nombre": "Del catálogo", "color": "#475569", "fondo": "#f1f5f9",
                 "texto_color": "#334155", "forma": "cuadro", "simbolo": "▤", "orden": 5,
                 "detiene_firma": False, "en_casilla": False,
                 "descripcion": "No es de esta hoja sino del catálogo (por ejemplo, la fecha de nacimiento de una "
                                "parvada). Se atiende una vez en Catálogos, no en cada hoja."},
}

# Origen de cada regla si la columna todavía no existe (antes de sql_f21) o viene vacía. «?» es la casilla ilegible.
ORIGEN_RESPALDO = {"?": "lectura", "R5": "lectura", "R4": "lectura", "V12": "lectura",
                   "V9": "rango", "V10": "rango", "V11": "rango", "V13": "rango", "V8b": "catalogo"}

GRIS = "gris"            # sólo «no se pudo comprobar»: se ve en gris, no cuenta, no detiene
EN_CASILLA = ("lectura", "papel", "rango")


_COLOR = re.compile(r"^#[0-9a-fA-F]{3,8}$")


def catalogo_de(filas):
    """
    Filas de app.color_marca → {clave: fila}, completando lo que falte con el respaldo.

    Un color que no sea «#rrggbb» se descarta y queda el de respaldo: el valor viaja a una hoja de estilo, y lo que no
    es un color no tiene por qué llegar ahí.
    """
    cat = {k: dict(v) for k, v in RESPALDO.items()}
    for f in filas or []:
        f = dict(f)
        base = cat.get(f["clave"], {})
        for k, v in f.items():
            if v is None:
                continue
            if k in ("color", "fondo", "texto_color") and not _COLOR.match(str(v).strip()):
                continue
            base[k] = v.strip() if isinstance(v, str) else v
        cat[f["clave"]] = base
    return cat


def origen_de(regla, origenes):
    return (origenes or {}).get(regla) or ORIGEN_RESPALDO.get(regla) or "papel"


def _orden(d, cat):
    if d.get("nivel") == "no_verificable":
        return 1000
    return cat.get(d.get("origen"), {}).get("orden", 99)


def ordenar(lista, cat):
    """La primera de la lista es la que manda el color; las demás se ven al abrir el globo."""
    return sorted(lista, key=lambda d: _orden(d, cat))


def clasificar(lista, cat):
    """El color de un punto: el origen de la primera marca en el orden, o «gris» si sólo hay «no se pudo comprobar»."""
    vivas = [d for d in lista if d.get("nivel") != "no_verificable"
             and cat.get(d.get("origen"), {}).get("en_casilla", d.get("origen") in EN_CASILLA)]
    if not vivas:
        return GRIS
    return min(vivas, key=lambda d: _orden(d, cat))["origen"]


def detiene(clave, cat):
    return bool(cat.get(clave, {}).get("detiene_firma"))


def resumen(clases, cat):
    """clases: {punto: origen}. Devuelve cuántos hay de cada color y cuántos faltan para firmar."""
    cuenta = {k: 0 for k in (*EN_CASILLA, GRIS)}
    for c in clases.values():
        cuenta[c] = cuenta.get(c, 0) + 1
    faltan = sum(n for k, n in cuenta.items() if k != GRIS and detiene(k, cat))
    return {"cuenta": cuenta, "faltan": faltan}


def _numero(v):
    try:
        return float(str(v).replace(",", "").strip())
    except (TypeError, ValueError):
        return None


def diferencia(esperado, hallado):
    """«Lo que da la cuenta 1,240 · el papel dice 1,440 · sobran 200». None si alguno no es número."""
    a, b = _numero(esperado), _numero(hallado)
    if a is None or b is None:
        return None
    d = b - a
    if d == 0:
        return None
    entero = a.is_integer() and b.is_integer()
    fmt = (lambda x: f"{x:,.0f}") if entero else (lambda x: f"{x:,.2f}")
    sentido = "sobran" if d > 0 else "faltan"
    return {"esperado": fmt(a), "hallado": fmt(b), "texto": f"{sentido} {fmt(abs(d))}"}
