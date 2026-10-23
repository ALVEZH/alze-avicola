-- ===================================================================
-- Fase 3 · Bitácora de la aplicación (E3) y ámbito por unidad (A2)
--
-- La bitácora existe para que un error se pueda ver desde la pantalla y
-- no haya que entrar por SSH a leer el journal. Cuando Victor pruebe con
-- el grupo real, esto es lo que le va a decir qué pasó.
-- ===================================================================
CREATE TABLE IF NOT EXISTS app.bitacora (
    entrada_id  BIGSERIAL PRIMARY KEY,
    momento     TIMESTAMPTZ NOT NULL DEFAULT now(),
    nivel       TEXT NOT NULL DEFAULT 'error'
                CHECK (nivel IN ('info','aviso','error')),
    origen      TEXT NOT NULL,
    mensaje     TEXT NOT NULL,
    ruta        TEXT,
    usuario_txt TEXT,
    ip          TEXT,
    detalle     TEXT
);
COMMENT ON TABLE app.bitacora IS
 'Lo que fallo, visto desde la aplicacion. Existe para no tener que entrar por SSH a leer el journal cuando algo se rompe';
COMMENT ON COLUMN app.bitacora.detalle IS
 'La traza tecnica. Se guarda recortada: lo que importa es la primera linea y donde reviento';

CREATE INDEX IF NOT EXISTS ix_bitacora_momento ON app.bitacora (momento DESC);
CREATE INDEX IF NOT EXISTS ix_bitacora_nivel ON app.bitacora (nivel, momento DESC);

INSERT INTO app.permiso (permiso, modulo, accion, descripcion, sensible, orden) VALUES
 ('sistema.bitacora','sistema','bitacora',
  'Ver la bitacora de errores de la aplicacion', FALSE, 92)
ON CONFLICT (permiso) DO NOTHING;

INSERT INTO app.rol_permiso (rol_id, permiso)
SELECT r.rol_id, 'sistema.bitacora' FROM app.rol r WHERE r.rol_id IN ('root','operador')
ON CONFLICT DO NOTHING;

INSERT INTO app.configuracion
  (clave,grupo,etiqueta,descripcion,valor,valor_default,tipo,nivel_edicion,requerido,orden)
VALUES
 ('bitacora.dias','Sistema','Días que se guarda la bitácora',
  'Las entradas más viejas se borran solas. Guardar todo para siempre no ayuda a nadie y llena el disco',
  NULL,'60','entero','root',FALSE,5)
ON CONFLICT (clave) DO NOTHING;
