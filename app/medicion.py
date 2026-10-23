"""
ALZE — medición técnica de una foto.

Vive aparte del sitio a propósito: no toca la base ni la configuración, así
que se puede probar y usar sin levantar la aplicación. Es lo que permite
medir toda foto que entra sin gastar una sola llamada al modelo.
"""


def medir_imagen(datos: bytes):
    """
    Devuelve (ancho, alto, nitidez). La nitidez es la desviación estándar del
    realce de bordes: una foto movida o desenfocada da un número bajo.

    Si no se puede medir, devuelve nulos. Un cero diría «foto pésima»; el null
    dice «no se pudo medir», y no es lo mismo.
    """
    try:
        import io

        from PIL import Image, ImageFilter, ImageStat
        im = Image.open(io.BytesIO(datos))
        ancho, alto = im.size
        chica = im.convert("L")
        if max(chica.size) > 1200:          # medir en grande no aporta y tarda
            escala = 1200 / max(chica.size)
            chica = chica.resize((max(1, int(chica.width * escala)),
                                  max(1, int(chica.height * escala))))
        bordes = chica.filter(ImageFilter.FIND_EDGES)
        # El realce de bordes enciende el marco de la propia imagen, así que
        # una hoja en blanco daría un número alto sin tener un solo trazo.
        # Se recorta ese marco antes de medir.
        if bordes.width > 8 and bordes.height > 8:
            bordes = bordes.crop((3, 3, bordes.width - 3, bordes.height - 3))
        return ancho, alto, round(ImageStat.Stat(bordes).stddev[0], 2)
    except Exception:
        return None, None, None
