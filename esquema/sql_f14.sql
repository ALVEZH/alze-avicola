-- sql_f14.sql — leer por la API, con el gasto a la vista y la sección careada contra las aves
-- (25/26-nov-2026, careo del Excel de Control de Producción al 24-nov)
--
--  1. Precios del modelo como parámetro (antes iban en el código: 5 y 25 por millón, los de
--     claude-opus-5). Con ellos la plataforma calcula el costo de cada hoja leída por la API.
--  2. modelo.max_tokens: el tope de fichas por respuesta. Con el pensamiento adaptativo las
--     fichas de pensar cuentan dentro del tope; con 16 000 una hoja difícil se cortaba a media
--     respuesta («Unterminated string»). Se sube a 32 000 y la respuesta cortada ya es un error
--     con nombre, no un JSON roto.
--  3. captura.aves_desvio_pct: la hoja 26-11-21-S01 era de S04 (sección «4» leída «1»). Pasó el
--     censo y la capacidad porque S04 cabe dentro de S01; lo que no cuadraba eran las aves: la
--     mitad de la última existencia conocida de cada caseta de S01. Con este parámetro la
--     lectura aparta la hoja cuando la mayoría de sus casetas trae aves a más de este % de
--     distancia de la última existencia de la parvada. 0 lo apaga.
--
-- Idempotente (ON CONFLICT DO NOTHING). Reversa:
--   DELETE FROM app.configuracion WHERE clave IN ('modelo.precio_entrada_usd_m',
--     'modelo.precio_salida_usd_m','modelo.max_tokens','captura.aves_desvio_pct');

INSERT INTO app.configuracion
  (clave,grupo,etiqueta,descripcion,valor,valor_default,tipo,nivel_edicion,requerido,orden)
VALUES
 ('modelo.precio_entrada_usd_m','Interpretación','Precio por millón de fichas de entrada (USD)',
  'Lo que cobra la API por cada millón de fichas que recibe (la foto y las instrucciones). Sirve para calcular el costo de cada hoja. Noviembre 2026: claude-opus-5-5 = 4, claude-opus-5 = 5',
  NULL,'4','decimal','root',FALSE,12),
 ('modelo.precio_salida_usd_m','Interpretación','Precio por millón de fichas de salida (USD)',
  'Lo que cobra la API por cada millón de fichas que devuelve (la transcripción y el pensamiento). Noviembre 2026: claude-opus-5-5 = 20, claude-opus-5 = 25',
  NULL,'20','decimal','root',FALSE,13),
 ('modelo.max_tokens','Interpretación','Tope de fichas por respuesta',
  'Hasta cuántas fichas puede devolver el modelo por cada bloque leído, contando las que usa para pensar. Si una hoja difícil se corta a media respuesta, se sube',
  NULL,'32000','entero','root',FALSE,14),
 ('captura.aves_desvio_pct','Captura','Desvío de aves que aparta la hoja (%)',
  'Al leer una hoja, las aves de cada caseta se comparan con la última existencia conocida de su parvada. Si la mayoría de las casetas se aleja más de este porcentaje, la hoja no es de esa sección (o la sección se leyó mal) y se aparta para captura a mano. 0 apaga la revisión',
  NULL,'25','entero','operador',FALSE,16)
ON CONFLICT (clave) DO NOTHING;

SELECT clave, coalesce(valor, valor_default) AS vigente FROM app.configuracion
 WHERE clave IN ('modelo.precio_entrada_usd_m','modelo.precio_salida_usd_m','modelo.max_tokens','captura.aves_desvio_pct')
 ORDER BY clave;
