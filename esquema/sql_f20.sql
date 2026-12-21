-- sql_f20.sql — «=» vale «nada» en las casillas de cantidad (20-dic-2026, TODO W29, punto 5 del cuadro del 19-dic)
--
--  lectura.marcas_nada: los signos que en el papel quieren decir «nada», igual que la casilla vacía, separados por
--  espacio. Los leen el normalizador (lo que se guarda) y el validador (lo que se revisa): una sola lista. Antes
--  estaba escrita dos veces en el código y ninguna traía «=». La Sección 1 escribe «=» donde no hubo piezas sueltas;
--  se tomaba como ilegible y el huevo bueno de toda la caseta quedaba vacío. Medido el 20-dic-2026 contra el TOTAL que
--  escribe la propia sección: 20 columnas cuadran con «=» = 0 y ninguna con «=» = «igual que arriba».
--  Sólo casillas de número: en el tipo de alimento «=» sigue siendo «igual que arriba».
--
-- Idempotente. Reversa:
--   DELETE FROM app.configuracion WHERE clave='lectura.marcas_nada';
--   (sin la fila, el código usa la misma lista por omisión; para volver a la conducta anterior hay que regresar
--    también el código: git revert del commit que trae este archivo)

INSERT INTO app.configuracion
  (clave,grupo,etiqueta,descripcion,valor,valor_default,tipo,nivel_edicion,requerido,orden)
VALUES
 ('lectura.marcas_nada','Interpretación','Signos que en el papel quieren decir «nada»',
  'En las casillas de cantidad (cajas, piezas sueltas, existencia, alimento, envases), estos signos cuentan igual que una casilla en blanco: en cajas y piezas sueltas, cero. Van separados por un espacio. El «=» está porque la Sección 1 lo escribe cuando no hubo piezas sueltas. No afecta al tipo de alimento, donde «=» quiere decir «igual que arriba». Si se deja vacío, vale la lista original. Un cambio aquí se nota en las hojas que se lean o se vuelvan a calcular después',
  NULL,'- -- — – _ =','texto','operador',FALSE,11)
ON CONFLICT (clave) DO NOTHING;

SELECT clave, valor, valor_default, nivel_edicion FROM app.configuracion WHERE clave='lectura.marcas_nada';
