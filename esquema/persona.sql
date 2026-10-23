
CREATE TABLE IF NOT EXISTS app.persona (
    persona_id  BIGSERIAL PRIMARY KEY,
    nombre      TEXT NOT NULL,
    tipo        TEXT NOT NULL DEFAULT 'encargado'
                CHECK (tipo IN ('encargado','supervisor','chofer','control_produccion','direccion','otro')),
    unidad_id   TEXT REFERENCES alze.dim_unidad,
    telefono    TEXT,
    notas       TEXT,
    activa      BOOLEAN NOT NULL DEFAULT TRUE,
    creada_en   TIMESTAMPTZ NOT NULL DEFAULT now()
);
COMMENT ON TABLE app.persona IS
 'Personas que aparecen en el papel aunque nunca entren al sistema: encargado, supervisor, chofer. Un usuario puede ligarse a una persona, pero no toda persona es usuario';

ALTER TABLE app.usuario ADD COLUMN IF NOT EXISTS persona_id BIGINT REFERENCES app.persona;

-- Los encargados ya detectados en los reportes pasan a ser personas
INSERT INTO app.persona (nombre, tipo, unidad_id, notas)
SELECT DISTINCT e.nombre, 'encargado', e.unidad_id, 'Detectado en los reportes transcritos'
FROM alze.dim_encargado e
WHERE NOT EXISTS (SELECT 1 FROM app.persona p WHERE p.nombre = e.nombre);

INSERT INTO app.persona (nombre, tipo, notas)
SELECT DISTINCT r.chofer, 'chofer', 'Detectado en los reportes transcritos'
FROM alze.reporte r
WHERE r.chofer IS NOT NULL AND r.chofer <> ''
  AND NOT EXISTS (SELECT 1 FROM app.persona p WHERE p.nombre = r.chofer);
