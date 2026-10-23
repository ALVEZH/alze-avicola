-- ===================================================================
-- C6 · Laboratorio (solo root)
--
-- Un lugar para correr la cadena paso a paso y ver qué devuelve cada
-- pieza, sin escribir nada hasta que se pida explícitamente. Es de root
-- porque permite gastar dinero en llamadas al modelo y porque enseña
-- salidas crudas que fuera de contexto se malinterpretan.
-- ===================================================================
INSERT INTO app.permiso (permiso, modulo, accion, descripcion, sensible, orden) VALUES
 ('sistema.laboratorio','sistema','laboratorio',
  'Correr la interpretacion paso a paso y ver las salidas crudas del modelo',
  TRUE, 95)
ON CONFLICT (permiso) DO NOTHING;

-- Solo root. Es a proposito: no se otorga a operador ni a consulta.
INSERT INTO app.rol_permiso (rol_id, permiso)
SELECT 'root', 'sistema.laboratorio'
ON CONFLICT DO NOTHING;

DELETE FROM app.rol_permiso
 WHERE permiso = 'sistema.laboratorio' AND rol_id <> 'root';

CREATE TABLE IF NOT EXISTS app.laboratorio (
    ensayo_id   BIGSERIAL PRIMARY KEY,
    imagen_id   BIGINT REFERENCES alze.imagen ON DELETE CASCADE,
    paso        TEXT NOT NULL,
    corrida_en  TIMESTAMPTZ NOT NULL DEFAULT now(),
    usuario_txt TEXT NOT NULL,
    en_seco     BOOLEAN NOT NULL DEFAULT TRUE,
    simulado    BOOLEAN NOT NULL DEFAULT FALSE,
    segundos    NUMERIC(8,2),
    costo_usd   NUMERIC(10,4),
    resumen     TEXT,
    salida      JSONB
);
COMMENT ON TABLE app.laboratorio IS
 'Bitacora de los ensayos del laboratorio. "en_seco" quiere decir que el paso NO escribio en la base; "simulado" que la lectura vino de un cliente de demostracion y por tanto no se puede guardar';
COMMENT ON COLUMN app.laboratorio.simulado IS
 'Una lectura simulada sirve para recorrer el flujo sin gastar, pero NUNCA se puede guardar: seria meter datos inventados en la base';

CREATE INDEX IF NOT EXISTS ix_laboratorio_imagen ON app.laboratorio (imagen_id, corrida_en DESC);
