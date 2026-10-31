-- ===================================================================
-- Fase 6 · Las aves de cada caseta se carean contra su capacidad
--
-- La hoja 1439 es de la sección 11 (una caseta, 107,296 aves) y se leyó
-- «1». S01 también tiene caseta 1, así que el careo de etiquetas (sql_f5)
-- no la atrapó; pero en una caseta de S01 caben 30,000. Si una caseta trae
-- más aves que su capacidad en dim_caseta más esta holgura, la foto se
-- aparta como ilegible. El código usa 10 si la llave no existe.
--
-- Idempotente. Reversa:
--   DELETE FROM app.configuracion WHERE clave='captura.capacidad_holgura_pct';
-- ===================================================================
INSERT INTO app.configuracion
  (clave,grupo,etiqueta,descripcion,valor,valor_default,tipo,nivel_edicion,requerido,orden)
VALUES
 ('captura.capacidad_holgura_pct','Interpretación','Holgura sobre la capacidad de la caseta (%)',
  'Una caseta no puede traer más aves que su capacidad en el catálogo más este margen. Si las trae, la sección se leyó mal (un 11 leído como 1) y la foto se aparta para captura a mano, en vez de sumar la hoja a otra sección',
  NULL,'10','entero','operador',FALSE,9)
ON CONFLICT (clave) DO NOTHING;
