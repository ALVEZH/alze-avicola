-- =====================================================================
-- sql_f23 — Bitácora que sólo crece y cotejo a ciegas (plan de alertas, fase 3, W47, 21-dic-2026)
--
-- QUÉ HACE
--   1. app.auditoria (la bitácora) deja de ser de la cuenta de la aplicación: su dueño pasa a ser postgres y la
--      cuenta avicola sólo puede leer y agregar (SELECT, INSERT). Ni UPDATE, ni DELETE, ni TRUNCATE.
--   2. Cada renglón guarda la huella del anterior (huella_anterior) y la suya (huella): sha256 de sus campos y de la
--      huella anterior. La calcula un disparador, que pisa lo que mande el INSERT. Si alguien con la cuenta de
--      administración cambia un renglón, el verificador (herramientas/verificar_bitacora.py) dice cuál.
--      El renglón se numera DENTRO del candado de la cadena, para que el orden del número sea el de la cadena.
--      usuario_id NO entra en la huella: al borrar un usuario de prueba la llave se vuelve NULL (ON DELETE SET NULL,
--      que corre con el permiso del dueño), y el nombre sigue en usuario_txt, que sí entra.
--   3. Los renglones que ya había se encadenan una vez, en orden, al aplicar este script («sellados el 21-dic»):
--      la cadena prueba que nada cambió desde hoy, no antes.
--   4. app.cotejo_ciego: cada muestra del cotejo a ciegas (qué casillas, qué escribió quien firma, si coincidió).
--   5. Parámetro cotejo.muestra_ciega (PROPUESTO 3; 0 lo apaga) y la regla CC (origen lectura: azul).
--
-- IDEMPOTENTE: la segunda corrida no cambia nada (IF NOT EXISTS, ON CONFLICT, y el sellado sólo toca renglones sin
--   huella, que después de la primera corrida no hay).
--
-- REVERSA
--   BEGIN;
--   DROP TRIGGER IF EXISTS auditoria_cadena ON app.auditoria;
--   DROP FUNCTION IF EXISTS app.auditoria_encadenar();
--   DROP FUNCTION IF EXISTS app.auditoria_huella(text, app.auditoria);
--   ALTER TABLE app.auditoria DROP COLUMN IF EXISTS huella_anterior, DROP COLUMN IF EXISTS huella;
--   ALTER TABLE app.auditoria DROP CONSTRAINT auditoria_usuario_id_fkey,
--     ADD CONSTRAINT auditoria_usuario_id_fkey FOREIGN KEY (usuario_id) REFERENCES app.usuario(usuario_id);
--   ALTER TABLE app.auditoria OWNER TO avicola;
--   GRANT ALL ON app.auditoria TO avicola;
--   DROP TABLE IF EXISTS app.cotejo_ciego;
--   DELETE FROM app.configuracion WHERE clave='cotejo.muestra_ciega';
--   DELETE FROM app.regla_validacion WHERE codigo='CC';   -- antes: DELETE FROM alze.validacion WHERE regla='CC'
--   COMMIT;
-- =====================================================================
BEGIN;

-- ------------------------------------------------------------------ 1-3 · bitácora
ALTER TABLE app.auditoria ADD COLUMN IF NOT EXISTS huella_anterior text;
ALTER TABLE app.auditoria ADD COLUMN IF NOT EXISTS huella text;
COMMENT ON COLUMN app.auditoria.huella IS
  'sha256 de huella_anterior y los campos del renglón (sin usuario_id). La pone el disparador auditoria_cadena. '
  'Se comprueba con herramientas/verificar_bitacora.py (plan de alertas, fase 3, 21-dic-2026).';

-- La cadena de un renglón: campos separados por chr(31), NULL como \N, momento en microsegundos desde 1970 y los
-- jsonb en su texto canónico. El verificador arma exactamente lo mismo; si se cambia aquí, se cambia allá.
CREATE OR REPLACE FUNCTION app.auditoria_huella(anterior text, a app.auditoria) RETURNS text
LANGUAGE sql IMMUTABLE AS $$
  SELECT encode(sha256(convert_to(concat_ws(chr(31),
           coalesce(anterior, '\N'),
           a.auditoria_id::text,
           coalesce(((extract(epoch FROM a.momento) * 1000000)::bigint)::text, '\N'),
           coalesce(a.usuario_txt, '\N'), coalesce(a.accion, '\N'), coalesce(a.entidad, '\N'),
           coalesce(a.llave, '\N'), coalesce(a.antes::text, '\N'), coalesce(a.despues::text, '\N'),
           coalesce(a.ip, '\N'), coalesce(a.nota, '\N')), 'UTF8')), 'hex')
$$;

CREATE OR REPLACE FUNCTION app.auditoria_encadenar() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    previa text;
BEGIN
    -- Un renglón a la vez: el candado dura hasta el final de la transacción (la aplicación escribe la bitácora en
    -- autocommit, así que dura lo que dura el INSERT).
    PERFORM pg_advisory_xact_lock(hashtext('app.auditoria.cadena'));
    -- El número se toma aquí, dentro del candado: así el orden del número es el orden de la cadena.
    NEW.auditoria_id := nextval('app.auditoria_auditoria_id_seq');
    IF NEW.momento IS NULL THEN
        NEW.momento := now();
    END IF;
    SELECT huella INTO previa FROM app.auditoria ORDER BY auditoria_id DESC LIMIT 1;
    NEW.huella_anterior := coalesce(previa, 'origen');
    NEW.huella := app.auditoria_huella(NEW.huella_anterior, NEW);
    RETURN NEW;
END $$;

-- Sellado de lo que ya había, en orden, sólo si aún no tiene huella.
DO $$
DECLARE
    r app.auditoria;
    previa text;
    n int := 0;
BEGIN
    IF NOT EXISTS (SELECT 1 FROM app.auditoria WHERE huella IS NULL) THEN
        RAISE NOTICE 'bitácora: ya estaba sellada';
        RETURN;
    END IF;
    SELECT huella INTO previa FROM app.auditoria WHERE huella IS NOT NULL ORDER BY auditoria_id DESC LIMIT 1;
    FOR r IN SELECT * FROM app.auditoria WHERE huella IS NULL ORDER BY auditoria_id LOOP
        r.huella_anterior := coalesce(previa, 'origen');
        UPDATE app.auditoria SET huella_anterior = r.huella_anterior,
                                 huella = app.auditoria_huella(r.huella_anterior, r)
         WHERE auditoria_id = r.auditoria_id
        RETURNING huella INTO previa;
        n := n + 1;
    END LOOP;
    RAISE NOTICE 'bitácora: % renglones sellados', n;
END $$;

DROP TRIGGER IF EXISTS auditoria_cadena ON app.auditoria;
CREATE TRIGGER auditoria_cadena BEFORE INSERT ON app.auditoria
    FOR EACH ROW EXECUTE FUNCTION app.auditoria_encadenar();

-- Al borrar un usuario (los temporales de las capturas, los de las pruebas), su llave en la bitácora se vuelve NULL
-- en vez de impedir el borrado; el nombre queda en usuario_txt. La acción la ejecuta el dueño de la tabla.
ALTER TABLE app.auditoria DROP CONSTRAINT IF EXISTS auditoria_usuario_id_fkey;
ALTER TABLE app.auditoria ADD CONSTRAINT auditoria_usuario_id_fkey
    FOREIGN KEY (usuario_id) REFERENCES app.usuario(usuario_id) ON DELETE SET NULL;

ALTER TABLE app.auditoria OWNER TO postgres;
ALTER FUNCTION app.auditoria_huella(text, app.auditoria) OWNER TO postgres;
ALTER FUNCTION app.auditoria_encadenar() OWNER TO postgres;
REVOKE ALL ON app.auditoria FROM avicola;
GRANT SELECT, INSERT ON app.auditoria TO avicola;
GRANT USAGE, SELECT ON SEQUENCE app.auditoria_auditoria_id_seq TO avicola;

-- ------------------------------------------------------------------ 4 · cotejo a ciegas
CREATE TABLE IF NOT EXISTS app.cotejo_ciego (
    cotejo_id     bigserial PRIMARY KEY,
    reporte_id    text NOT NULL REFERENCES alze.reporte(reporte_id) ON DELETE CASCADE,
    usuario_id    bigint REFERENCES app.usuario(usuario_id) ON DELETE SET NULL,
    usuario_txt   text NOT NULL,
    creado_en     timestamptz NOT NULL DEFAULT now(),
    huella_cifras text NOT NULL,
    casillas      jsonb NOT NULL,
    respuestas    jsonb,
    resultado     text NOT NULL DEFAULT 'pendiente' CHECK (resultado IN ('pendiente', 'coincide', 'difiere')),
    terminado_en  timestamptz
);
COMMENT ON TABLE app.cotejo_ciego IS
  'Cotejo a ciegas antes de firmar: el sistema escoge al azar casillas de la hoja, quien firma escribe lo que ve en la '
  'foto sin ver la lectura, y se compara. Vale para las cifras con la huella huella_cifras (plan de alertas, fase 3).';
CREATE INDEX IF NOT EXISTS cotejo_ciego_reporte ON app.cotejo_ciego (reporte_id, usuario_id, resultado);
ALTER TABLE app.cotejo_ciego OWNER TO avicola;

-- ------------------------------------------------------------------ 5 · parámetro y regla
INSERT INTO app.configuracion (clave,grupo,etiqueta,descripcion,valor,valor_default,tipo,opciones,nivel_edicion,
                               requerido,orden) VALUES
 ('cotejo.muestra_ciega','Cotejo','Casillas del cotejo a ciegas',
  'Cuántas casillas escoge el sistema al azar, antes de firmar, para que quien firma escriba lo que ve en la foto '
  'sin ver lo que leyó la máquina. Si una no coincide se vuelve azul y la firma espera. 0 lo apaga. PROPUESTO: 3.',
  '3','3','entero',NULL,'root',false,82)
ON CONFLICT (clave) DO NOTHING;

INSERT INTO app.regla_validacion (codigo,nombre,descripcion,formula,bloque,nivel,activa,parametros,es_sistema,orden,
                                  que_hacer,origen)
VALUES ('CC','Cotejo a ciegas',
        'Antes de firmar, quien firma escribió lo que ve en la foto sin ver la lectura, y no coincide con lo guardado.',
        'lo escrito en el cotejo a ciegas = lo guardado en la casilla', 'general', 'warn', true, '{}'::jsonb, true, 56,
        'Mira la foto otra vez. Si la casilla dice otra cosa, corrígela y guarda; si lo guardado está bien, ciérrala '
        'con «Revisé la foto: así dice».', 'lectura')
ON CONFLICT (codigo) DO NOTHING;

COMMIT;
