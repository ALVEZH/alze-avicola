"""
ALZE — preparación de la foto antes de mandarla a leer.

La primera lectura real gastó 365 mil tokens y nueve minutos para UN bloque,
porque la hoja venía fotografiada de lado y con la mesa, el piso y media
oficina alrededor. El modelo se pasó el rato peleando con la imagen en vez
de leerla.

Aquí se arregla eso con Pillow, que ya está instalado y es software libre:

  1. **Enderezar.** El formato de ALZE es apaisado y está lleno de rayas
     horizontales. Si las rayas largas corren en vertical, la hoja está
     girada: se gira. Se decide midiendo, no adivinando.
  2. **Recortar el papel.** La hoja es lo claro sobre lo oscuro. Quitar la
     mesa quita píxeles que el modelo tendría que mirar para nada.
  3. **Escalar.** Con menos área sobrando, los mismos píxeles se gastan en
     lo que sí importa: los números.

Nada de esto es obligatorio: si algo falla, se devuelve la imagen tal cual y
se anota el motivo. Preparar es una mejora, nunca un requisito.
"""


def _perfil_de_rayas(im, umbral=110):
    """
    Cuánta 'raya larga' hay por renglón y por columna.

    Un formato rayado tiene líneas que cruzan la hoja entera. Si esas líneas
    están en las columnas y no en los renglones, la hoja está de lado.
    """
    from PIL import Image
    g = im.convert("L").resize((400, 400), Image.BILINEAR)
    px = g.load()
    ancho, alto = g.size

    def racha_maxima(fijo, recorrer, leer):
        mejor = actual = 0
        for i in range(recorrer):
            if leer(fijo, i) < umbral:
                actual += 1
                mejor = max(mejor, actual)
            else:
                actual = 0
        return mejor

    filas = [racha_maxima(y, ancho, lambda y, x: px[x, y]) for y in range(alto)]
    columnas = [racha_maxima(x, alto, lambda x, y: px[x, y]) for x in range(ancho)]
    # Se cuentan las rayas que cruzan al menos media hoja: las cortas son texto.
    largas_fila = sum(1 for v in filas if v > ancho * 0.5)
    largas_col = sum(1 for v in columnas if v > alto * 0.5)
    return largas_fila, largas_col


def orientar(im):
    """
    Deja la hoja apaisada. Devuelve (imagen, nota).

    Solo corrige el giro de 90°, que es el problema real de las fotos del
    grupo y se detecta sin margen de duda: el formato está lleno de rayas que
    cruzan la hoja, y si esas rayas corren en vertical, está de lado.

    **No intenta corregir el 180°.** Lo intenté con la densidad de tinta y me
    salió al revés: dejaba la hoja de cabeza. Sin una señal confiable prefiero
    no tocarla — de cabeza el modelo todavía lee; mal girada por una corazonada
    mía, no. El sentido del giro de 90° sí está verificado mirando el
    resultado contra fotos reales.
    """
    filas, columnas = _perfil_de_rayas(im)
    if columnas > filas * 1.5 or (im.height > im.width and columnas >= filas):
        return (im.rotate(90, expand=True),
                f"girada 90° en contra del reloj (rayas: {filas} en fila, {columnas} en columna)")
    return im, f"ya venía apaisada (rayas: {filas} en fila, {columnas} en columna)"


def recortar_papel(im, margen=0.015):
    """
    Se queda con la hoja y tira la mesa. Devuelve (imagen, nota).

    La hoja es lo claro. Se busca la franja de renglones y columnas donde el
    brillo promedio sube, y se corta ahí con un margen para no comerse el
    borde impreso.
    """
    from PIL import Image
    g = im.convert("L").resize((240, 240), Image.BILINEAR)
    px = g.load()
    ancho, alto = g.size

    filas = [sum(px[x, y] for x in range(ancho)) / ancho for y in range(alto)]
    columnas = [sum(px[x, y] for y in range(alto)) / alto for x in range(ancho)]
    corte = (max(max(filas), max(columnas)) + min(min(filas), min(columnas))) / 2

    def franja(perfil):
        dentro = [i for i, v in enumerate(perfil) if v > corte]
        return (min(dentro), max(dentro)) if dentro else None

    fy, fx = franja(filas), franja(columnas)
    if not fy or not fx:
        return im, "no se distinguió la hoja del fondo: se dejó completa"
    alto_rel = (fy[1] - fy[0]) / alto
    ancho_rel = (fx[1] - fx[0]) / ancho
    if alto_rel < 0.35 or ancho_rel < 0.35:
        return im, "el recorte habría quitado demasiado: se dejó completa"
    if alto_rel > 0.96 and ancho_rel > 0.96:
        return im, "la hoja ya ocupa toda la foto"

    m = margen
    caja = (max(0, int((fx[0] / ancho - m) * im.width)),
            max(0, int((fy[0] / alto - m) * im.height)),
            min(im.width, int((fx[1] / ancho + m) * im.width)),
            min(im.height, int((fy[1] / alto + m) * im.height)))
    quitado = 100 - round((caja[2] - caja[0]) * (caja[3] - caja[1])
                          / (im.width * im.height) * 100)
    return im.crop(caja), f"recortada la hoja, se quitó {quitado}% de la foto"


GIROS = {"derecha": 90, "izquierda": -90, "abajo": 180}   # PIL gira contra el reloj
DONDE = {"derecha": "a la derecha", "izquierda": "a la izquierda", "abajo": "abajo: estaba de cabeza"}


def girar(datos, arriba):
    """
    Endereza la foto según hacia dónde quedó el título. Devuelve (jpeg, nota);
    la nota es None si no hubo que girar.

    Las rayas no alcanzan: la hoja del 18-oct-2026, fotografiada de noche y con
    las líneas en rosa pálido, dio «6 rayas en fila, 5 en columna» y se mandó
    de lado; el modelo la fechó en febrero. Quien sí distingue el título es el
    modelo, en la revisión previa. Si el título queda a la derecha, girar 90°
    contra el reloj lo sube; comprobado contra esa misma hoja.
    """
    angulo = GIROS.get(arriba or "")
    if not angulo:
        return datos, None
    import io
    from PIL import Image
    im = Image.open(io.BytesIO(datos)).rotate(angulo, expand=True)
    if im.mode != "RGB":
        im = im.convert("RGB")
    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=85, optimize=True)
    return buf.getvalue(), f"girada {abs(angulo)}° porque el título quedaba {DONDE[arriba]}"


def reducir(datos, lado):
    """Una copia chica para la revisión previa. Si no se puede, va la original."""
    try:
        import io
        from PIL import Image
        im = Image.open(io.BytesIO(datos))
        if max(im.size) <= lado:
            return datos
        escala = lado / max(im.size)
        im = im.convert("RGB").resize((max(1, int(im.width * escala)),
                                       max(1, int(im.height * escala))), Image.LANCZOS)
        buf = io.BytesIO()
        im.save(buf, format="JPEG", quality=80, optimize=True)
        return buf.getvalue()
    except Exception:
        return datos


def preparar(ruta, lado_max=2576, recortar=True):
    """
    El camino completo. Devuelve (jpeg, notas).

    Si cualquier paso falla, se sigue con lo que se tenga: una foto a medio
    preparar se lee mejor que ninguna.
    """
    notas = {"preparada": False, "pasos": []}
    try:
        from PIL import Image, ImageOps
    except ImportError:
        return open(ruta, "rb").read(), {**notas, "motivo": "Pillow no disponible"}

    try:
        im = Image.open(ruta)
        notas["original"] = f"{im.width}x{im.height}"
        im = ImageOps.exif_transpose(im)
        if im.mode != "RGB":
            im = im.convert("RGB")

        # El recorte se puede apagar: con papeles encimados o fondo claro cortaba
        # la parte de arriba de la hoja, y con ella la sección y la fecha (31-oct,
        # hoja 1444: «se quitó 34% de la foto», encabezado incluido).
        pasos = [("orientar", orientar)] + ([("recortar", recortar_papel)] if recortar else [])
        for paso, fn in pasos:
            try:
                im, nota = fn(im)
                notas["pasos"].append(f"{paso}: {nota}")
            except Exception as exc:
                notas["pasos"].append(f"{paso}: falló ({str(exc)[:80]})")

        im = ImageOps.autocontrast(im, cutoff=1)
        if max(im.size) > lado_max:
            escala = lado_max / max(im.size)
            im = im.resize((max(1, int(im.width * escala)), max(1, int(im.height * escala))),
                           Image.LANCZOS)

        import io
        buf = io.BytesIO()
        im.save(buf, format="JPEG", quality=85, optimize=True)
        notas.update({"preparada": True, "final": f"{im.width}x{im.height}",
                      "bytes": buf.tell()})
        return buf.getvalue(), notas
    except Exception as exc:
        return open(ruta, "rb").read(), {**notas, "motivo": str(exc)[:150]}
