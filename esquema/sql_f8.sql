-- ===================================================================
-- Fase 8 · Reportes publicados
--
-- Victor, 2026-11-02: «los reportes que hiciste súbelos a la plataforma y
-- dime dónde están». La plataforma generaba sus tablas al vuelo pero no
-- tenía dónde guardar un archivo terminado (el reporte por semana de
-- octubre, con su cobertura y sus notas). Aquí vive: cualquiera con
-- «reportes.ver» lo ve y lo descarga con su sesión; subir y retirar es
-- «reportes.publicar».
--
-- Idempotente. Reversa:
--   DELETE FROM app.rol_permiso WHERE permiso='reportes.publicar';
--   DELETE FROM app.permiso WHERE permiso='reportes.publicar';
--   DELETE FROM app.configuracion WHERE clave IN ('reportes.extensiones','reportes.tamano_max_mb');
--   DROP TABLE app.reporte_publicado;   -- los archivos quedan en /opt/avicola/datos/reportes
-- ===================================================================
CREATE TABLE IF NOT EXISTS app.reporte_publicado (
    archivo_id   BIGSERIAL PRIMARY KEY,
    titulo       TEXT NOT NULL,
    descripcion  TEXT,
    nombre       TEXT NOT NULL,
    ruta         TEXT NOT NULL,
    bytes        BIGINT NOT NULL CHECK (bytes > 0),
    huella       TEXT NOT NULL,
    subido_por   TEXT NOT NULL,
    subido_en    TIMESTAMPTZ NOT NULL DEFAULT now(),
    activo       BOOLEAN NOT NULL DEFAULT TRUE,
    retirado_por TEXT,
    retirado_en  TIMESTAMPTZ
);
COMMENT ON TABLE app.reporte_publicado IS
 'Archivos terminados que se publican en la plataforma (Reportes publicados). Retirar no borra: deja de mostrarse y queda quién y cuándo';
COMMENT ON COLUMN app.reporte_publicado.nombre IS
 'El nombre con el que se subió: es el que se ofrece al descargar. En disco se guarda por su huella, nunca por este nombre';

INSERT INTO app.permiso (permiso, modulo, accion, descripcion, sensible, orden) VALUES
 ('reportes.publicar','reportes','publicar',
  'Subir y retirar archivos en Reportes publicados', FALSE, 25)
ON CONFLICT (permiso) DO NOTHING;

INSERT INTO app.rol_permiso (rol_id, permiso)
SELECT r.rol_id, 'reportes.publicar' FROM app.rol r WHERE r.rol_id IN ('root','operador')
ON CONFLICT DO NOTHING;

INSERT INTO app.configuracion
  (clave,grupo,etiqueta,descripcion,valor,valor_default,tipo,nivel_edicion,requerido,orden)
VALUES
 ('reportes.extensiones','Reportes','Tipos de archivo que se pueden publicar',
  'Separados por coma. Lo demás se rechaza al subir',
  NULL,'xlsx,pdf,csv','texto','root',FALSE,1),
 ('reportes.tamano_max_mb','Reportes','Tamaño máximo de un archivo (MB)',
  'Un archivo más grande se rechaza al subir',
  NULL,'25','entero','root',FALSE,2)
ON CONFLICT (clave) DO NOTHING;
