-- sql_f13.sql — casetas que la hoja trae a diario y el censo no tenía (13-nov-2026, tarde)
--
-- Carear contra el Excel de Control de Producción (19-oct a 12-nov) mostró que S06 trae 9
-- casetas y el censo tenía 5 (faltan 6, 7, 8 y 9: 22 hojas cada una sin sumar), y S08 trae
-- 5 y el censo tenía 4 (falta la 5: 17 hojas). La entrega del 2-nov ya lo pedía como
-- «lo que sigue»; nadie lo dio de alta. Las fechas de nacimiento salen de la edad del
-- Excel al 10-nov (semanas.días); la capacidad es la de sus hermanas de sección.
-- Idempotente. Reversa:
--   DELETE FROM alze.fact_produccion WHERE parvada_id IN (SELECT parvada_id FROM alze.parvada WHERE observaciones LIKE 'Alta 13-nov-2026%');
--   DELETE FROM alze.fact_existencia WHERE parvada_id IN (SELECT parvada_id FROM alze.parvada WHERE observaciones LIKE 'Alta 13-nov-2026%');
--   DELETE FROM alze.parvada WHERE observaciones LIKE 'Alta 13-nov-2026%';
--   DELETE FROM alze.dim_caseta WHERE caseta_id IN ('S06-C6','S06-C7','S06-C8','S06-C9','S08-C5');
--   y reprocesar las hojas de S06 y S08 (interprete.reprocesar).

INSERT INTO alze.dim_caseta (caseta_id,unidad_id,caseta,capacidad_aves) VALUES
  ('S06-C6','S06','6',18000),
  ('S06-C7','S06','7',18000),
  ('S06-C8','S06','8',18000),
  ('S06-C9','S06','9',18000),
  ('S08-C5','S08','5',7000)
ON CONFLICT (caseta_id) DO NOTHING;

INSERT INTO alze.parvada (parvada_id,caseta_id,etiqueta_reporte,raza,fecha_nacimiento,edad_ref,fecha_edad_ref,
                          aves_existencia_ref,estado,origen,estado_dato,observaciones) VALUES
  ('S06-C6-20260129','S06-C6','6','hyline_w80','2026-01-29','40.5','2026-11-10',16052,'postura','deducido','provisional',
   'Alta 13-nov-2026 desde el Excel de Control de Producción: la hoja la trae a diario y el censo no la tenía (22 hojas de S06 / 17 de S08 entre el 19-oct y el 12-nov sin sumar). Edad y aves al 10-nov del Excel; raza la de sus hermanas'),
  ('S06-C7-20260202','S06-C7','7','hyline_w80','2026-02-02','40.1','2026-11-10',16102,'postura','deducido','provisional',
   'Alta 13-nov-2026 desde el Excel de Control de Producción: la hoja la trae a diario y el censo no la tenía (22 hojas de S06 / 17 de S08 entre el 19-oct y el 12-nov sin sumar). Edad y aves al 10-nov del Excel; raza la de sus hermanas'),
  ('S06-C8-20260504','S06-C8','8','hyline_w80','2026-05-04','27.1','2026-11-10',17769,'postura','deducido','provisional',
   'Alta 13-nov-2026 desde el Excel de Control de Producción: la hoja la trae a diario y el censo no la tenía (22 hojas de S06 / 17 de S08 entre el 19-oct y el 12-nov sin sumar). Edad y aves al 10-nov del Excel; raza la de sus hermanas'),
  ('S06-C9-20260504','S06-C9','9','hyline_w80','2026-05-04','27.1','2026-11-10',13848,'postura','deducido','provisional',
   'Alta 13-nov-2026 desde el Excel de Control de Producción: la hoja la trae a diario y el censo no la tenía (22 hojas de S06 / 17 de S08 entre el 19-oct y el 12-nov sin sumar). Edad y aves al 10-nov del Excel; raza la de sus hermanas'),
  ('S08-C5-20260311','S08-C5','5','bovans_brown','2026-03-11','34.6','2026-11-10',5023,'postura','deducido','provisional',
   'Alta 13-nov-2026 desde el Excel de Control de Producción: la hoja la trae a diario y el censo no la tenía (22 hojas de S06 / 17 de S08 entre el 19-oct y el 12-nov sin sumar). Edad y aves al 10-nov del Excel; raza la de sus hermanas')
ON CONFLICT (parvada_id) DO NOTHING;

SELECT c.unidad_id, c.caseta, p.parvada_id, p.fecha_nacimiento, p.aves_existencia_ref
  FROM alze.dim_caseta c JOIN alze.parvada p USING (caseta_id)
 WHERE c.caseta_id IN ('S06-C6','S06-C7','S06-C8','S06-C9','S08-C5') ORDER BY 1,2;
