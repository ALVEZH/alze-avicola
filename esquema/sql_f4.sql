-- ===================================================================
-- Fase 4 · Revisión previa de la foto y fecha careada contra la llegada
--
-- La primera hoja de octubre leída de verdad (imagen 1497, sección 9 del
-- 18-oct-2026) salió como 26-02-18-S09: venía de lado, no se enderezó, y
-- la fecha se leyó en febrero. Además, 321 de 540 fotos del grupo de
-- octubre no eran hojas de reporte. Estas dos llaves gobiernan lo que se
-- agregó para eso; el código usa los mismos valores por omisión si no
-- existen, así que el orden de aplicación no importa.
--
-- Idempotente: correrlo dos veces no cambia nada la segunda.
-- Reversa:
--   DELETE FROM app.configuracion
--    WHERE clave IN ('captura.revision_previa','captura.dias_atraso_max');
-- ===================================================================
INSERT INTO app.configuracion
  (clave,grupo,etiqueta,descripcion,valor,valor_default,tipo,nivel_edicion,requerido,orden)
VALUES
 ('captura.revision_previa','Interpretación','Revisión previa de la foto',
  'Antes de leer, se pregunta con la foto reducida si es la hoja de reporte y hacia dónde quedó el título. Las que no son hoja se descartan sin pagar la lectura completa, y las que vienen de lado se enderezan',
  NULL,'true','booleano','root',FALSE,6),
 ('captura.dias_atraso_max','Interpretación','Días máximos entre la hoja y su foto',
  'Una hoja no puede tener fecha posterior a su foto, ni más días antes que esto. Si la fecha leída cae fuera, la foto se aparta como ilegible para captura a mano, en vez de crear un reporte en la semana equivocada',
  NULL,'15','entero','operador',FALSE,7)
ON CONFLICT (clave) DO NOTHING;
