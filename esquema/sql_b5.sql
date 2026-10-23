-- ===================================================================
-- B5 · Interpretación de imágenes
-- Bitácora de lo que costó y tardó cada lectura. Sin esto, "cuánto
-- cuesta el sistema" es una opinión; con esto es un dato.
-- ===================================================================
CREATE TABLE IF NOT EXISTS alze.interpretacion (
    interpretacion_id BIGSERIAL PRIMARY KEY,
    imagen_id      BIGINT REFERENCES alze.imagen,
    reporte_id     TEXT REFERENCES alze.reporte,
    corrida_en     TIMESTAMPTZ NOT NULL DEFAULT now(),
    modelo         TEXT,
    lecturas       SMALLINT NOT NULL DEFAULT 1 CHECK (lecturas BETWEEN 1 AND 3),
    tokens_entrada INTEGER NOT NULL DEFAULT 0,
    tokens_salida  INTEGER NOT NULL DEFAULT 0,
    costo_usd      NUMERIC(10,4),
    segundos       NUMERIC(8,2),
    discrepancias  INTEGER NOT NULL DEFAULT 0,
    disparada_por  TEXT,
    detalle        JSONB
);
COMMENT ON TABLE alze.interpretacion IS
 'Una fila por cada vez que se mandó una foto al modelo. Guarda costo, tiempo y en qué celdas no coincidieron las dos lecturas';
COMMENT ON COLUMN alze.interpretacion.lecturas IS
 '2 = doble lectura independiente. Donde las dos no coinciden el valor se deja en null y se marca: nunca se escoge la mas probable';
COMMENT ON COLUMN alze.interpretacion.discrepancias IS
 'Celdas en las que las dos lecturas difirieron. Es el indicador de que tan legible estaba la foto';

CREATE INDEX IF NOT EXISTS ix_interpretacion_fecha ON alze.interpretacion (corrida_en DESC);
CREATE INDEX IF NOT EXISTS ix_interpretacion_imagen ON alze.interpretacion (imagen_id);

-- La imagen puede quedar en un estado nuevo: se leyó pero no se pudo
-- identificar sección o fecha, así que requiere captura a mano.
ALTER TABLE alze.imagen DROP CONSTRAINT IF EXISTS imagen_estado_check;
ALTER TABLE alze.imagen ADD CONSTRAINT imagen_estado_check
  CHECK (estado IN ('recibida','identificada','procesada','descartada','ilegible','en_proceso','error'));

-- ------------------------------------------------------- configuración
INSERT INTO app.configuracion
  (clave,grupo,etiqueta,descripcion,valor,valor_default,tipo,nivel_edicion,requerido,orden)
VALUES
 ('modelo.api_key','Interpretación','Llave de API del modelo',
  'Sin ella la interpretación no corre y las fotos se quedan esperando. Nunca se muestra completa en pantalla',
  NULL,NULL,'secreto','root',TRUE,0),
 ('modelo.nombre','Interpretación','Modelo de visión',
  'Modelo que lee las fotos. claude-opus-5 es el mas exacto con letra a mano; los mas baratos se equivocan mas y eso cuesta correcciones',
  NULL,'claude-opus-5','texto','root',TRUE,1),
 ('modelo.esfuerzo','Interpretación','Esfuerzo de razonamiento',
  'high da mejor lectura en fotos difíciles y cuesta mas. low sirve para fotos limpias',
  NULL,'high','texto','root',FALSE,2),
 ('captura.doble_lectura','Interpretación','Doble lectura independiente',
  'Lee cada bloque dos veces por separado y compara. Donde no coinciden, el valor se deja vacío y se marca. Cuesta el doble y es la diferencia entre un dato confiable y uno probable',
  NULL,'true','booleano','root',FALSE,3),
 ('captura.lote_max','Interpretación','Imágenes por corrida',
  'Cuantas fotos procesa cada vez que corre la tarea. Un tope evita que un error se coma el presupuesto de un jalón',
  NULL,'20','entero','operador',FALSE,4),
 ('captura.costo_aviso_usd','Interpretación','Aviso al pasar de (USD/día)',
  'Si el gasto del día pasa de aquí, la pantalla lo marca. No detiene nada: solo avisa',
  NULL,'5','texto','operador',FALSE,5)
ON CONFLICT (clave) DO NOTHING;

-- Si las llaves del modelo ya existían de un bloque anterior, se juntan aquí:
-- toda la interpretación se configura en una sola pantalla.
UPDATE app.configuracion SET grupo='Interpretación'
 WHERE clave LIKE 'modelo.%' OR clave IN ('captura.doble_lectura','captura.lote_max',
                                          'captura.costo_aviso_usd');

INSERT INTO app.permiso (permiso, modulo, accion, descripcion, sensible, orden) VALUES
 ('sistema.ejecutar','sistema','ejecutar',
  'Disparar a mano la interpretación de imágenes y las tareas programadas',
  FALSE, 90)
ON CONFLICT (permiso) DO NOTHING;

INSERT INTO app.rol_permiso (rol_id, permiso)
SELECT r.rol_id, 'sistema.ejecutar' FROM app.rol r WHERE r.rol_id IN ('root','operador')
ON CONFLICT DO NOTHING;

INSERT INTO app.regla_validacion
  (codigo,nombre,descripcion,formula,bloque,nivel,activa,parametros,es_sistema,orden)
VALUES ('R5','Las dos lecturas no coincidieron',
 'Con doble lectura activada, la celda se leyó distinto en cada pasada. El valor se deja vacío para que una persona lo capture viendo la foto',
 'lectura 1 = lectura 2','general','warn',TRUE,'{}'::jsonb,TRUE,55)
ON CONFLICT (codigo) DO NOTHING;
