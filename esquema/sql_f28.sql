-- sql_f28.sql — Se apaga la regla de la suma y V14 de F27 (30-dic-2026, mismo día). El lector claude-opus-5-6 se queda.
--
-- Por qué: la medición que justificó la regla («cuenta la suma de los tipos cuando no cuadra con el TOTAL») leía
-- «a+b» en las piezas sueltas como a MÁS b. El normalizador y el validador de producción lo leen como a CAJAS más b
-- piezas. Recalculado con la cuenta de producción (_AGENT/conocimiento/lectura-vs-excel-2026-12-30.md, sección 7):
--   claude-opus-5-6, TOTAL escrito ...... 543 de 645 casetas (84.2 %)   <- lo que queda en producción
--   claude-opus-5-6, suma de los tipos .. 444 de 645 (68.8 %)           <- la regla empeoraba 99 casetas
-- V14 usa la misma cuenta: marcaría como «no cuadra» casetas donde la granja escribió «310+108» queriendo decir
-- 418 piezas. Se descubrió antes de que entrara una sola lectura nueva: 0 marcas V14 y 0 interpretaciones desde el
-- despliegue de F27 (02:54 UTC).
--
-- Qué hace
--   1. normalizacion.piezas_si_no_cuadra = 'total_escrito' (el comportamiento de siempre). El parámetro se queda,
--      con su descripción corregida: vuelve a servir cuando se resuelva qué significa «a+b» (TODO W69).
--   2. V14 queda inactiva. Se vuelve a encender desde Validaciones cuando la cuenta de «a+b» esté resuelta.
--
-- Idempotente: los UPDATE llevan condición; la segunda corrida no cambia nada. Se corre como postgres.
--
-- Reversa (vuelve a F27 tal como se publicó; NO se recomienda mientras W69 siga abierta):
--   UPDATE app.configuracion SET valor='suma_de_tipos' WHERE clave='normalizacion.piezas_si_no_cuadra';
--   UPDATE app.regla_validacion SET activa=TRUE WHERE codigo='V14';

BEGIN;

UPDATE app.configuracion
   SET valor = 'total_escrito', actualizado_en = now(), actualizado_por = NULL,
       descripcion =
  'Qué cuenta como producción de una caseta cuando todos sus tipos se leyeron y no suman el TOTAL que escribió la '
  'granja. «total_escrito»: el TOTAL (lo de siempre). «suma_de_tipos»: la suma de los tipos. NO SE USA la suma '
  'mientras no se resuelva qué significa «a+b» en las piezas sueltas (TODO W69): el sistema lo cuenta como a cajas '
  'más b piezas y varias granjas lo escriben como a más b piezas; con esa diferencia la suma empeoraba 99 de 645 '
  'casetas (medido el 30-dic-2026). Con un tipo ilegible («?») cuenta el TOTAL; sin TOTAL escrito, la suma; un TOTAL '
  'que corrigió una persona manda siempre'
 WHERE clave = 'normalizacion.piezas_si_no_cuadra' AND valor IS DISTINCT FROM 'total_escrito';

UPDATE app.regla_validacion SET activa = FALSE
 WHERE codigo = 'V14' AND activa;

COMMIT;

SELECT clave, valor FROM app.configuracion WHERE clave IN ('modelo.nombre', 'normalizacion.piezas_si_no_cuadra')
 ORDER BY clave;
SELECT codigo, activa FROM app.regla_validacion WHERE codigo = 'V14';
