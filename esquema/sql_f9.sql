-- ===================================================================
-- Fase 9 · El menú sigue el proceso, y la semana manda
--
-- Victor, 2026-11-05: «son muchos menús y como que muy revuelto… el
-- proceso es: llega imagen → interpreto → le pongo dudas al usuario para
-- que valide → genero reporte, con filtro de días, por default rango
-- semanal de lunes a domingo».
--
-- El menú deja de ser una lista de 23 pantallas y pasa a ser el proceso:
-- Semana · Fotos · Lectura · Dudas · Reporte · Administración · Ayuda.
-- Vive en una tabla editable desde Catálogos, no en el código: si mañana
-- una pantalla cambia de grupo o de nombre, se cambia aquí sin publicar.
-- Si la tabla queda vacía o no responde, la aplicación dibuja un menú de
-- respaldo mínimo y lo dice (falla abierto en presentación).
--
-- Idempotente. Reversa:
--   DELETE FROM app.configuracion WHERE clave='reporte.semana_inicia';
--   DROP TABLE app.menu_entrada;   -- la aplicación vuelve al menú de respaldo
-- ===================================================================
CREATE TABLE IF NOT EXISTS app.menu_entrada (
    clave        TEXT PRIMARY KEY,
    grupo        TEXT NOT NULL,
    grupo_orden  SMALLINT NOT NULL DEFAULT 0,
    texto        TEXT NOT NULL,
    ruta         TEXT NOT NULL,
    permiso      TEXT REFERENCES app.permiso (permiso) ON DELETE SET NULL,
    orden        SMALLINT NOT NULL DEFAULT 0,
    activa       BOOLEAN NOT NULL DEFAULT TRUE
);
COMMENT ON TABLE app.menu_entrada IS
 'El menú de la aplicación. Un grupo es una entrada de primer nivel; sus renglones son lo que se despliega. Un grupo con una sola entrada activa se muestra como enlace directo. Sin permiso = cualquiera con sesión';
COMMENT ON COLUMN app.menu_entrada.ruta IS
 'La ruta que abre. También decide qué grupo se marca como activo: la ruta de la pantalla que empiece con ésta';

INSERT INTO app.menu_entrada (clave, grupo, grupo_orden, texto, ruta, permiso, orden) VALUES
 ('semana',        'Semana',         1, 'Semana',                '/semana',              'reportes.ver',        1),
 ('fotos',         'Fotos',          2, 'Fotos que llegaron',    '/imagenes',            'reportes.ver',        1),
 ('calidad',       'Fotos',          2, 'Calidad de las fotos',  '/calidad',             'reportes.ver',        2),
 ('lectura',       'Lectura',        3, 'Lectura de las hojas',  '/interpretacion',      'reportes.ver',        1),
 ('hojas',         'Lectura',        3, 'Hojas leídas',          '/reportes',            'reportes.ver',        2),
 ('tareas',        'Lectura',        3, 'Tareas programadas',    '/tareas',              'config.ver',          3),
 ('laboratorio',   'Lectura',        3, 'Laboratorio',           '/laboratorio',         'sistema.laboratorio', 4),
 ('dudas',         'Dudas',          4, 'Dudas por resolver',    '/validacion',          'reportes.ver',        1),
 ('reporte',       'Reporte',        5, 'Reporte de la semana',  '/reporte',             'reportes.ver',        1),
 ('tablero',       'Reporte',        5, 'Tablero del día',       '/tablero',             'tablero.ver',         2),
 ('dinamica',      'Reporte',        5, 'Tabla dinámica',        '/tablero/pivote',      'tablero.ver',         3),
 ('exportar',      'Reporte',        5, 'Exportar a Excel',      '/exportar',            'reportes.ver',        4),
 ('publicados',    'Reporte',        5, 'Reportes publicados',   '/reportes/publicados', 'reportes.ver',        5),
 ('catalogos',     'Administración', 6, 'Catálogos',             '/catalogos',           'catalogos.ver',       1),
 ('configuracion', 'Administración', 6, 'Configuración',         '/configuracion',       'config.ver',          2),
 ('usuarios',      'Administración', 6, 'Usuarios',              '/usuarios',            'usuarios.ver',        3),
 ('personas',      'Administración', 6, 'Personas',              '/personas',            'usuarios.ver',        4),
 ('roles',         'Administración', 6, 'Roles',                 '/roles',               'roles.ver',           5),
 ('alertas',       'Administración', 6, 'Alertas',               '/alertas',             'alertas.ver',         6),
 ('auditoria',     'Administración', 6, 'Auditoría',             '/auditoria',           'auditoria.ver',       7),
 ('bitacora',      'Administración', 6, 'Bitácora',              '/bitacora',            'sistema.bitacora',    8),
 ('guia',          'Ayuda',          7, 'Guía con pantallas',    '/guia',                'reportes.ver',        1),
 ('manual',        'Ayuda',          7, 'Manual',                '/manual',              NULL,                  2),
 ('wiki',          'Ayuda',          7, 'Documentación técnica', '/wiki',                'reportes.ver',        3),
 ('estado',        'Ayuda',          7, 'Estado del sistema',    '/panel',               NULL,                  4)
ON CONFLICT (clave) DO NOTHING;

INSERT INTO app.configuracion
  (clave,grupo,etiqueta,descripcion,valor,valor_default,tipo,nivel_edicion,requerido,orden)
VALUES
 ('reporte.semana_inicia','Reportes','La semana empieza en',
  'Con qué día empieza la semana del inicio y del reporte: lunes (lunes a domingo) o domingo (domingo a sábado). Cambiarlo mueve el rango por omisión de todas las pantallas que trabajan por semana',
  NULL,'lunes','texto','operador',FALSE,3)
ON CONFLICT (clave) DO NOTHING;
