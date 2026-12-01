-- sql_f18.sql — lo que pidió la crítica de tres sombreros de F17 (1-dic-2026, sombreros-1 B3)
--
--  cierre.desglose_minimo_pct: en el Cierre de semana, el % de línea y el % de segunda se calculan
--  sobre las cajas desglosadas por tipo; si lo desglosado es menos que este % de las cajas, no se
--  imprimen (se dice cuánto quedó sin desglosar). VALOR PROPUESTO por Sistemas: Control de Producción
--  lo confirma o lo cambia en Configuración. El de la mortalidad alta ya existe: tablero.alerta_mortalidad_pct.
--
-- Idempotente. Reversa:
--   DELETE FROM app.configuracion WHERE clave='cierre.desglose_minimo_pct';

INSERT INTO app.configuracion
  (clave,grupo,etiqueta,descripcion,valor,valor_default,tipo,nivel_edicion,requerido,orden)
VALUES
 ('cierre.desglose_minimo_pct','Indicadores','Desglose mínimo para el % de línea (%)',
  'En el Cierre de semana, el % de línea y el % de segunda se calculan sólo con las cajas desglosadas por tipo. Si lo desglosado es menos que este porcentaje de las cajas del día, los dos % no se imprimen y se dice cuánto quedó sin desglosar. Valor inicial PROPUESTO por Sistemas (1-dic-2026); Control de Producción lo confirma',
  NULL,'50','entero','operador',FALSE,93)
ON CONFLICT (clave) DO NOTHING;

SELECT clave, COALESCE(valor, valor_default) valor FROM app.configuracion
 WHERE clave IN ('cierre.desglose_minimo_pct','tablero.alerta_mortalidad_pct') ORDER BY 1;
