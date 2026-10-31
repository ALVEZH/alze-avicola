-- ===================================================================
-- Fase 5 · La sección leída se carea contra el censo de casetas
--
-- La hoja 1410 es de la sección 4 y las dos lecturas tomaron por «9» el 4
-- medio cortado de la esquina: se guardó como S09. Sus casetas (1, 3, 4, 5,
-- 6) no son las de S09 (1, 2) y sí las de S04. Si menos de este porcentaje de
-- las casetas de la hoja existe en el censo de la sección leída, la foto se
-- aparta como ilegible para captura a mano. El código usa 50 si la llave no
-- existe.
--
-- Idempotente. Reversa:
--   DELETE FROM app.configuracion WHERE clave='captura.casetas_en_censo_pct';
-- ===================================================================
INSERT INTO app.configuracion
  (clave,grupo,etiqueta,descripcion,valor,valor_default,tipo,nivel_edicion,requerido,orden)
VALUES
 ('captura.casetas_en_censo_pct','Interpretación','Casetas que deben estar en el censo (%)',
  'Qué parte de las casetas de la hoja tiene que existir en el censo de la sección leída. Si es menos, la sección se leyó mal (un 4 cortado que parece 9) y la foto se aparta para captura a mano, en vez de sumar la hoja a otra sección. No es 100 porque el censo no está completo',
  NULL,'50','entero','operador',FALSE,8)
ON CONFLICT (clave) DO NOTHING;
