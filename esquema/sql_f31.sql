-- sql_f31.sql — retira las dudas (R5) de lecturas anteriores que quedaron abiertas al releer una hoja (30-dic-2026)
--
-- Por qué: la lectura escribe una R5 por cada celda en que sus dos lecturas no coincidieron, y validar() las conserva
-- a propósito (no son suyas). Hasta F31, guardar() sólo las insertaba: al releer una hoja se juntaban las R5 de la
-- lectura vieja con las de la nueva. Medido en producción el 30-dic-2026, después de releer 94 hojas de diciembre con
-- claude-opus-5-6: 991 R5 abiertas de más en 81 hojas sin firmar (963 de esa relectura, 28 de relecturas anteriores).
-- En el cotejo habrían señalado celdas de una lectura que ya no existe. Desde F31 guardar() las reemplaza
-- (interprete.reemplazar_dudas); esto limpia las que ya estaban.
--
-- Qué hace: en cada hoja SIN FIRMAR con lectura, deja abiertas sólo las N R5 más recientes, donde N es el número de
-- dudas de su última lectura (alze.interpretacion.discrepancias). guardar() inserta una R5 por duda en la misma
-- transacción que esa lectura, así que son las de validacion_id más alto. Las resueltas por una persona no se tocan;
-- las hojas firmadas, tampoco. Lo retirado se guarda completo en alze.validacion_r5_retirada_f31.
--
-- Idempotente: la segunda corrida no encuentra nada que sobre (DELETE 0). Se corre como postgres, con el código de
-- F31 ya publicado (si no, la siguiente relectura volvería a juntar R5).
--
-- Reversa:
--   INSERT INTO alze.validacion SELECT validacion_id, reporte_id, regla, nivel, entidad, mensaje, valor_esperado,
--     valor_hallado, resuelta, resuelta_en, resuelta_por, nota_resolucion, bloque, fila_etiqueta, campo, causa,
--     valor_antes, valor_despues FROM alze.validacion_r5_retirada_f31;
--   DROP TABLE alze.validacion_r5_retirada_f31;

BEGIN;

CREATE TABLE IF NOT EXISTS alze.validacion_r5_retirada_f31 (LIKE alze.validacion);
ALTER TABLE alze.validacion_r5_retirada_f31 ADD COLUMN IF NOT EXISTS retirada_en timestamptz;

WITH ultima AS (
    SELECT DISTINCT ON (reporte_id) reporte_id, discrepancias
      FROM alze.interpretacion
     ORDER BY reporte_id, corrida_en DESC NULLS LAST, interpretacion_id DESC),
abiertas AS (
    SELECT v.validacion_id,
           row_number() OVER (PARTITION BY v.reporte_id ORDER BY v.validacion_id DESC) AS n,
           u.discrepancias
      FROM alze.validacion v
      JOIN ultima u USING (reporte_id)
      JOIN alze.reporte r USING (reporte_id)
     WHERE v.regla = 'R5' AND NOT v.resuelta AND r.estado <> 'validado'),
sobran AS (
    SELECT validacion_id FROM abiertas WHERE n > discrepancias),
retiradas AS (
    DELETE FROM alze.validacion v USING sobran s WHERE v.validacion_id = s.validacion_id RETURNING v.*)
INSERT INTO alze.validacion_r5_retirada_f31
SELECT validacion_id, reporte_id, regla, nivel, entidad, mensaje, valor_esperado, valor_hallado, resuelta,
       resuelta_en, resuelta_por, nota_resolucion, bloque, fila_etiqueta, campo, causa, valor_antes, valor_despues,
       now()
  FROM retiradas;

COMMIT;

SELECT (SELECT count(*) FROM alze.validacion_r5_retirada_f31) AS r5_retiradas_en_total,
       (SELECT count(*) FROM alze.validacion WHERE regla = 'R5' AND NOT resuelta) AS r5_abiertas,
       (SELECT count(*) FROM alze.validacion WHERE regla = 'R5' AND resuelta) AS r5_resueltas;
