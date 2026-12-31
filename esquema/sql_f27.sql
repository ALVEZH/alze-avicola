-- sql_f27.sql — Lector claude-opus-5-6 y piezas de la caseta cuando su TOTAL no es la suma de sus tipos (30-dic-2026)
--
-- Por qué: medición del 30-dic-2026 contra el Excel de Control de Producción (verdad.csv del 25-nov: 107 hojas,
-- 645 casetas, total de piezas por caseta). Conocimiento: _AGENT/conocimiento/lectura-vs-excel-2026-12-30.md.
--   claude-opus-5-5 (el de hoy) ............ 515 exactas (79.8 %)
--   claude-opus-5-6 ........................ 543 (84.2 %), mismo precio por ficha
--   claude-opus-5-6 + suma de los tipos .... 561 (87.0 %), y 99 de 99 en las hojas de control
--
-- Qué hace
--   1. modelo.nombre: claude-opus-5-5 -> claude-opus-5-6, y la lista de opciones de la pantalla trae los modelos que
--      de verdad se pueden elegir (antes ofrecía claude-opus-5 y claude-sonnet-5, y no el que estaba puesto). Sólo
--      cambia el valor si sigue en claude-opus-5-5: si alguien ya puso otro, se respeta.
--   2. app.configuracion normalizacion.piezas_si_no_cuadra (Reglas de negocio): qué cuenta cuando todos los tipos de
--      una caseta se leyeron y no suman el TOTAL escrito. Se siembra «suma_de_tipos» (PROPUESTO, lo confirma Control
--      de Producción); el valor por omisión es «total_escrito», el comportamiento de siempre.
--   3. app.regla_validacion V14 «Tipos contra TOTAL de la caseta», de origen «papel» (ámbar, detiene la firma): marca
--      la caseta para mirarla contra la foto. Se apaga o se cambia desde Validaciones, sin publicar.
--   El código anterior no lee el parámetro ni corre V14 (su lista de reglas está en el código): aplicar esto antes
--   de publicar el código nuevo sólo cambia el modelo, que el código anterior ya acepta.
--
-- Se corre como postgres. Idempotente: la segunda corrida no cambia nada (UPDATE con condición, INSERT ... ON
-- CONFLICT DO NOTHING).
--
-- Reversa (en este orden):
--   UPDATE app.configuracion SET valor='claude-opus-5-5', actualizado_en=now(), actualizado_por=NULL
--    WHERE clave='modelo.nombre' AND valor='claude-opus-5-6';
--   UPDATE app.configuracion SET opciones='claude-opus-5|claude-sonnet-5' WHERE clave='modelo.nombre';
--   DELETE FROM app.configuracion WHERE clave='normalizacion.piezas_si_no_cuadra';
--   DELETE FROM alze.validacion WHERE regla='V14';
--   DELETE FROM app.regla_validacion WHERE codigo='V14';
--   Sin el parámetro, el código nuevo vuelve solo al TOTAL escrito; sin la regla, no corre V14. Las hojas ya
--   normalizadas con la suma se vuelven a normalizar con:  python normalizador.py <reporte_id> ...

BEGIN;

UPDATE app.configuracion
   SET opciones = 'claude-opus-5-6|claude-opus-5-5|claude-opus-5|claude-sonnet-5'
 WHERE clave = 'modelo.nombre'
   AND opciones IS DISTINCT FROM 'claude-opus-5-6|claude-opus-5-5|claude-opus-5|claude-sonnet-5';

UPDATE app.configuracion
   SET valor = 'claude-opus-5-6', actualizado_en = now(), actualizado_por = NULL
 WHERE clave = 'modelo.nombre' AND valor = 'claude-opus-5-5';

INSERT INTO app.configuracion
  (clave, grupo, etiqueta, descripcion, valor, valor_default, tipo, opciones, nivel_edicion, requerido, orden)
VALUES
 ('normalizacion.piezas_si_no_cuadra', 'Reglas de negocio',
  'Piezas de la caseta cuando su TOTAL no es la suma de sus tipos',
  'Qué cuenta como producción de una caseta cuando todos sus tipos se leyeron y no suman el TOTAL que escribió la '
  'granja. «suma_de_tipos»: la suma de los tipos. «total_escrito»: el TOTAL, como hasta el 30-dic-2026. Con un tipo '
  'ilegible («?») cuenta el TOTAL escrito; sin TOTAL escrito, la suma; y un TOTAL que corrigió una persona manda '
  'siempre. PROPUESTO el 30-dic-2026 por la medición contra el Excel de Control de Producción (107 hojas, 645 '
  'casetas): donde no cuadran, el Excel coincide con la suma 35 veces y con el TOTAL 4. Cada caseta así lleva la '
  'marca V14 para mirarla contra la foto. Sólo sirve con un lector que lea bien los tipos: con claude-opus-5-5 la '
  'suma empeoraba el resultado',
  'suma_de_tipos', 'total_escrito', 'opcion', 'suma_de_tipos|total_escrito', 'root', FALSE, 19)
ON CONFLICT (clave) DO NOTHING;

INSERT INTO app.regla_validacion
  (codigo, nombre, descripcion, formula, bloque, nivel, activa, parametros, es_sistema, orden, que_hacer, origen)
VALUES
 ('V14', 'Tipos contra TOTAL de la caseta',
  'En cada caseta, la suma de sus tipos (bueno, roto, manchado, frágil, yema, B1 y extra) contra el TOTAL que '
  'escribió la granja en ese renglón. Sólo se compara cuando todo se leyó: una casilla «?» ya lleva su marca de '
  'lectura. Un TOTAL que corrigió una persona no se vuelve a marcar. Cuál de los dos cuenta para la producción lo '
  'dice Configuración → Reglas de negocio (normalizacion.piezas_si_no_cuadra)',
  'suma(tipos de la caseta) = TOTAL escrito de la caseta', 'produccion', 'error', TRUE, '{}'::jsonb, TRUE, 57,
  'Mira la foto. Si una casilla se leyó mal, escríbela como dice el papel; si la granja escribió así el TOTAL, '
  'cierra la marca con esa causa.',
  'papel')
ON CONFLICT (codigo) DO NOTHING;

COMMIT;

SELECT clave, valor, opciones FROM app.configuracion
 WHERE clave IN ('modelo.nombre', 'normalizacion.piezas_si_no_cuadra') ORDER BY clave;
SELECT codigo, nivel, activa, origen, orden FROM app.regla_validacion WHERE codigo = 'V14';
