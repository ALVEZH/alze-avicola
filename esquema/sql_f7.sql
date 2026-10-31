-- ===================================================================
-- Fase 7 · El recorte de la hoja se puede apagar, y viene apagado
--
-- Con papeles encimados o fondo claro, el recorte cortaba la parte de arriba
-- de la hoja y con ella la sección y la fecha: la 1444 perdió el 34% de la
-- foto, encabezado incluido, y como ella se apartaron varias como ilegibles.
-- Las fotos del grupo miden ~1200x1600 y no llegan al tamaño máximo, así que
-- recortar casi no ahorraba. El código usa false si la llave no existe.
--
-- Idempotente. Reversa:
--   DELETE FROM app.configuracion WHERE clave='captura.recortar_hoja';
-- ===================================================================
INSERT INTO app.configuracion
  (clave,grupo,etiqueta,descripcion,valor,valor_default,tipo,nivel_edicion,requerido,orden)
VALUES
 ('captura.recortar_hoja','Interpretación','Recortar la hoja antes de leer',
  'Quita la mesa y el fondo alrededor de la hoja. Viene apagado: con papeles encimados cortaba el encabezado (sección y fecha) y la hoja se perdía. Sólo conviene con fotos muy grandes y fondo oscuro',
  NULL,'false','booleano','root',FALSE,10)
ON CONFLICT (clave) DO NOTHING;
