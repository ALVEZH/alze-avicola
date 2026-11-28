-- sql_f16.sql — el video guía se consulta sin sesión en el mismo subdominio (28-nov-2026)
--
--  1. video.carpeta: la carpeta del servidor que la aplicación sirve en /video/ sin pedir sesión.
--     Es material de consulta (un reproductor y el mp4), no datos: por eso no lleva sesión.
--     El video no vive en el repositorio (pesa): se regenera con herramientas/video/ y se copia aquí.
--  2. Entrada de menú «Video guía» en Ayuda, para quien ya entró.
--
-- Idempotente. Reversa:
--   DELETE FROM app.menu_entrada WHERE clave='video';
--   DELETE FROM app.configuracion WHERE clave='video.carpeta';

INSERT INTO app.configuracion
  (clave,grupo,etiqueta,descripcion,valor,valor_default,tipo,nivel_edicion,requerido,orden)
VALUES
 ('video.carpeta','Sistema','Carpeta del video guía',
  'Carpeta del servidor que se sirve en /video/ SIN sesión: el reproductor (index.html) y el mp4. Sólo material de consulta; nunca datos. Cambiarla exige reiniciar la aplicación',
  NULL,'/opt/avicola/publico/video','texto','root',FALSE,90)
ON CONFLICT (clave) DO NOTHING;

INSERT INTO app.menu_entrada (clave, grupo, grupo_orden, texto, ruta, permiso, orden)
VALUES ('video', 'Ayuda', 7, 'Video guía', '/video/', NULL, 0)
ON CONFLICT (clave) DO NOTHING;

SELECT clave, grupo, texto, ruta, activa FROM app.menu_entrada WHERE grupo='Ayuda' ORDER BY orden;
