-- sql_f26.sql — Recorrido guiado de la pantalla de cotejo (plan de alertas, fase 6, 21-dic-2026, TODO W47)
--
-- Qué hace
--   1. app.recorrido_paso: los pasos del recorrido «¿Cómo se usa?» de cada pantalla, con su título y su texto.
--      Editable en Catálogos → Recorrido guiado, sin publicar nada. «Dónde se detiene» es un nombre de una lista fija
--      (centro, faltan, colores, casilla, foto, historia, firma) que la pantalla traduce al lugar; si ese lugar no
--      existe en la hoja que se está viendo (por ejemplo una hoja ya firmada no tiene candado), el paso sale al centro.
--      En el texto, {lectura}, {papel}, {rango} y {firma} se pintan con la figura, el color y el nombre que tengan en
--      Catálogos → Colores de las marcas: los colores tienen una sola fuente.
--   2. app.configuracion ayuda.recorrido_solo: si el recorrido se abre solo la primera vez que cada persona entra al
--      cotejo (y otra vez cuando alguien cambia sus textos). Con «no», sólo se abre con el botón.
--   3. app.alerta.permiso y app.tarea.permiso: el permiso que pide cada una además del de su pantalla (vacío = basta el
--      de la pantalla). El resumen de Dirección pide patrones.ver; medir los patrones y verificar la bitácora piden
--      patrones.configurar. Lo que vigila al cotejo no lo lee ni lo maneja quien coteja (prueba como usuario, 21-dic).
--      El código anterior lee estas tablas con SELECT *: una columna de más no le cambia nada. Se aplica ANTES de
--      publicar el código nuevo.
--
-- Se corre como postgres (la tabla queda de avicola, como las demás). Idempotente: la segunda corrida no cambia nada
-- (los INSERT llevan ON CONFLICT DO NOTHING).
--
-- Reversa (en este orden):
--   ALTER TABLE app.alerta DROP COLUMN IF EXISTS permiso; ALTER TABLE app.tarea DROP COLUMN IF EXISTS permiso;
--   DELETE FROM app.configuracion WHERE clave='ayuda.recorrido_solo';
--   DROP TABLE IF EXISTS app.recorrido_paso;
--   El código anterior no lee ninguna de las dos; el código nuevo sin la tabla no ofrece el botón y la hoja sigue igual.

BEGIN;

CREATE TABLE IF NOT EXISTS app.recorrido_paso (
    pantalla       text NOT NULL CHECK (pantalla ~ '^[a-z_]+$'),
    orden          smallint NOT NULL CHECK (orden > 0),
    donde          text NOT NULL DEFAULT 'centro'
                   CHECK (donde IN ('centro','faltan','colores','casilla','foto','historia','firma')),
    titulo         text NOT NULL CHECK (length(trim(titulo)) > 0),
    texto          text NOT NULL CHECK (length(trim(texto)) > 0),
    activo         boolean NOT NULL DEFAULT true,
    actualizado_en timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (pantalla, orden)
);
ALTER TABLE app.recorrido_paso OWNER TO avicola;
COMMENT ON TABLE app.recorrido_paso IS 'Pasos del recorrido guiado «¿Cómo se usa?» de cada pantalla (plan de alertas, fase 6, 21-dic-2026). Los textos se editan en Catálogos.';

INSERT INTO app.recorrido_paso (pantalla, orden, donde, titulo, texto) VALUES
 ('cotejo', 1, 'centro', 'Cómo se coteja una hoja',
  'Aquí se compara la foto de la hoja contra lo que leyó la máquina, se corrige lo que haga falta y al final se firma. '
  'Nada de lo que ves es real hasta que se firma. Son siete pasos: puedes cerrar este recorrido cuando quieras y '
  'volver a abrirlo con el botón **¿Cómo se usa?**.'),
 ('cotejo', 2, 'faltan', 'Lo que falta para firmar',
  'El número con candado {firma} es cuántos puntos hay que resolver antes de poder firmar esta hoja. Cuando llega a '
  '0 dice **nada detiene la firma**. Cada punto está pintado en su casilla.'),
 ('cotejo', 3, 'colores', 'Cada color dice de dónde viene la duda',
  '{lectura}: la máquina no está segura de lo que leyó; se resuelve mirando la foto y no cuenta contra nadie. '
  '{papel}: las lecturas coinciden, pero la hoja no cuadra consigo misma (un renglón contra su total, la existencia '
  'contra la de ayer). {rango}: cuadra, pero el número se sale de lo posible o de lo normal; se confirma con la foto '
  'y no detiene la firma. Una casilla lleva un solo color: el primero de esta lista. En gris, «No se pudo comprobar»: '
  'faltó el dato con qué comparar (por ejemplo, la hoja del día anterior); no detiene la firma.'),
 ('cotejo', 4, 'casilla', 'Resolver una casilla marcada',
  'Párate en la casilla (o pasa el mouse): dice qué se midió, contra qué y qué hacer. Si la foto dice otra cosa, '
  'escribe el número y guarda: la marca se cierra sola y quedan el valor de antes y el de después. Si el número está '
  'bien, ciérrala en ese mismo globo con su causa: **¿Por qué queda así?**'),
 ('cotejo', 5, 'foto', 'La foto, junto a la grilla',
  '**Ver la foto** (Alt+F) la abre en una ventana que se mueve y se agranda. **Ir a la siguiente duda** (Alt+D) te '
  'lleva a la próxima casilla marcada. **Guardar y recalcular** (Ctrl+Enter) guarda lo que corregiste.'),
 ('cotejo', 6, 'historia', 'La historia de cada número',
  'Doble clic en cualquier casilla (o Alt+H parado en ella): lo que leyó la máquina, cada corrección con quién, cuándo '
  'y por qué, sus marcas y la firma de la hoja. Nada se borra: cada cambio queda en la bitácora, que sólo crece.'),
 ('cotejo', 7, 'firma', 'Firmar',
  'Con puntos abiertos el sistema no deja firmar y dice cuáles faltan. Antes de firmar pide escribir, sin ver la '
  'lectura, unas casillas al azar mirando la foto (cotejo a ciegas): si no coinciden, se marcan y la firma espera. Una '
  'hoja firmada ya no la cambia nadie; para corregirla, alguien distinto de quien firmó la reabre con su motivo.')
ON CONFLICT (pantalla, orden) DO NOTHING;

INSERT INTO app.configuracion
  (clave, grupo, etiqueta, descripcion, valor, valor_default, tipo, nivel_edicion, requerido, orden)
VALUES
 ('ayuda.recorrido_solo', 'Cotejo', 'El recorrido guiado se abre solo la primera vez',
  'Con «true», el recorrido «¿Cómo se usa?» de la pantalla de cotejo se abre solo la primera vez que cada persona '
  'entra, y otra vez cuando alguien cambia sus textos en Catálogos → Recorrido guiado. Con «false», sólo se abre con '
  'el botón', 'true', 'true', 'booleano', 'operador', FALSE, 90)
ON CONFLICT (clave) DO NOTHING;

ALTER TABLE app.alerta ADD COLUMN IF NOT EXISTS permiso text;
ALTER TABLE app.tarea  ADD COLUMN IF NOT EXISTS permiso text;
COMMENT ON COLUMN app.alerta.permiso IS 'Permiso que pide esta alerta además de alertas.ver/editar para leer su vista previa y sus envíos y para configurarla. Vacío = basta el de la pantalla.';
COMMENT ON COLUMN app.tarea.permiso IS 'Permiso que pide esta tarea además de config.editar / sistema.ejecutar para cambiar su horario o correrla. Vacío = basta el de la pantalla.';
UPDATE app.alerta SET permiso = 'patrones.ver'
 WHERE alerta_id = 'resumen_direccion' AND permiso IS NULL;
UPDATE app.tarea SET permiso = 'patrones.configurar'
 WHERE tarea_id IN ('medir_patrones', 'verificar_bitacora') AND permiso IS NULL;

COMMIT;

-- Comprobación
SELECT 'alerta' AS de, alerta_id AS id, permiso FROM app.alerta WHERE permiso IS NOT NULL
UNION ALL SELECT 'tarea', tarea_id, permiso FROM app.tarea WHERE permiso IS NOT NULL ORDER BY 1, 2;
SELECT pantalla, count(*) AS pasos, count(*) FILTER (WHERE activo) AS activos FROM app.recorrido_paso GROUP BY 1;
SELECT clave, coalesce(valor, valor_default) FROM app.configuracion WHERE clave = 'ayuda.recorrido_solo';
