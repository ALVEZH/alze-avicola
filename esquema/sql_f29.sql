-- sql_f29.sql — «a+b» en piezas sueltas: la a es cajas sólo si es chica; y la regla de la suma y V14 vuelven, sólo para
-- las hojas que lee claude-opus-5-6 (31-dic-2026)
--
-- Por qué: F28 apagó la regla de la suma porque la medición contaba «a+b» como a MÁS b y el sistema como a CAJAS más b.
-- Revisado contra el Excel de Control de Producción (verdad.csv del 25-nov): en 151 casetas con «a+b» en un tipo y la a
-- de 10 o más, el Excel coincide con a más b piezas en 116 y con a cajas más b en NINGUNA. Con la a menor de 10, 4 a 3.
-- En producción había 219 casillas así (96 hojas), 189 con la a de 10 o más: inflaban el desglose por tipo (300 cajas
-- de roto). Medido con el CÓDIGO del sistema sobre las lecturas ya pagadas (_AGENT/herramientas/medir_con_codigo.py):
--   claude-opus-5-6, a siempre cajas, TOTAL escrito ......... 543 de 645 (84.2 %), control 97/99  <- producción con F28
--   claude-opus-5-6, a cajas si < 10, suma si no cuadra ...... 560 de 645 (86.8 %), control 99/99, 35 marcas V14
--   claude-opus-5-5 (el lector de antes), lo mismo ............ 503 contra 515: la suma EMPEORA con ese lector
-- Y volver a normalizar con la suma las 639 hojas guardadas (leídas por claude-opus-5 y 5-5) bajaba lo guardado de 632
-- a 592 casetas iguales al Excel. Por eso la suma vale sólo para las hojas cuya última lectura hizo un modelo de
-- normalizacion.suma_solo_con_lector (normalizador.regla_de_la_hoja), y V14 marca sólo donde cuenta la suma.
--
-- Qué hace
--   1. app.configuracion lectura.mas_a_es_cajas_si_menor_que = 10 (Interpretación). Vacío = la a es cajas siempre.
--   2. app.configuracion normalizacion.suma_solo_con_lector = claude-opus-5-6 (Reglas de negocio, PROPUESTO).
--   3. normalizacion.piezas_si_no_cuadra = suma_de_tipos, con su descripción al día (PROPUESTO: lo confirma Control
--      de Producción).
--   4. V14 activa otra vez.
--   El código anterior (F27) no lee ni el umbral ni la lista: con él la suma se aplicaría a todas las hojas y con la a
--   como cajas. Por eso esto se aplica DESPUÉS de publicar el código de F29, no antes (al revés que de costumbre), y
--   se comprueba el sello.
--
-- Idempotente: INSERT ... ON CONFLICT DO NOTHING y UPDATE con condición. Se corre como postgres.
--
-- Reversa (en este orden; deja lo de F28):
--   UPDATE app.regla_validacion SET activa=FALSE WHERE codigo='V14';
--   UPDATE app.configuracion SET valor='total_escrito' WHERE clave='normalizacion.piezas_si_no_cuadra';
--   DELETE FROM app.configuracion WHERE clave='normalizacion.suma_solo_con_lector';
--   DELETE FROM app.configuracion WHERE clave='lectura.mas_a_es_cajas_si_menor_que';

BEGIN;

INSERT INTO app.configuracion
  (clave, grupo, etiqueta, descripcion, valor, valor_default, tipo, nivel_edicion, requerido, orden)
VALUES
 ('lectura.mas_a_es_cajas_si_menor_que', 'Interpretación', '«a+b» en piezas sueltas: la a es cajas si es menor que',
  'En una casilla de piezas sueltas la granja escribe a veces «a+b». Si la a es menor que este número, se cuenta como '
  'a cajas más b piezas («3+67» = 3 cajas y 67 piezas, como en S03 y S04 desde agosto); si no, como a más b piezas '
  '(«310+108» = 418 piezas). Medido el 30-dic-2026 contra el Excel de Control de Producción: con la a de 10 o más, el '
  'Excel coincide con «a más b» en 116 de 151 casetas y con «a cajas» en ninguna. Vacío: la a es cajas siempre (la '
  'cuenta de antes)',
  '10', NULL, 'entero', 'root', FALSE, 12),
 ('normalizacion.suma_solo_con_lector', 'Reglas de negocio', 'Cuenta la suma de los tipos sólo en hojas leídas por',
  'Los modelos (separados por espacio) con los que vale la regla «suma_de_tipos» de normalizacion.piezas_si_no_cuadra: '
  'sólo en las hojas cuya última lectura hizo uno de ellos. Medido el 30-dic-2026 contra el Excel de Control de '
  'Producción: con claude-opus-5-6 la suma sube las casetas exactas de 543 a 560 de 645; con claude-opus-5-5 las baja '
  'de 515 a 503, porque esos lectores leían bien el TOTAL y erraban un tipo por pocas piezas. Si se cambia el lector '
  '(modelo.nombre), hay que medirlo antes de agregarlo aquí. Vacío: la suma no vale en ninguna hoja. PROPUESTO',
  'claude-opus-5-6', NULL, 'texto', 'root', FALSE, 20)
ON CONFLICT (clave) DO NOTHING;

UPDATE app.configuracion
   SET valor = 'suma_de_tipos', actualizado_en = now(), actualizado_por = NULL,
       descripcion =
  'Qué cuenta como producción de una caseta cuando todos sus tipos se leyeron y no suman el TOTAL que escribió la '
  'granja. «suma_de_tipos»: la suma de los tipos. «total_escrito»: el TOTAL, como hasta el 30-dic-2026. Con un tipo '
  'ilegible («?») cuenta el TOTAL escrito; sin TOTAL escrito, la suma; y un TOTAL que corrigió una persona manda '
  'siempre. Vale sólo en las hojas leídas por un modelo de normalizacion.suma_solo_con_lector, y cada caseta así lleva '
  'la marca V14 para mirarla contra la foto. PROPUESTO el 31-dic-2026 por la medición contra el Excel de Control de '
  'Producción (TEST-022). Depende de cómo se cuenta «a+b» (lectura.mas_a_es_cajas_si_menor_que): si ese parámetro se '
  'vacía, ésta debe volver a «total_escrito»'
 WHERE clave = 'normalizacion.piezas_si_no_cuadra' AND valor IS DISTINCT FROM 'suma_de_tipos';

UPDATE app.regla_validacion SET activa = TRUE WHERE codigo = 'V14' AND NOT activa;

COMMIT;

SELECT clave, valor FROM app.configuracion
 WHERE clave IN ('modelo.nombre', 'normalizacion.piezas_si_no_cuadra', 'normalizacion.suma_solo_con_lector',
               'lectura.mas_a_es_cajas_si_menor_que')
 ORDER BY clave;
SELECT codigo, activa FROM app.regla_validacion WHERE codigo = 'V14';
