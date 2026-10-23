-- ===================================================================
-- B6 · Tarea programada
--
-- El horario vive en la BASE, no en cron ni en un timer de systemd.
-- Razón: quien decide a qué hora se leen las fotos es Control de
-- Producción, no quien tiene acceso de root al servidor. Un horario
-- que solo se puede cambiar por SSH es un horario que en la práctica
-- nadie cambia.
-- ===================================================================
CREATE TABLE IF NOT EXISTS app.tarea (
    tarea_id      TEXT PRIMARY KEY,
    nombre        TEXT NOT NULL,
    descripcion   TEXT NOT NULL,
    activa        BOOLEAN NOT NULL DEFAULT TRUE,
    modo          TEXT NOT NULL DEFAULT 'horas' CHECK (modo IN ('horas','intervalo')),
    horas         TEXT,
    intervalo_min INTEGER CHECK (intervalo_min IS NULL OR intervalo_min BETWEEN 1 AND 1440),
    ultima_corrida  TIMESTAMPTZ,
    ultimo_estado   TEXT,
    proxima_corrida TIMESTAMPTZ,
    es_sistema    BOOLEAN NOT NULL DEFAULT TRUE,
    actualizado_por TEXT,
    actualizado_en  TIMESTAMPTZ,
    orden         SMALLINT NOT NULL DEFAULT 0,
    CONSTRAINT tarea_horario_coherente CHECK (
        (modo = 'horas'     AND horas IS NOT NULL AND horas <> '') OR
        (modo = 'intervalo' AND intervalo_min IS NOT NULL))
);
COMMENT ON TABLE app.tarea IS
 'El horario se configura desde la aplicacion, no en el sistema operativo: quien decide la hora es Control de Produccion, no quien tiene acceso root';
COMMENT ON COLUMN app.tarea.horas IS
 'Lista de horas locales separadas por coma, por ejemplo 06:30,12:00,18:00. La zona horaria es la configurada en sistema.zona_horaria';
COMMENT ON COLUMN app.tarea.proxima_corrida IS
 'Se recalcula sola cada vez que corre o que cambia el horario. Es informativa: la verdad la decide el planificador al despertar';

CREATE TABLE IF NOT EXISTS app.tarea_corrida (
    corrida_id    BIGSERIAL PRIMARY KEY,
    tarea_id      TEXT NOT NULL REFERENCES app.tarea ON DELETE CASCADE,
    inicio        TIMESTAMPTZ NOT NULL DEFAULT now(),
    fin           TIMESTAMPTZ,
    segundos      NUMERIC(9,2),
    estado        TEXT NOT NULL DEFAULT 'corriendo'
                  CHECK (estado IN ('corriendo','ok','error','omitida')),
    disparada_por TEXT NOT NULL DEFAULT 'horario',
    procesadas    INTEGER NOT NULL DEFAULT 0,
    fallidas      INTEGER NOT NULL DEFAULT 0,
    costo_usd     NUMERIC(10,4),
    mensaje       TEXT,
    detalle       JSONB
);
COMMENT ON TABLE app.tarea_corrida IS
 'Bitacora de cada corrida. Una corrida omitida tambien se registra: saber que NO corrio es tan importante como saber que corrio';

CREATE INDEX IF NOT EXISTS ix_corrida_tarea ON app.tarea_corrida (tarea_id, inicio DESC);

-- La tarea que se conecta al modelo. Por omisión APAGADA: encenderla es
-- una decisión con costo, y debe tomarla una persona a sabiendas.
INSERT INTO app.tarea (tarea_id,nombre,descripcion,activa,modo,horas,intervalo_min,orden)
VALUES ('interpretar_imagenes','Interpretar las fotos del grupo',
 'Toma las fotos que llegaron por WhatsApp y todavía no se han leído, las manda al modelo de visión y las convierte en reportes transcritos. Es la única tarea que gasta dinero por corrida.',
 FALSE,'horas','07:00,13:00,19:00',NULL,1)
ON CONFLICT (tarea_id) DO NOTHING;

INSERT INTO app.configuracion
  (clave,grupo,etiqueta,descripcion,valor,valor_default,tipo,nivel_edicion,requerido,orden)
VALUES
 ('sistema.zona_horaria','Sistema','Zona horaria de los horarios',
  'Las horas de las tareas se interpretan en esta zona. El servidor corre en UTC, así que sin esto un horario de las 07:00 correría a la 1 de la mañana',
  NULL,'America/Mexico_City','texto','root',TRUE,1),
 ('tareas.latido_seg','Sistema','Cada cuánto revisa el planificador (segundos)',
  'Cada cuánto despierta el planificador a ver si toca correr algo. No es la frecuencia de las tareas: es la resolución del reloj',
  NULL,'60','entero','root',FALSE,2)
ON CONFLICT (clave) DO NOTHING;
