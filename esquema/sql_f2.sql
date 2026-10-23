-- ===================================================================
-- Fase 2 · Alertas por WhatsApp (C3)
--
-- Salen por la instancia de Evolution que ya esta pagada. Cero costo nuevo.
--
-- La regla que las hace utiles: una alerta que ya se mando NO se repite
-- hasta que la condicion cambie. Una alerta repetida se ignora, y una
-- alerta ignorada no sirve para nada.
-- ===================================================================
CREATE TABLE IF NOT EXISTS app.alerta (
    alerta_id    TEXT PRIMARY KEY,
    nombre       TEXT NOT NULL,
    descripcion  TEXT NOT NULL,
    activa       BOOLEAN NOT NULL DEFAULT FALSE,
    umbral       TEXT,
    destino      TEXT,
    orden        SMALLINT NOT NULL DEFAULT 0
);
COMMENT ON TABLE app.alerta IS
 'Que se vigila y con que umbral. Nacen apagadas: encender una alerta es decidir a quien se le va a interrumpir el dia';

CREATE TABLE IF NOT EXISTS app.alerta_enviada (
    envio_id     BIGSERIAL PRIMARY KEY,
    alerta_id    TEXT NOT NULL REFERENCES app.alerta,
    huella       TEXT NOT NULL,
    momento      TIMESTAMPTZ NOT NULL DEFAULT now(),
    destino      TEXT,
    mensaje      TEXT NOT NULL,
    simulada     BOOLEAN NOT NULL DEFAULT FALSE,
    entregada    BOOLEAN NOT NULL DEFAULT FALSE,
    respuesta    TEXT
);
COMMENT ON COLUMN app.alerta_enviada.huella IS
 'Identifica la CONDICION, no el envio: mientras la huella no cambie, no se vuelve a mandar';
COMMENT ON COLUMN app.alerta_enviada.simulada IS
 'true = se evaluo y se redacto, pero no se mando a nadie. Sirve para probar sin molestar';

CREATE INDEX IF NOT EXISTS ix_alerta_enviada ON app.alerta_enviada (alerta_id, momento DESC);
CREATE INDEX IF NOT EXISTS ix_alerta_huella ON app.alerta_enviada (huella, momento DESC);

INSERT INTO app.alerta (alerta_id,nombre,descripcion,activa,umbral,orden) VALUES
 ('unidad_sin_reportar','Unidad sin reportar',
  'Avisa si a cierta hora una unidad activa todavia no manda su reporte del dia',
  FALSE,'11:00',1),
 ('mortalidad_alta','Mortalidad alta',
  'Avisa cuando una parvada pasa del porcentaje de mortalidad diaria configurado',
  FALSE,'0.15',2),
 ('consumo_fuera_de_rango','Consumo de alimento fuera de rango',
  'Avisa cuando el consumo por ave se aleja del promedio de la propia parvada mas de lo permitido, en porcentaje',
  FALSE,'25',3),
 ('receptor_mudo','El receptor no recibe nada',
  'Avisa si Evolution lleva mas de N horas sin mandar un solo aviso: puede estar caido y las fotos de esas horas se pierden',
  FALSE,'24',4)
ON CONFLICT (alerta_id) DO NOTHING;

INSERT INTO app.configuracion
  (clave,grupo,etiqueta,descripcion,valor,valor_default,tipo,nivel_edicion,requerido,orden)
VALUES
 ('alertas.destino','Alertas','A quién se le avisa',
  'Numero o grupo de WhatsApp al que salen las alertas, en el formato de Evolution (por ejemplo 5215512345678@s.whatsapp.net o el jid del grupo). Vacio = no se manda nada',
  NULL,NULL,'texto','operador',FALSE,1),
 ('alertas.solo_simular','Alertas','Solo simular, no mandar',
  'Encendido, las alertas se evaluan y se redactan pero NO se envian. Sirve para ver que saldria antes de molestar a nadie. Nace encendido',
  NULL,'true','booleano','operador',FALSE,2),
 ('alertas.silencio_desde','Alertas','No molestar desde',
  'Hora a partir de la cual no se manda nada. Una alerta a las 3 de la manana no se atiende: molesta',
  NULL,'21:00','hora','operador',FALSE,3),
 ('alertas.silencio_hasta','Alertas','No molestar hasta',
  'Hora a partir de la cual se puede volver a mandar',
  NULL,'06:00','hora','operador',FALSE,4)
ON CONFLICT (clave) DO NOTHING;

INSERT INTO app.tarea (tarea_id,nombre,descripcion,activa,modo,intervalo_min,orden)
VALUES ('revisar_alertas','Revisar alertas',
 'Evalua las alertas encendidas y manda las que correspondan por WhatsApp. No cuesta dinero: sale por la instancia de Evolution que ya esta pagada.',
 FALSE,'intervalo',60,2)
ON CONFLICT (tarea_id) DO NOTHING;

INSERT INTO app.permiso (permiso, modulo, accion, descripcion, sensible, orden) VALUES
 ('alertas.ver','alertas','ver','Ver las alertas y lo que se ha mandado', FALSE, 70),
 ('alertas.editar','alertas','editar','Encender, apagar y ajustar alertas', FALSE, 71)
ON CONFLICT (permiso) DO NOTHING;

INSERT INTO app.rol_permiso (rol_id, permiso)
SELECT r.rol_id, p.permiso FROM app.rol r, (VALUES ('alertas.ver'),('alertas.editar')) p(permiso)
WHERE (r.rol_id IN ('root','operador')) OR (r.rol_id='consulta' AND p.permiso='alertas.ver')
ON CONFLICT DO NOTHING;
