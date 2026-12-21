-- sql_f22.sql — Resolver con causa, candado de firma y hoja firmada congelada
--               (plan de alertas, fase 2, 21-dic-2026, TODO W47 · W30 · W44)
--
-- Qué hace
--   1. app.causa_resolucion: por qué se cierra una marca. Clave fija (la usa el código), nombre editable en
--      Catálogos → Causas para cerrar una marca. «aplica_a» dice a qué colores sirve; «exige_nota» obliga a escribir;
--      «sirve_ilegible» la deja usar en una casilla «?»; «al_corregir» es la que se propone si la casilla ya se corrigió.
--      Las cuatro del plan más «Revisé la foto: así dice», que hacía falta para la lectura dudosa que estaba bien
--      (mediana de 7 azules por hoja: obligar a escribir una nota en cada una era trabajo de más).
--   2. alze.validacion: causa, valor_antes, valor_despues. La cifra corregida no pisa la del papel sin rastro:
--      alze.correccion guarda la anterior y aquí queda el antes y el después de cada marca cerrada.
--   3. alze.validacion_control: la huella de la firma. sha256 de las cifras de la hoja y de su foto, la copia de las
--      cifras firmadas y cuántos puntos quedaban sin resolver. Al reabrir, la bitácora guarda esto antes de dejar
--      cambiar nada, y dice si las cifras cambiaron después de firmar.
--   4. app.motivo_reapertura: por qué se reabre una hoja firmada (catálogo; se pide además el texto).
--   5. Permiso reportes.reabrir (sólo Root). Lo revisa el servidor junto con «quien reabre no es quien firmó».
--   6. Parámetro cotejo.firma_exige_resolver (booleano, sólo Root lo cambia): con «true» no se firma con puntos
--      azules o ámbar sin resolver, ni foto por foto ni al cerrar el día.
--
-- Se corre como postgres (todo queda de avicola, como lo demás). Idempotente: CREATE/ADD ... IF NOT EXISTS y los
-- INSERT con ON CONFLICT DO NOTHING; la segunda corrida da 0 en todo.
--
-- Reversa (en este orden; el código anterior no lee nada de esto):
--   DELETE FROM app.rol_permiso WHERE permiso='reportes.reabrir';
--   DELETE FROM app.permiso WHERE permiso='reportes.reabrir';
--   DELETE FROM app.configuracion WHERE clave='cotejo.firma_exige_resolver';
--   ALTER TABLE alze.validacion_control DROP COLUMN IF EXISTS huella_cifras, DROP COLUMN IF EXISTS huella_foto,
--         DROP COLUMN IF EXISTS cifras, DROP COLUMN IF EXISTS sin_resolver;
--   ALTER TABLE alze.validacion DROP COLUMN IF EXISTS causa, DROP COLUMN IF EXISTS valor_antes,
--         DROP COLUMN IF EXISTS valor_despues;
--   DROP TABLE IF EXISTS app.motivo_reapertura;
--   DROP TABLE IF EXISTS app.causa_resolucion;

BEGIN;

-- 1 · Causas para cerrar una marca -------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS app.causa_resolucion (
    clave          text PRIMARY KEY CHECK (clave ~ '^[a-z_]+$'),
    nombre         text NOT NULL,
    aplica_a       text NOT NULL DEFAULT 'lectura papel rango'
                   CHECK (aplica_a ~ '^(lectura|papel|rango)( (lectura|papel|rango))*$'),
    exige_nota     boolean NOT NULL DEFAULT false,
    sirve_ilegible boolean NOT NULL DEFAULT false,
    al_corregir    boolean NOT NULL DEFAULT false,
    orden          integer NOT NULL DEFAULT 100,
    activa         boolean NOT NULL DEFAULT true,
    descripcion    text
);
ALTER TABLE app.causa_resolucion OWNER TO avicola;

INSERT INTO app.causa_resolucion (clave,nombre,aplica_a,exige_nota,sirve_ilegible,al_corregir,orden,descripcion) VALUES
 ('revisada',    'Revisé la foto: así dice',                       'lectura',             false, false, false, 10,
  'Las dos lecturas no coincidían, pero el valor que quedó es el que dice la foto. No hubo que corregir nada.'),
 ('maquina',     'La foto dice otra cosa (lo leyó mal la máquina)', 'lectura papel',       false, false, true,  20,
  'La máquina leyó mal y la casilla ya se corrigió con lo que dice la foto. Al corregir una casilla azul se pone sola.'),
 ('granja',      'Así lo escribió la granja',                      'papel',               false, false, false, 30,
  'La foto dice eso: la hoja no cuadra porque así se escribió en la granja. No se corrige el papel.'),
 ('explicacion', 'Está bien, hay explicación',                     'papel rango',         true,  false, false, 40,
  'La diferencia tiene una razón (por ejemplo, un traspaso que no se anotó en el renglón). Se escribe cuál.'),
 ('no_se_sabe',  'No se puede saber',                              'lectura papel rango', true,  true,  false, 50,
  'Ni la foto ni el papel dejan saber el valor. La casilla «?» queda vacía, nunca en cero, y se escribe por qué.')
ON CONFLICT (clave) DO NOTHING;

-- 2 · La marca cerrada guarda su causa y su antes y después ------------------------------------------------------
ALTER TABLE alze.validacion ADD COLUMN IF NOT EXISTS causa text REFERENCES app.causa_resolucion(clave);
ALTER TABLE alze.validacion ADD COLUMN IF NOT EXISTS valor_antes text;
ALTER TABLE alze.validacion ADD COLUMN IF NOT EXISTS valor_despues text;

-- 3 · La huella de la firma ---------------------------------------------------------------------------------------
ALTER TABLE alze.validacion_control ADD COLUMN IF NOT EXISTS huella_cifras text;
ALTER TABLE alze.validacion_control ADD COLUMN IF NOT EXISTS huella_foto text;
ALTER TABLE alze.validacion_control ADD COLUMN IF NOT EXISTS cifras jsonb;
ALTER TABLE alze.validacion_control ADD COLUMN IF NOT EXISTS sin_resolver integer;

-- 4 · Motivos para reabrir una hoja firmada ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS app.motivo_reapertura (
    clave   text PRIMARY KEY CHECK (clave ~ '^[a-z_]+$'),
    nombre  text NOT NULL,
    orden   integer NOT NULL DEFAULT 100,
    activa  boolean NOT NULL DEFAULT true
);
ALTER TABLE app.motivo_reapertura OWNER TO avicola;

INSERT INTO app.motivo_reapertura (clave,nombre,orden) VALUES
 ('error_visto_despues', 'Se vio un error después de firmar', 10),
 ('correccion_granja',   'La granja mandó una corrección',    20),
 ('revision',            'Revisión de Dirección o auditoría',  30),
 ('otro',                'Otro (se dice cuál en el texto)',    90)
ON CONFLICT (clave) DO NOTHING;

-- 5 · Permiso para reabrir (sólo Root) ----------------------------------------------------------------------------
INSERT INTO app.permiso (permiso,modulo,accion,descripcion,sensible,orden) VALUES
 ('reportes.reabrir','reportes','reabrir',
  'Reabrir una hoja firmada: con motivo y texto, y sólo alguien distinto de quien la firmó', true, 6)
ON CONFLICT (permiso) DO NOTHING;
INSERT INTO app.rol_permiso (rol_id,permiso) VALUES ('root','reportes.reabrir')
ON CONFLICT DO NOTHING;

-- 6 · El candado de la firma -------------------------------------------------------------------------------------
INSERT INTO app.configuracion (clave,grupo,etiqueta,descripcion,valor,valor_default,tipo,opciones,nivel_edicion,
                               requerido,orden) VALUES
 ('cotejo.firma_exige_resolver','Cotejo','La firma exige resolver las marcas',
  'Con «sí», una hoja no se firma mientras tenga puntos azules (lectura dudosa) o ámbar (no cuadra) sin cerrar con '
  'su causa: ni foto por foto ni al cerrar el día. Lo fuera de rango (magenta) no detiene la firma. Apagarlo deja '
  'firmar como antes del 21-dic, pero la marca ya no se cierra sola al firmar: queda abierta y la hoja dice '
  '«firmada con N sin resolver».',
  'true','true','booleano',NULL,'root',false,81)
ON CONFLICT (clave) DO NOTHING;

COMMIT;
