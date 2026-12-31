-- sql_f30.sql — caché de prompt al leer una hoja (30-dic-2026)
--
-- Por qué: una hoja se lee con 11 llamadas al modelo (revisión, dos del encabezado y dos de cada uno de los cuatro
-- bloques). Diez de ellas mandan la MISMA foto con las mismas instrucciones de sistema, y sin caché cada una la pagaba
-- completa. Medido en alze.interpretacion (las 147 lecturas de los últimos 20 días, claude-opus-5-5): 46,719 fichas de
-- entrada y 14,929 de salida por hoja, USD 0.485. Con la caché, la primera llamada escribe el prefijo (sistema + foto)
-- a 1.25 veces el precio de entrada y las siguientes lo leen a 0.05 veces (claude-opus-5-6 y 5-5: USD 0.20 por millón).
-- No cambia lo que lee el modelo: reutiliza el cálculo de un prefijo idéntico; cada respuesta se genera por separado.
--
-- Qué hace
--   1. modelo.cache_prompt = true (Interpretación, root). false: se lee como antes.
--   2. modelo.precio_cache_escritura_usd_m = 5 y modelo.precio_cache_lectura_usd_m = 0.2 (precios de claude-opus-5-6
--      el 30-dic-2026), para que el costo de cada hoja cuente lo escrito y lo leído de la caché a su precio.
--   El código anterior a F30 no lee estas claves, así que el orden con el despliegue no importa; sin ellas, el código
--   de F30 lee sin caché.
--
-- Idempotente: INSERT ... ON CONFLICT DO NOTHING. Se corre como postgres.
--
-- Reversa:
--   DELETE FROM app.configuracion WHERE clave IN ('modelo.cache_prompt','modelo.precio_cache_escritura_usd_m',
--     'modelo.precio_cache_lectura_usd_m');
--   (o, sin borrar nada, desde la pantalla: Configuración → Interpretación → modelo.cache_prompt = false)

BEGIN;

INSERT INTO app.configuracion
  (clave, grupo, etiqueta, descripcion, valor, valor_default, tipo, nivel_edicion, requerido, orden)
VALUES
 ('modelo.cache_prompt', 'Interpretación', 'Reutilizar la foto entre las llamadas de una hoja (caché)',
  'Una hoja se lee con 11 llamadas al modelo y diez llevan la misma foto. Encendido, la primera llamada la guarda en '
  'la caché de la API y las demás la leen de ahí a una fracción del precio. No cambia lo que se lee. Apagado: cada '
  'llamada paga la foto completa, como hasta el 30-dic-2026',
  'true', 'false', 'booleano', 'root', FALSE, 15),
 ('modelo.precio_cache_escritura_usd_m', 'Interpretación', 'Precio por millón de fichas escritas en la caché (USD)',
  'Lo que cobra la API por cada millón de fichas que guarda en la caché (la primera llamada de cada hoja). '
  'Diciembre 2026: claude-opus-5-6 y 5-5 = 5 (1.25 veces la entrada). Vacío: se calcula como 1.25 veces la entrada',
  '5', NULL, 'decimal', 'root', FALSE, 13),
 ('modelo.precio_cache_lectura_usd_m', 'Interpretación', 'Precio por millón de fichas leídas de la caché (USD)',
  'Lo que cobra la API por cada millón de fichas que toma de la caché en vez de recibirlas de nuevo. Diciembre 2026: '
  'claude-opus-5-6 y 5-5 = 0.20 (0.05 veces la entrada). Vacío: se calcula como 0.1 veces la entrada, lo más caro de '
  'la tabla de la API, para no contar de menos',
  '0.2', NULL, 'decimal', 'root', FALSE, 13)
ON CONFLICT (clave) DO NOTHING;

COMMIT;

SELECT clave, coalesce(valor, valor_default) AS vigente FROM app.configuracion
 WHERE clave IN ('modelo.cache_prompt', 'modelo.precio_cache_escritura_usd_m', 'modelo.precio_cache_lectura_usd_m')
 ORDER BY clave;
