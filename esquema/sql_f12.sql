-- sql_f12.sql — lo que enseñó carear las lecturas contra el Excel de Control de Producción (13-nov-2026)
--
--  1. V13 «Cajas verosímiles»: una caseta no puede traer en un tipo más cajas que el tope ni
--     restos de más de una caja sin la forma «a+b». La hoja 26-11-04-S01 (foto borrosa, TOTAL
--     ilegible) metió los restos en la columna de cajas y dio 2.2 millones de piezas en un día.
--  2. lectura.pistas: texto que se agrega a las instrucciones del lector. Se siembra con los
--     patrones medidos el 13-nov; Control de Producción lo edita desde Configuración.
--
-- Idempotente (ON CONFLICT DO NOTHING). Reversa:
--   DELETE FROM app.regla_validacion WHERE codigo='V13';
--   DELETE FROM app.configuracion WHERE clave='lectura.pistas';

INSERT INTO app.regla_validacion
  (codigo,nombre,descripcion,formula,bloque,nivel,activa,parametros,es_sistema,orden)
VALUES ('V13','Cajas verosímiles',
 'En una caseta ningún tipo de huevo puede traer más cajas que el tope (cajas_max_tipo) ni restos de más de una caja sin la forma «a+b». Cuando pasa, la lectura metió los restos en la columna de cajas o leyó un renglón corrido: la celda se señala para corregirla contra la foto',
 'cajas_tipo <= cajas_max_tipo y restos < piezas_por_caja','produccion','error',TRUE,
 '{"cajas_max_tipo": 150}'::jsonb,TRUE,14)
ON CONFLICT (codigo) DO NOTHING;

INSERT INTO app.configuracion
  (clave,grupo,etiqueta,descripcion,valor,valor_default,tipo,nivel_edicion,requerido,orden)
VALUES
 ('lectura.pistas','Interpretación','Pistas para el lector',
  'Texto que se agrega a las instrucciones del modelo al leer cada hoja. Aquí se escriben los errores que Control de Producción ve repetirse (qué dígito se confunde, qué columna se corre). Sembrado el 13-nov-2026 con lo que enseñó carear las lecturas contra el Excel de producción',
  NULL,
  '- En cajas, el 7 manuscrito se parece al 2 (57 se ha leído 52) y el 4 al 9: cuando dudes, comprueba contra el TOTAL de piezas y el % de postura del renglón.
- Las cajas de ROTO, MANCHADO, FRÁGIL y YEMA son pocas (casi siempre de 0 a 9). Un número de tres cifras en una columna de CAJAS es el RESTO de al lado: no lo pongas en cajas.
- La columna TOTAL es la del borde derecho: si la foto la corta o la tapa, deja «?» en TOTAL; nunca la reconstruyas sumando.
- Los renglones van apretados: comprueba que cada TOTAL es del mismo renglón que su caseta (la existencia de aves del renglón ayuda: el % de postura debe quedar entre 60 y 100).',
  'texto','operador',FALSE,9)
ON CONFLICT (clave) DO NOTHING;

SELECT codigo, nivel, activa, parametros FROM app.regla_validacion WHERE codigo='V13';
SELECT clave, length(coalesce(valor,valor_default)) AS largo FROM app.configuracion WHERE clave='lectura.pistas';

--  3. Las correcciones que vienen de carear contra el Excel de Control de Producción llevan su
--     propio origen, para distinguirlas de las que hace una persona en pantalla.
--     Reversa: volver a la lista de tres valores (claude, control_produccion, campo).
ALTER TABLE alze.correccion DROP CONSTRAINT IF EXISTS correccion_origen_check;
ALTER TABLE alze.correccion ADD CONSTRAINT correccion_origen_check
  CHECK (origen = ANY (ARRAY['claude'::text, 'control_produccion'::text, 'campo'::text,
                             'excel_control_produccion'::text]));
SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conname='correccion_origen_check';

--  4. V13 con dos topes (13-nov-2026, misma tarde): cajas_max_tipo para los tipos chicos y
--     holgura_aves_pct para el bueno y el TOTAL, que no pueden pasar de las aves de la caseta.
--     Un tope fijo de 150 acusaba a S09 y S11 (220 y 260 cajas legítimas). Idempotente.
UPDATE app.regla_validacion SET parametros = '{"cajas_max_tipo": 60, "holgura_aves_pct": 10}'::jsonb,
  descripcion = 'Los tipos chicos (roto, manchado, frágil, yema, B1, extra) no traen más cajas que cajas_max_tipo; el bueno y el TOTAL no pueden pasar de lo que ponen las aves de la caseta (una pieza por ave al día, más holgura_aves_pct). Los restos de un tipo no llegan a una caja salvo con la forma «a+b». Cuando pasa, la lectura metió los restos en la columna de cajas o leyó un renglón corrido: la celda se señala para corregirla contra la foto'
  WHERE codigo='V13' AND parametros->>'cajas_max_tipo' = '150';
SELECT codigo, parametros FROM app.regla_validacion WHERE codigo='V13';

--  5. V13: el tope es físico para todos los tipos (aves de la caseta) y los restos sólo acusan
--     pasadas restos_max_cajas cajas (S11 escribe 500 piezas sueltas de bueno a diario). Idempotente.
UPDATE app.regla_validacion SET parametros = parametros || '{"restos_max_cajas": 3}'::jsonb
  WHERE codigo='V13' AND NOT (parametros ? 'restos_max_cajas');
SELECT codigo, parametros FROM app.regla_validacion WHERE codigo='V13';
