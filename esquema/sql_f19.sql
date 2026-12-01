-- sql_f19.sql — segunda vuelta de la crítica de tres sombreros de F17 (1-dic-2026, sombreros-2 B2 y C2)
--
--  cierre.postura_maxima_pct: un % de postura diario por encima de esto viene de una hoja mal leída
--  (S03 caseta 2 el 20-nov-2026: 482 %); en el Cierre de semana la celda se marca dudosa, no entra a la
--  semana ni decide el estado de la caseta.
--  cierre.mortalidad_maxima_pct: una mortalidad diaria por encima de esto (% de las aves del día) ya
--  no es mortalidad: suele ser una despoblación o una salida escrita en esa columna (S09 caseta 2,
--  1,680 / 1,330 / 3,392 con 98 semanas). Se marca «alta» y el total se da con y sin esas celdas. Antes
--  se usaba tablero.alerta_mortalidad_pct (0.15 %), que es la alerta diaria y marcaba mortalidad normal.
--  Los dos valores son PROPUESTOS por Sistemas: Control de Producción los confirma en Configuración.
--
-- Idempotente. Reversa:
--   DELETE FROM app.configuracion WHERE clave IN ('cierre.postura_maxima_pct','cierre.mortalidad_maxima_pct');

INSERT INTO app.configuracion
  (clave,grupo,etiqueta,descripcion,valor,valor_default,tipo,nivel_edicion,requerido,orden)
VALUES
 ('cierre.postura_maxima_pct','Indicadores','Postura diaria máxima verosímil (%)',
  'En el Cierre de semana, un % de postura de una caseta por encima de esto viene de una hoja mal leída: la celda se marca dudosa, no entra al % de la semana ni al faltante, y no decide el estado. Valor inicial PROPUESTO por Sistemas (1-dic-2026); Control de Producción lo confirma',
  NULL,'100','texto','operador',FALSE,94),
 ('cierre.mortalidad_maxima_pct','Indicadores','Mortalidad diaria que ya no es mortalidad (%)',
  'En el Cierre de semana, una mortalidad diaria por encima de este % de las aves del día se marca «alta»: suele ser una despoblación o una salida escrita en la columna de mortalidad. No se descarta: el total se da con y sin esas celdas. Valor inicial PROPUESTO por Sistemas (1-dic-2026); Control de Producción lo confirma',
  NULL,'5','texto','operador',FALSE,95)
ON CONFLICT (clave) DO NOTHING;

SELECT clave, COALESCE(valor, valor_default) valor FROM app.configuracion
 WHERE clave IN ('cierre.postura_maxima_pct','cierre.mortalidad_maxima_pct','cierre.desglose_minimo_pct') ORDER BY 1;
