
CREATE TABLE IF NOT EXISTS alze.imagen (
    imagen_id     BIGSERIAL PRIMARY KEY,
    huella        TEXT NOT NULL UNIQUE,
    nombre_origen TEXT NOT NULL,
    ruta          TEXT NOT NULL,
    bytes         INTEGER NOT NULL CHECK (bytes > 0),
    origen        TEXT NOT NULL CHECK (origen IN ('webhook','manual','importada')),
    remitente     TEXT,
    grupo_jid     TEXT,
    mensaje_id    TEXT,
    recibida_en   TIMESTAMPTZ NOT NULL DEFAULT now(),
    recibida_por  TEXT,
    estado        TEXT NOT NULL DEFAULT 'recibida'
                  CHECK (estado IN ('recibida','identificada','procesada','descartada','ilegible')),
    unidad_id     TEXT REFERENCES alze.dim_unidad,
    fecha_detectada DATE,
    reporte_id    TEXT REFERENCES alze.reporte,
    confianza     NUMERIC(5,2),
    nota          TEXT
);
COMMENT ON TABLE alze.imagen IS
 'Toda foto que entra, venga del grupo o cargada a mano. El archivo original nunca se modifica: es el respaldo de cualquier cifra que despues aparezca en un reporte';
COMMENT ON COLUMN alze.imagen.huella IS
 'SHA-256 del archivo. Es lo que evita procesar dos veces la misma foto reenviada';
COMMENT ON COLUMN alze.imagen.estado IS
 'recibida = guardada, falta identificar seccion y fecha (eso lo hace B5)';

CREATE INDEX IF NOT EXISTS ix_imagen_estado ON alze.imagen (estado, recibida_en DESC);
CREATE INDEX IF NOT EXISTS ix_imagen_reporte ON alze.imagen (reporte_id);

INSERT INTO app.configuracion
  (clave,grupo,etiqueta,descripcion,valor,valor_default,tipo,nivel_edicion,requerido,orden)
VALUES
 ('evolution.webhook_token','WhatsApp','Token del webhook',
  'Clave que Evolution debe mandar en el encabezado x-alze-token. Sin ella solo se aceptan avisos de la red interna',
  NULL,NULL,'secreto','root',FALSE,7),
 ('evolution.ultimo_contacto','WhatsApp','Último aviso recibido',
  'Se actualiza solo cada vez que Evolution manda algo. No se edita a mano',
  NULL,NULL,'texto','root',FALSE,8),
 ('evolution.horas_sin_recibir','WhatsApp','Horas sin recibir antes de avisar',
  'Si el receptor pasa este tiempo sin noticias, el inicio lo marca',
  '24','24','entero','operador',FALSE,9)
ON CONFLICT (clave) DO NOTHING;
