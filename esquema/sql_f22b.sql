-- =====================================================================
-- sql_f22b — V2 y V3: «lo que da la cuenta» en valor_esperado, «lo que dice el papel» en valor_hallado
-- Plan de alertas, fase 2 (W47), 21-dic-2026.
--
-- POR QUÉ
--   Hasta el commit 10dfd4f, V2 (suma de casetas contra el TOTAL) y V3 (% escrito contra el
--   calculado) guardaban el papel en valor_esperado y la cuenta en valor_hallado: al revés que
--   V1, V4, V6, V7 y V8. El globito de la hoja dice «La cuenta da {esperado}; el papel dice
--   {hallado}», y en la hoja del 14-dic decía «la cuenta da 1,240; el papel dice 1,440» cuando
--   las casetas suman 1,440 y el TOTAL escrito es 1,240.
--   10dfd4f corrige el validador. Este script corrige lo que ya estaba guardado, porque la
--   fase 2 evita que «recalcular» reabra una marca cerrada comparando sus valores: con el orden
--   cambiado, las marcas V2 y V3 ya cerradas volverían a abrirse al recalcular la hoja.
--
-- QUÉ TOCA
--   Sólo filas de V2 y V3 con validacion_id <= 153017 (el máximo del respaldo tomado a las
--   22:52:42 UTC del 21-dic, igual al máximo en producción al desplegar: todas escritas por el
--   validador viejo) y sólo de hojas NO firmadas. Las hojas firmadas no se tocan: al reabrirlas,
--   la recalculación las reescribe con el orden nuevo.
--
-- IDEMPOTENTE
--   Corre una sola vez: deja su marca en el comentario de la columna valor_esperado y, si la
--   encuentra, no hace nada. Una segunda corrida dice «ya aplicado».
--
-- REVERSA (mismo intercambio, y quitar la marca):
--   BEGIN;
--   UPDATE alze.validacion v SET valor_esperado = v.valor_hallado, valor_hallado = v.valor_esperado
--     FROM alze.reporte r
--    WHERE r.reporte_id = v.reporte_id AND v.regla IN ('V2','V3') AND v.validacion_id <= 153017
--      AND r.estado <> 'validado';
--   COMMENT ON COLUMN alze.validacion.valor_esperado IS NULL;
--   COMMIT;
--   (Una hoja que se firmó después de este script ya no entra en la reversa; si eso importa,
--   restaurar el respaldo /root/avicola-cambio-20261221-f22/db-antes-f22-prod.dump.)
-- =====================================================================
BEGIN;
DO $$
DECLARE
    marca CONSTANT text := 'Lo que da la cuenta. valor_hallado: lo que dice el papel. '
                           'V2 y V3 corregidas por sql_f22b (21-dic-2026).';
    n int;
BEGIN
    IF col_description('alze.validacion'::regclass,
                       (SELECT attnum FROM pg_attribute
                         WHERE attrelid = 'alze.validacion'::regclass AND attname = 'valor_esperado'))
       IS NOT DISTINCT FROM marca THEN
        RAISE NOTICE 'sql_f22b ya aplicado: no se toca nada';
        RETURN;
    END IF;
    UPDATE alze.validacion v
       SET valor_esperado = v.valor_hallado, valor_hallado = v.valor_esperado
      FROM alze.reporte r
     WHERE r.reporte_id = v.reporte_id
       AND v.regla IN ('V2', 'V3')
       AND v.validacion_id <= 153017
       AND r.estado <> 'validado';
    GET DIAGNOSTICS n = ROW_COUNT;
    EXECUTE format('COMMENT ON COLUMN alze.validacion.valor_esperado IS %L', marca);
    RAISE NOTICE 'sql_f22b: % filas de V2 y V3 con la cuenta y el papel en su lugar', n;
END $$;
COMMIT;
