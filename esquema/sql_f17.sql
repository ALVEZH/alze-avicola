-- sql_f17.sql — cotejo en la grilla y cierre de semana contra el estándar (30-nov-2026)
--
-- Victor: «debes tener la grilla para que el usuario lo edite, pueda ver la imagen en emergente y
-- que al pasar el mouse o posicionarse en el dato con duda se le diga qué es lo que pasa… hay un
-- estándar de la raza para validar por sección si estamos por encima, en línea o por debajo… y
-- reportes que hay que hacer para consultar en la aplicación».
--
--  1. alze.validacion: cada duda dice a qué celda apunta (bloque, renglón, campo). Antes sólo traía
--     «entidad» en texto libre y la pantalla no podía marcar la celda. Se rellenan las R5 y V12 que
--     ya existen leyendo su entidad; las del motor se rellenan al revalidar.
--  2. app.regla_validacion.que_hacer: el texto para quien coteja, editable en Catálogos → Validaciones.
--  3. cotejo.ayuda_ilegible: el texto de una celda «?».
--  4. Menú «Cierre de semana» en Reporte y cierre.semanas_historico.
--
-- Idempotente. Reversa:
--   ALTER TABLE alze.validacion DROP COLUMN bloque, DROP COLUMN fila_etiqueta, DROP COLUMN campo;
--   ALTER TABLE app.regla_validacion DROP COLUMN que_hacer;
--   DELETE FROM app.configuracion WHERE clave IN ('cotejo.ayuda_ilegible','cierre.semanas_historico');
--   DELETE FROM app.menu_entrada WHERE clave='cierre';

ALTER TABLE alze.validacion
  ADD COLUMN IF NOT EXISTS bloque        TEXT,
  ADD COLUMN IF NOT EXISTS fila_etiqueta TEXT,
  ADD COLUMN IF NOT EXISTS campo         TEXT;
COMMENT ON COLUMN alze.validacion.bloque IS
 'A qué bloque de la hoja apunta la duda: produccion, existencia, alimento, envases. NULL = al reporte entero';
COMMENT ON COLUMN alze.validacion.fila_etiqueta IS
 'Etiqueta del renglón (caseta, TOTAL, tipo de envase) tal como la trae la capa cruda. NULL = al bloque entero';
COMMENT ON COLUMN alze.validacion.campo IS
 'Columna de la capa cruda a la que apunta. NULL = al renglón entero';

-- R5: entidad «<bloque> · renglón <fila>» y el campo va entre «» en el mensaje
UPDATE alze.validacion
   SET bloque = split_part(entidad, ' · renglón ', 1),
       fila_etiqueta = split_part(entidad, ' · renglón ', 2),
       campo = NULLIF(substring(mensaje FROM '«([^»]+)»'), '(renglón completo)')
 WHERE regla = 'R5' AND bloque IS NULL AND entidad LIKE '% · renglón %';

-- V12: entidad «caseta <etiqueta>», siempre del bloque de existencia
UPDATE alze.validacion
   SET bloque = 'existencia', fila_etiqueta = substring(entidad FROM '^caseta (.+)$')
 WHERE regla = 'V12' AND bloque IS NULL AND entidad LIKE 'caseta %';

CREATE INDEX IF NOT EXISTS validacion_reporte_bloque_idx ON alze.validacion (reporte_id, bloque, fila_etiqueta);

ALTER TABLE app.regla_validacion ADD COLUMN IF NOT EXISTS que_hacer TEXT;
COMMENT ON COLUMN app.regla_validacion.que_hacer IS
 'Lo que ve quien coteja al pararse en la celda marcada: qué hacer, en su idioma. Editable en Catálogos → Validaciones';

UPDATE app.regla_validacion r SET que_hacer = v.q
  FROM (VALUES
   ('V1',  'Revisa en la foto existencia inicial, entradas, mortalidad, salidas y final de esta caseta: una de las cinco está mal leída. Corrige la que no diga lo que dice el papel.'),
   ('V2',  'Compara el renglón TOTAL de esta columna contra la foto y después cada caseta. Si el papel suma distinto, se deja como dice el papel y se anota en el cotejo.'),
   ('V3',  'El % escrito a mano no sale de las piezas leídas. Revisa cajas y restos de la caseta contra la foto; el % se recalcula solo.'),
   ('V4',  'Revisa el silo en la foto: inicial + entrada − consumo tiene que dar el final.'),
   ('V5',  'Compara el consumo de cada caseta contra lo que salió de los silos; alguna cifra del bloque de alimento está mal leída.'),
   ('V6',  'Revisa en la foto inicial, recibido, consumo y final de este envase: inicial + recibido − consumo tiene que dar el final.'),
   ('V7',  'La existencia inicial de hoy debe ser la final de ayer. Revisa cuál de las dos hojas está mal leída; si la de ayer ya está firmada, corrige la de hoy.'),
   ('V8',  'Revisa la edad en la foto (semanas + día). Si el papel la trae mal, se deja como está y se anota en el cotejo.'),
   ('V8b', 'La edad de esta caseta no cuadra con la de otras hojas: revisa la edad contra la foto.'),
   ('V9',  'Hay más aves que la capacidad registrada de la caseta: revisa la existencia final. Si la cifra es real, la capacidad se corrige en Catálogos → Casetas.'),
   ('V10', 'Hay una caseta con cero aves y % de mortalidad: revisa existencia inicial y mortalidad contra la foto.'),
   ('V11', 'Una existencia final negativa es una celda mal leída: revisa el renglón entero contra la foto.'),
   ('V12', 'Esta caseta no está en el censo de parvadas, así que sus datos no entran a ningún reporte. Revisa la etiqueta de la caseta; si es una caseta nueva, se da de alta en Catálogos → Parvadas.'),
   ('V13', 'Parece que el resto quedó en la columna de cajas (o al revés). Escribe cajas y restos como los trae el papel.'),
   ('R4',  'Yema, B1 y Extra suelen venir corridos un renglón: compara el bloque derecho contra la foto renglón por renglón.'),
   ('R5',  'Las dos lecturas vieron distinto esta celda. Escribe lo que dice la foto; si en el papel está vacía, déjala vacía.')
  ) AS v(codigo, q)
 WHERE r.codigo = v.codigo AND r.que_hacer IS NULL;

INSERT INTO app.configuracion
  (clave,grupo,etiqueta,descripcion,valor,valor_default,tipo,nivel_edicion,requerido,orden)
VALUES
 ('cotejo.ayuda_ilegible','Cotejo','Qué dice una celda ilegible',
  'El texto que ve quien coteja al pararse en una celda marcada «?» (la lectura vio tinta y no pudo leerla)',
  NULL,'La lectura no pudo leer esta celda. Escribe lo que dice la foto; si en el papel está vacía, déjala vacía y cuenta como 0.',
  'texto','operador',FALSE,80),
 ('cierre.semanas_historico','Indicadores','Semanas del resumen por semana',
  'Cuántas semanas hacia atrás, contando la consultada, muestra el resumen por semana del Cierre de semana',
  NULL,'8','entero','operador',FALSE,92)
ON CONFLICT (clave) DO NOTHING;

INSERT INTO app.menu_entrada (clave, grupo, grupo_orden, texto, ruta, permiso, orden)
VALUES ('cierre', 'Reporte', 5, 'Cierre de semana', '/cierre', 'reportes.ver', 2)
ON CONFLICT (clave) DO NOTHING;

SELECT 'validacion sin destino' AS que, regla, count(*) FROM alze.validacion
 WHERE regla IN ('R5','V12') AND bloque IS NULL GROUP BY regla
UNION ALL
SELECT 'reglas sin que_hacer', 'todas', count(*) FROM app.regla_validacion WHERE que_hacer IS NULL
UNION ALL
SELECT 'menu cierre', clave, 1 FROM app.menu_entrada WHERE clave='cierre';
