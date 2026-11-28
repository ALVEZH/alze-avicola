-- sql_f15.sql — el tablero dice lo que importa y las alertas llevan la información (27/28-nov-2026)
--
--  1. tablero.semanas_referencia: contra qué se compara la postura de una sección cuando no hay
--     estándar de raza cargado (alze.estandar está vacía): la misma sección en las N semanas
--     anteriores. 0 apaga la referencia (la postura se muestra sin semáforo).
--  2. app.alerta crece: hora (a qué hora se evalúa), dias (qué días de la semana), destinos (uno o
--     varios, separados por coma; vacío = el general de Configuración), plantilla (el texto del
--     mensaje, con marcadores {asi}), tipo (aviso / resumen) y parametros (JSON libre de la regla).
--     Lo que ya existía sigue funcionando igual: las columnas nuevas admiten vacío.
--  3. Reglas nuevas con la información de producción, todas APAGADAS y en simulación (encenderlas
--     y a quién llegan lo decide Victor): resumen_diario, seccion_sin_hoja, postura_baja,
--     caida_produccion, gasto_lectura, hojas_sin_cotejar.
--  4. alertas.pie: la firma que cierra todo mensaje.
--
-- Idempotente (IF NOT EXISTS / ON CONFLICT DO NOTHING). Reversa:
--   DELETE FROM app.alerta_enviada WHERE alerta_id IN ('resumen_diario','seccion_sin_hoja','postura_baja','caida_produccion','gasto_lectura','hojas_sin_cotejar');
--   DELETE FROM app.alerta WHERE alerta_id IN ('resumen_diario','seccion_sin_hoja','postura_baja','caida_produccion','gasto_lectura','hojas_sin_cotejar');
--   ALTER TABLE app.alerta DROP COLUMN hora, DROP COLUMN dias, DROP COLUMN destinos, DROP COLUMN plantilla, DROP COLUMN tipo, DROP COLUMN parametros;
--   DELETE FROM app.configuracion WHERE clave IN ('tablero.semanas_referencia','alertas.pie');

INSERT INTO app.configuracion
  (clave,grupo,etiqueta,descripcion,valor,valor_default,tipo,nivel_edicion,requerido,orden)
VALUES
 ('tablero.semanas_referencia','Tablero','Semanas de referencia para la postura',
  'Cuando no hay estándar de raza cargado, el % de postura de cada sección se compara contra la misma sección en estas semanas anteriores. 0 apaga la comparación',
  NULL,'4','entero','operador',FALSE,20),
 ('alertas.pie','Alertas','Firma al pie de cada aviso',
  'Texto que cierra todo mensaje de alerta. Vacío = sin firma',
  NULL,'— Plataforma Avícola ALZE · aviso automático','texto','operador',FALSE,5)
ON CONFLICT (clave) DO NOTHING;

ALTER TABLE app.alerta
  ADD COLUMN IF NOT EXISTS hora       TEXT,
  ADD COLUMN IF NOT EXISTS dias       TEXT NOT NULL DEFAULT 'L,M,X,J,V,S,D',
  ADD COLUMN IF NOT EXISTS destinos   TEXT,
  ADD COLUMN IF NOT EXISTS plantilla  TEXT,
  ADD COLUMN IF NOT EXISTS tipo       TEXT NOT NULL DEFAULT 'aviso',
  ADD COLUMN IF NOT EXISTS parametros JSONB NOT NULL DEFAULT '{}'::jsonb;
COMMENT ON COLUMN app.alerta.hora IS 'HH:MM local a partir de la cual se evalúa; vacío = cada vez que corre la tarea';
COMMENT ON COLUMN app.alerta.dias IS 'Días de la semana en que se evalúa: L,M,X,J,V,S,D';
COMMENT ON COLUMN app.alerta.destinos IS 'Uno o varios destinatarios (formato de Evolution), separados por coma; vacío = alertas.destino';
COMMENT ON COLUMN app.alerta.plantilla IS 'Texto del mensaje con marcadores {fecha}, {detalle}…; vacío = el texto que trae la regla';

INSERT INTO app.alerta (alerta_id,nombre,descripcion,activa,umbral,orden,hora,tipo,plantilla) VALUES
 ('resumen_diario','Resumen del día anterior',
  'A la hora configurada manda, por sección, las piezas, el % de postura y la mortalidad del día anterior, y qué secciones no mandaron hoja. Umbral: no aplica',
  FALSE,NULL,10,'07:30','resumen',
  E'📋 *Producción del {fecha}*\n\n{detalle}\n\n{sin_hoja}'),
 ('seccion_sin_hoja','Sección sin hoja a cierta hora',
  'A la hora configurada avisa qué secciones de producción todavía no mandaron la foto de su hoja de hoy. Umbral: no aplica (la hora es la de la alerta)',
  FALSE,NULL,11,'11:00','aviso',
  E'⚠️ *Sin hoja del {fecha}*\n\nA las {hora} todavía no llega la hoja de: *{secciones}*.\nSon {n} de {total} secciones de producción.'),
 ('postura_baja','Postura abajo de lo normal',
  'Avisa cuando el % de postura de una sección en el día cae más de este número de puntos contra su propio promedio de los 7 días anteriores. Umbral: puntos de postura',
  FALSE,'5',12,'08:00','aviso',
  E'🟠 *Postura baja el {fecha}*\n\n{detalle}'),
 ('caida_produccion','Caída de producción contra la semana pasada',
  'Avisa cuando las piezas de una sección en el día caen más de este porcentaje contra el mismo día de la semana anterior. Umbral: %',
  FALSE,'15',13,'08:00','aviso',
  E'🔻 *Caída de producción el {fecha}*\n\n{detalle}'),
 ('gasto_lectura','Gasto de lectura del día arriba del tope',
  'Avisa cuando lo gastado en la API por leer las hojas del día pasa del tope. Umbral: USD (vacío = captura.costo_aviso_usd)',
  FALSE,NULL,14,NULL,'aviso',
  E'💲 *Gasto de lectura del {fecha}: {usd} USD*\n\n{hojas} hoja(s) leídas por la API; el tope es {tope} USD.'),
 ('hojas_sin_cotejar','Hojas sin cotejar',
  'Avisa cuántas hojas llevan más de este número de días leídas y sin cotejar en Dudas. Umbral: días',
  FALSE,'3',15,'09:00','aviso',
  E'📝 *{n} hoja(s) llevan más de {dias} días sin cotejar*\n\n{detalle}\n\nSe cotejan en Dudas.')
ON CONFLICT (alerta_id) DO NOTHING;

UPDATE app.alerta SET descripcion = 'Igual que «Sección sin hoja a cierta hora», con todas las unidades activas (no sólo las de producción). Se conserva por compatibilidad; usa la nueva'
 WHERE alerta_id = 'unidad_sin_reportar' AND descripcion NOT LIKE 'Igual que%';

SELECT alerta_id, activa, hora, dias, tipo FROM app.alerta ORDER BY orden;
