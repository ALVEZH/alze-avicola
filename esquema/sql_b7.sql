-- ===================================================================
-- B7 · Indicador de calidad de foto
--
-- Es la evidencia para P-25 («instruir cómo fotografiar»), el único
-- pendiente que no se resuelve con software. Lo que sí puede hacer el
-- sistema es decir CON DATOS quién manda fotos que no se pueden leer,
-- para que la conversación deje de ser una opinión.
--
-- Se miden dos cosas distintas, a propósito:
--   * Calidad TÉCNICA: resolución y nitidez del archivo. Se mide al
--     recibir la foto, sin gastar un peso en el modelo, y sirve aunque
--     la interpretación nunca corra.
--   * Calidad de LECTURA: en cuántas celdas las dos lecturas
--     independientes no coincidieron. Solo existe si la foto ya se leyó.
-- ===================================================================
ALTER TABLE alze.imagen ADD COLUMN IF NOT EXISTS ancho   INTEGER;
ALTER TABLE alze.imagen ADD COLUMN IF NOT EXISTS alto    INTEGER;
ALTER TABLE alze.imagen ADD COLUMN IF NOT EXISTS nitidez NUMERIC(8,2);

COMMENT ON COLUMN alze.imagen.nitidez IS
 'Desviacion estandar del realce de bordes. Una foto movida o desenfocada da un numero bajo. Se mide al recibirla, sin costo';

ALTER TABLE alze.reporte ADD COLUMN IF NOT EXISTS encargado TEXT;
COMMENT ON COLUMN alze.reporte.encargado IS
 'Quien firma el reporte en la granja, leido del encabezado del papel. Es la llave para saber de quien vienen las fotos ilegibles';

CREATE OR REPLACE VIEW alze.v_calidad_foto AS
SELECT
    i.imagen_id,
    i.recibida_en,
    i.origen,
    i.remitente,
    i.recibida_por,
    i.bytes,
    i.ancho,
    i.alto,
    CASE WHEN i.ancho IS NULL OR i.alto IS NULL THEN NULL
         ELSE round((i.ancho::numeric * i.alto) / 1000000.0, 2) END AS megapixeles,
    i.nitidez,
    i.estado,
    i.nota,
    i.reporte_id,
    COALESCE(r.unidad_id, i.unidad_id)      AS unidad_id,
    COALESCE(r.encargado, i.remitente)      AS encargado,
    COALESCE(r.fecha, i.fecha_detectada)    AS fecha,
    COALESCE(x.discrepancias, 0)            AS discrepancias,
    x.corrida_en                            AS leida_en,
    CASE
        WHEN i.estado = 'ilegible'   THEN 'ilegible'
        WHEN i.estado = 'descartada' THEN 'descartada'
        WHEN i.reporte_id IS NULL    THEN 'sin leer'
        WHEN COALESCE(x.discrepancias, 0) = 0 THEN 'legible'
        ELSE 'con dudas'
    END AS resultado
FROM alze.imagen i
LEFT JOIN alze.reporte r ON r.reporte_id = i.reporte_id
LEFT JOIN LATERAL (
    SELECT ip.discrepancias, ip.corrida_en
    FROM alze.interpretacion ip
    WHERE ip.imagen_id = i.imagen_id
    ORDER BY ip.corrida_en DESC
    LIMIT 1) x ON TRUE;

COMMENT ON VIEW alze.v_calidad_foto IS
 'Una fila por foto con su calidad tecnica y su calidad de lectura. Los umbrales NO viven aqui: son configuracion, y se aplican al mostrar';

INSERT INTO app.configuracion
  (clave,grupo,etiqueta,descripcion,valor,valor_default,tipo,nivel_edicion,requerido,orden)
VALUES
 ('calidad.megapixeles_min','Calidad de foto','Megapíxeles mínimos',
  'Debajo de esto la foto casi nunca deja leer los números chicos del bloque derecho. No se rechaza: se marca',
  NULL,'1.5','texto','operador',FALSE,1),
 ('calidad.nitidez_min','Calidad de foto','Nitidez mínima',
  'Medida del realce de bordes. Una foto movida o desenfocada da un número bajo. No se rechaza: se marca',
  NULL,'8','texto','operador',FALSE,2),
 ('calidad.dudas_max','Calidad de foto','Celdas en duda tolerables',
  'Si al leerla las dos pasadas no coincidieron en más celdas que esto, la foto se cuenta como mala',
  NULL,'10','entero','operador',FALSE,3)
ON CONFLICT (clave) DO NOTHING;
