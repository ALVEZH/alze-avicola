-- =====================================================================
-- sql_f10.sql — el Tablero del día deja de ser entrada del menú (9-nov-2026)
--
-- Fase 2+3 del menú por proceso (encargo del 5-nov, «muchos menús y muy
-- revuelto»; 9-nov, «que esto ya quede»). El tablero («cómo vamos») y el
-- reporte del día («qué dijo el papel») responden preguntas distintas, pero
-- eran dos entradas del menú para el mismo día. Ahora el tablero es una
-- pestaña del Reporte del día; la ruta /tablero sigue viva para favoritos e
-- historial, y cuelga del grupo Reporte.
--
-- Idempotente: la segunda corrida no cambia nada. Reversa:
--   UPDATE app.menu_entrada SET activa = TRUE WHERE clave = 'tablero';
-- =====================================================================
UPDATE app.menu_entrada SET activa = FALSE WHERE clave = 'tablero' AND activa;

SELECT clave, grupo, texto, ruta, activa FROM app.menu_entrada
WHERE clave IN ('tablero', 'dudas', 'reporte') ORDER BY grupo_orden, orden;
