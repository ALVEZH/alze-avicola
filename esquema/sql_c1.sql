-- ===================================================================
-- C1 · Tablero
--
-- La banda amarilla del semáforo NO se inventa aquí: se configura.
-- La vista que venía del bloque 0 tenía «5 puntos por debajo del
-- estándar = amarillo» escrito a mano. Puede que ALZE lo quiera así,
-- pero eso lo decide ALZE, no el código.
-- ===================================================================
INSERT INTO app.configuracion
  (clave,grupo,etiqueta,descripcion,valor,valor_default,tipo,nivel_edicion,requerido,orden)
VALUES
 ('tablero.banda_amarilla_pct','Indicadores','Banda amarilla del semáforo (puntos)',
  'Cuántos puntos por debajo del estándar todavía se consideran amarillo en vez de rojo. Es una convención de ALZE, no una regla de la genética: si se pone en 0, el semáforo queda binario (cumple o no cumple)',
  NULL,'5','texto','operador',FALSE,1),
 ('tablero.dias_envase','Indicadores','Días para proyectar envases',
  'Con cuántos días de consumo reciente se estima cuánto dura la existencia de envases',
  NULL,'7','entero','operador',FALSE,2),
 ('tablero.alerta_mortalidad_pct','Indicadores','Mortalidad diaria que enciende alerta (%)',
  'Por encima de esto la parvada se marca en el tablero. No detiene nada: avisa',
  NULL,'0.15','texto','operador',FALSE,3)
ON CONFLICT (clave) DO NOTHING;

-- Cobertura de captura y de validación, separadas a propósito: que una
-- unidad haya reportado no quiere decir que alguien haya firmado el dato.
CREATE OR REPLACE VIEW alze.v_cobertura_dia AS
SELECT
    d.fecha,
    (SELECT count(*) FROM alze.dim_unidad WHERE activa) AS unidades_activas,
    count(DISTINCT r.unidad_id)                          AS unidades_con_reporte,
    count(DISTINCT r.unidad_id) FILTER (WHERE r.estado = 'validado') AS unidades_validadas
FROM (SELECT DISTINCT fecha FROM alze.reporte) d
LEFT JOIN alze.reporte r ON r.fecha = d.fecha
GROUP BY d.fecha;

COMMENT ON VIEW alze.v_cobertura_dia IS
 'Cuantas unidades reportaron y de esas cuantas quedaron firmadas. Son dos numeros distintos: capturar no es validar';
