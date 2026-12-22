-- sql_f25.sql — Resúmenes de la mañana por WhatsApp y tareas nocturnas (plan de alertas, fase 5, W47, 22-dic-2026)
--
-- Que quien coteja sepa cada mañana cuántas hojas lo esperan y qué falta para firmarlas, y que Dirección reciba los
-- patrones nuevos y la última huella de la bitácora, sin abrir la plataforma.
--
--   1. Dos alertas nuevas, APAGADAS y sin destinatario (encenderlas y a quién llegan lo decide Victor, DEC-018):
--        resumen_cotejo     «Hojas por firmar», para quien coteja. Umbral: días hacia atrás (7).
--        resumen_direccion  «Resumen para Dirección»: patrones nuevos de las secciones encendidas y la bitácora.
--      Las dos a partir de las 08:00: con el silencio de 21:00 salen entre 08:00 y 21:00.
--   2. Parámetros: alertas.url_base (la liga que se toca desde el celular), alertas.grupos_permitidos (vacío: a ningún
--      grupo; el de las granjas nunca, lo impide el código) y alertas.reintentos (3).
--   3. Dos tareas nocturnas ENCENDIDAS, porque sólo leen y escriben en sus propias tablas (TODO W54 y W51):
--        medir_patrones      05:30 (hora de México): mide los patrones hasta ayer.
--        verificar_bitacora  05:00: recorre la cadena de la bitácora; si no cuadra, la corrida queda en error.
--      «Revisar alertas» NO se enciende aquí: con ella apagada nada sale, y la pantalla lo avisa al encender una alerta.
--   4. Limpia «111, 222» de hojas_sin_cotejar: lo dejó una prueba vieja (test_f15) y no es un número de nadie.
--
-- Idempotente: correrlo dos veces no cambia nada la segunda (ON CONFLICT DO NOTHING; el UPDATE sólo toca ese valor).
--
-- REVERSA (sólo deshace lo que este script creó):
--   DELETE FROM app.alerta_enviada WHERE alerta_id IN ('resumen_cotejo','resumen_direccion');
--   DELETE FROM app.alerta WHERE alerta_id IN ('resumen_cotejo','resumen_direccion');
--   DELETE FROM app.configuracion WHERE clave IN ('alertas.url_base','alertas.grupos_permitidos','alertas.reintentos');
--   DELETE FROM app.tarea_corrida WHERE tarea_id IN ('medir_patrones','verificar_bitacora');
--   DELETE FROM app.tarea WHERE tarea_id IN ('medir_patrones','verificar_bitacora');
--   (El «111, 222» no se repone: no era un destinatario.)

BEGIN;

INSERT INTO app.alerta (alerta_id, nombre, descripcion, activa, umbral, orden, hora, tipo, plantilla) VALUES
 ('resumen_cotejo', 'Hojas por firmar (para quien coteja)',
  'Cada mañana: las hojas de los últimos días que esperan firma, por sección y con lo que falta para firmarlas; las '
  'secciones que ayer no mandaron hoja; y cuántas de otras fechas siguen pendientes. Usa el mismo conteo que la '
  'bandeja. Si no hay nada pendiente, no manda nada. Umbral: cuántos días hacia atrás (7 si se deja vacío)',
  FALSE, '7', 16, '08:00', 'resumen', NULL),
 ('resumen_direccion', 'Resumen para Dirección',
  'Cada mañana: los patrones nuevos de las secciones encendidas en el panel de patrones, con su medida y sin nombres '
  'de personas, y la bitácora verificada con su última huella, que así queda guardada fuera del sistema. Sale aunque '
  'no haya patrones nuevos, por la huella',
  FALSE, NULL, 17, '08:00', 'resumen', NULL)
ON CONFLICT (alerta_id) DO NOTHING;

INSERT INTO app.configuracion
  (clave, grupo, etiqueta, descripcion, valor, valor_default, tipo, nivel_edicion, requerido, orden)
VALUES
 ('alertas.url_base', 'Alertas', 'Dirección del sitio para las ligas',
  'Con ella los mensajes llevan una liga que se toca desde el celular (por ejemplo a la bandeja de hojas). Vacío: la '
  'liga va sin dominio', 'https://avicola.uaalze.com', 'https://avicola.uaalze.com', 'texto', 'root', FALSE, 6),
 ('alertas.grupos_permitidos', 'Alertas', 'Grupos permitidos',
  'Grupos de WhatsApp (su jid, separados por coma) a los que una alerta puede llegar. Vacío: a ningún grupo, sólo a '
  'números. El grupo donde las granjas mandan sus fotos nunca, aunque se escriba aquí', '', '', 'texto', 'root',
  FALSE, 7),
 ('alertas.reintentos', 'Alertas', 'Reintentos de un aviso que no se entregó',
  'Cuántas veces se vuelve a intentar un aviso que el bot no pudo entregar antes de dejarlo y marcarlo para revisar '
  'el bot', '3', '3', 'entero', 'operador', FALSE, 8)
ON CONFLICT (clave) DO NOTHING;

INSERT INTO app.tarea (tarea_id, nombre, descripcion, activa, modo, horas, orden) VALUES
 ('verificar_bitacora', 'Verificar la bitácora',
  'Recorre la bitácora renglón por renglón y comprueba que nadie la haya cambiado ni le haya quitado renglones de en '
  'medio. Si no cuadra, la corrida queda en error con el renglón donde se rompió. Sólo lee',
  TRUE, 'horas', '05:00', 3),
 ('medir_patrones', 'Medir patrones',
  'Mide los patrones a revisar hasta ayer, igual que «Medir ahora» del panel. Sólo escribe en las tablas de patrones; '
  'arriba sólo se ven los de las secciones encendidas',
  TRUE, 'horas', '05:30', 4)
ON CONFLICT (tarea_id) DO NOTHING;

UPDATE app.alerta SET destino = NULL, destinos = NULL
 WHERE alerta_id = 'hojas_sin_cotejar' AND (destinos = '111, 222' OR destino = '111, 222');

COMMIT;
