-- =====================================================================
-- ALZE — Base de datos de produccion avicola
-- DDL PostgreSQL 14+
-- Version 1.0 — 2026-08-09
--
-- Hoy los datos viven en CSV. Este DDL es el contrato: los CSV deben
-- poder cargarse aqui sin perder una sola restriccion. Si un CSV viola
-- este esquema, el CSV esta mal, no el esquema.
-- =====================================================================

CREATE SCHEMA IF NOT EXISTS alze;
SET search_path TO alze;

-- =====================================================================
-- 1. CATALOGOS
-- =====================================================================

CREATE TABLE dim_unidad (
    unidad_id       TEXT PRIMARY KEY,
    nombre          TEXT NOT NULL,
    tipo            TEXT NOT NULL CHECK (tipo IN ('produccion','crianza','desarrollo','crianza_desarrollo')),
    ubicacion       TEXT NOT NULL,
    municipio       TEXT NOT NULL,
    capacidad_aves  INTEGER NOT NULL CHECK (capacidad_aves > 0),
    activa          BOOLEAN NOT NULL DEFAULT TRUE
);
COMMENT ON TABLE dim_unidad IS '13 unidades productivas: S01-S11 postura, CC y CA crianza/desarrollo';

CREATE TABLE dim_caseta (
    caseta_id       TEXT PRIMARY KEY,
    unidad_id       TEXT NOT NULL REFERENCES dim_unidad,
    caseta          TEXT NOT NULL,
    capacidad_aves  INTEGER NOT NULL CHECK (capacidad_aves > 0),
    UNIQUE (unidad_id, caseta)
);
COMMENT ON COLUMN dim_caseta.caseta IS 'Caseta FISICA, sin decimal. El decimal (1.1) es de la parvada, no de la caseta';
COMMENT ON COLUMN dim_caseta.capacidad_aves IS 'La capacidad pertenece a la caseta fisica. Dos parvadas 1 y 1.1 COMPARTEN esta capacidad';

CREATE TABLE dim_silo (
    silo_id         TEXT PRIMARY KEY,
    unidad_id       TEXT NOT NULL REFERENCES dim_unidad,
    numero          SMALLINT NOT NULL CHECK (numero > 0),
    capacidad_kg    NUMERIC(10,2),
    UNIQUE (unidad_id, numero)
);
COMMENT ON TABLE dim_silo IS 'El alimento pertenece al silo, no a la caseta ni a la seccion. Varias casetas comparten silo';

CREATE TABLE caseta_silo (
    caseta_id       TEXT NOT NULL REFERENCES dim_caseta,
    silo_id         TEXT NOT NULL REFERENCES dim_silo,
    vigente_desde   DATE NOT NULL,
    vigente_hasta   DATE,
    PRIMARY KEY (caseta_id, vigente_desde),
    CHECK (vigente_hasta IS NULL OR vigente_hasta >= vigente_desde)
);
COMMENT ON TABLE caseta_silo IS 'Mapa muchos-a-uno con vigencia. PENDIENTE P-16: sin este mapa el tipo de alimento por caseta no es derivable donde hay mas de un silo';

CREATE TABLE dim_raza (
    raza            TEXT PRIMARY KEY,
    nombre          TEXT NOT NULL,
    color_huevo     TEXT NOT NULL CHECK (color_huevo IN ('blanco','rojo')),
    sistema_guia    TEXT CHECK (sistema_guia IN ('jaula','libre_de_jaulas')),
    fuente_estandar TEXT,
    en_operacion    BOOLEAN NOT NULL DEFAULT TRUE,
    notas           TEXT
);
COMMENT ON COLUMN dim_raza.color_huevo IS 'El color del huevo se DERIVA de aqui. Nunca se captura ni se almacena en los hechos';

CREATE TABLE dim_tipo_alimento (
    tipo_alimento   TEXT PRIMARY KEY,
    nombre          TEXT NOT NULL,
    etapa           TEXT NOT NULL CHECK (etapa IN ('crianza','desarrollo','postura')),
    orden           SMALLINT NOT NULL,
    alias_campo     TEXT
);
COMMENT ON COLUMN dim_tipo_alimento.alias_campo IS 'Como lo escribe el encargado en el papel: F1, F2, Fase 2, Booster. Separados por |';

CREATE TABLE dim_envase (
    tipo_envase     TEXT PRIMARY KEY,
    nombre          TEXT NOT NULL,
    rinde_cajas     NUMERIC(6,2),
    notas           TEXT
);
COMMENT ON COLUMN dim_envase.rinde_cajas IS 'Cuadre vs produccion: caja=1, paquete de cono=10, cinta=85';

CREATE TABLE dim_encargado (
    encargado_id    TEXT PRIMARY KEY,
    nombre          TEXT NOT NULL,
    unidad_id       TEXT REFERENCES dim_unidad,
    activo          BOOLEAN NOT NULL DEFAULT TRUE
);
COMMENT ON TABLE dim_encargado IS 'Necesario para vigilar el criterio subjetivo B1 vs manchado por persona';

-- =====================================================================
-- 2. REFERENCIA — estandares por genetica
-- =====================================================================

CREATE TABLE estandar (
    raza                TEXT NOT NULL REFERENCES dim_raza,
    semana              SMALLINT NOT NULL CHECK (semana BETWEEN 0 AND 130),
    pct_postura         NUMERIC(5,2) CHECK (pct_postura BETWEEN 0 AND 100),
    pct_postura_min     NUMERIC(5,2),
    pct_postura_max     NUMERIC(5,2),
    peso_huevo_g        NUMERIC(5,2),
    consumo_g_ave_dia   NUMERIC(5,1),
    conversion_kg_kg    NUMERIC(5,3),
    viabilidad_pct      NUMERIC(5,2),
    peso_corporal_g     INTEGER,
    fuente              TEXT,
    PRIMARY KEY (raza, semana)
);
COMMENT ON TABLE estandar IS 'LLAVE (raza, semana). Llavear solo por semana es error de diseno: no admite las tres geneticas';

-- =====================================================================
-- 3. ENTIDAD TEMPORAL — la parvada es la unidad de analisis
-- =====================================================================

CREATE TABLE parvada (
    parvada_id          TEXT PRIMARY KEY,
    caseta_id           TEXT NOT NULL REFERENCES dim_caseta,
    etiqueta_reporte    TEXT NOT NULL,
    raza                TEXT NOT NULL REFERENCES dim_raza,
    -- Ancla ABSOLUTA de la edad. Sin ella la edad solo se puede validar de
    -- forma relativa entre dos reportes: si el encargado arranca con una
    -- semana equivocada, el error se arrastra sin que nada lo detecte.
    fecha_nacimiento    DATE,
    fecha_ingreso       DATE NOT NULL,
    aves_alojadas       INTEGER NOT NULL CHECK (aves_alojadas > 0),
    edad_ingreso_sem    SMALLINT,
    fecha_salida        DATE,
    motivo_salida       TEXT CHECK (motivo_salida IN ('desecho','traslado','siniestro','fusion')),
    estado              TEXT NOT NULL CHECK (estado IN ('crianza','desarrollo','postura','desechada')),
    parvada_origen_id   TEXT REFERENCES parvada,
    CHECK (fecha_salida IS NULL OR fecha_salida >= fecha_ingreso)
);
COMMENT ON COLUMN parvada.parvada_id IS 'Formato legible: S03-C1-20250401 (unidad-caseta-fecha_ingreso)';
COMMENT ON COLUMN parvada.etiqueta_reporte IS 'Como aparece en el papel: 1 o 1.1. Es la llave de resolucion desde el reporte';
COMMENT ON COLUMN parvada.raza IS 'OBLIGATORIA Y SIN VALOR POR DEFECTO. Se fija al ingreso y no cambia nunca';
COMMENT ON COLUMN parvada.parvada_origen_id IS 'Si nacio de una division o fusion de casetas con decimal';

CREATE INDEX ix_parvada_resolucion ON parvada (caseta_id, etiqueta_reporte, fecha_ingreso, fecha_salida);

-- =====================================================================
-- 4. TRAZABILIDAD — una fila por foto de reporte
-- =====================================================================

CREATE TABLE reporte (
    reporte_id          TEXT PRIMARY KEY,
    unidad_id           TEXT NOT NULL REFERENCES dim_unidad,
    fecha               DATE NOT NULL,
    version             SMALLINT NOT NULL DEFAULT 1,
    archivo_origen      TEXT NOT NULL,
    archivo_canonico    TEXT,
    encargado_id        TEXT REFERENCES dim_encargado,
    supervisor          TEXT,
    chofer              TEXT,
    observaciones       TEXT,
    n_casetas_leidas    SMALLINT,
    -- MAQUINA DE ESTADOS. Ningun reporte pasa a 'validado' sin firma de Control de Produccion.
    --   transcrito     -> Claude leyo la foto y escribio los datos. PROVISIONALES.
    --   en_validacion  -> enviado a Control de Produccion, esperando dictamen.
    --   validado       -> Control de Produccion firmo. Los datos son REALES.
    --   devuelto       -> Control de Produccion encontro errores. Vuelve a transcripcion.
    --   rechazado      -> la foto no era transcribible.
    estado              TEXT NOT NULL DEFAULT 'transcrito'
                        CHECK (estado IN ('transcrito','en_validacion','validado','devuelto','rechazado')),
    motivo_rechazo      TEXT,
    procesado_en        TIMESTAMPTZ NOT NULL DEFAULT now(),
    procesado_por       TEXT NOT NULL,
    enviado_validacion_en TIMESTAMPTZ,
    UNIQUE (unidad_id, fecha, version)
);
COMMENT ON COLUMN reporte.reporte_id IS 'Formato canonico: 26-08-05-S03';
COMMENT ON COLUMN reporte.estado IS 'Un reporte solo llega a validado con una fila en validacion_control con resultado = aprobado';

-- Firma de Control de Produccion. Es lo que convierte un dato provisional en dato real.
CREATE TABLE validacion_control (
    validacion_control_id BIGSERIAL PRIMARY KEY,
    reporte_id      TEXT NOT NULL REFERENCES reporte,
    resultado       TEXT NOT NULL CHECK (resultado IN ('aprobado','aprobado_con_correcciones','devuelto')),
    validado_por    TEXT NOT NULL,
    validado_en     TIMESTAMPTZ NOT NULL DEFAULT now(),
    observaciones   TEXT,
    campos_corregidos SMALLINT NOT NULL DEFAULT 0,
    CHECK (resultado <> 'devuelto' OR observaciones IS NOT NULL)
);
COMMENT ON TABLE validacion_control IS 'Sin una fila aqui, los datos del reporte son PROVISIONALES. No se reportan a direccion como reales';
COMMENT ON COLUMN validacion_control.validado_por IS 'Persona de Control de Produccion. Nunca Claude — Claude no puede validar su propia transcripcion';

-- =====================================================================
-- 5. CAPA CRUDA — literal del papel. TODO ES TEXT A PROPOSITO.
--    Nunca se recalcula. Es la defensa cuando alguien discute un numero.
-- =====================================================================

CREATE TABLE raw_produccion (
    reporte_id      TEXT NOT NULL REFERENCES reporte,
    fila            SMALLINT NOT NULL,
    etiqueta_caseta TEXT,
    blanco_cajas TEXT, blanco_restos TEXT,
    roto1_cajas  TEXT, roto1_restos  TEXT,
    roto2_cajas  TEXT, roto2_restos  TEXT,
    manchado_cajas TEXT, manchado_restos TEXT,
    fragil1_cajas TEXT, fragil1_restos TEXT,
    fragil2_cajas TEXT, fragil2_restos TEXT,
    yema_cajas   TEXT, yema_restos   TEXT,
    b1_cajas     TEXT, b1_restos     TEXT,
    extra_cajas  TEXT, extra_restos  TEXT,
    total_cajas  TEXT, total_restos  TEXT,
    pct_prod     TEXT,
    PRIMARY KEY (reporte_id, fila)
);
COMMENT ON TABLE raw_produccion IS 'Literal. La notacion a+b se guarda como texto "3+67", sin normalizar';

CREATE TABLE raw_existencia (
    reporte_id      TEXT NOT NULL REFERENCES reporte,
    fila            SMALLINT NOT NULL,
    etiqueta_caseta TEXT,
    edad TEXT, ex_inicial TEXT, entradas TEXT,
    mortalidad TEXT, salidas TEXT, ex_final TEXT, pct_mor TEXT,
    PRIMARY KEY (reporte_id, fila)
);
COMMENT ON COLUMN raw_existencia.edad IS 'Literal "76.6". Es semana.dia, NO decimal. Se separa en la capa limpia';

CREATE TABLE raw_alimento (
    reporte_id      TEXT NOT NULL REFERENCES reporte,
    fila            SMALLINT NOT NULL,
    etiqueta_caseta TEXT,
    ex_inicial TEXT, entrada TEXT, consumo TEXT, ex_final TEXT,
    tipo_alimento TEXT,
    tinta TEXT CHECK (tinta IN ('negra','roja')),
    PRIMARY KEY (reporte_id, fila)
);
COMMENT ON COLUMN raw_alimento.tinta IS 'Un renglon en rojo con balance propio y cero aves es un SILO, no una caseta. No es error';

CREATE TABLE raw_envases (
    reporte_id      TEXT NOT NULL REFERENCES reporte,
    fila            SMALLINT NOT NULL,
    etiqueta_envase TEXT,
    ex_inicial TEXT, recibido TEXT, consumo TEXT, ex_final TEXT,
    PRIMARY KEY (reporte_id, fila)
);
COMMENT ON TABLE raw_envases IS 'Se registran en fracciones: 2 1/4, 2 1/2, 1/3. Literal';

-- =====================================================================
-- 6. CAPA LIMPIA — normalizada, tipada, en PIEZAS
--
--    TODO HECHO NACE 'provisional'. Solo la firma de Control de Produccion
--    lo pasa a 'validado'. Un indicador que se reporta a direccion como
--    real debe salir de datos validados o venir etiquetado como provisional.
-- =====================================================================

-- Dominio compartido por todas las tablas de hechos
-- Orden obligatorio en PostgreSQL: DEFAULT va ANTES de las restricciones.
CREATE DOMAIN estado_dato AS TEXT
    DEFAULT 'provisional'
    NOT NULL
    CHECK (VALUE IN ('provisional','validado','rechazado'));

CREATE TABLE fact_produccion (
    fecha               DATE NOT NULL,
    parvada_id          TEXT NOT NULL REFERENCES parvada,
    version             SMALLINT NOT NULL DEFAULT 1,
    vigente             BOOLEAN NOT NULL DEFAULT TRUE,
    estado              estado_dato,
    reporte_id          TEXT NOT NULL REFERENCES reporte,
    bueno_piezas        INTEGER CHECK (bueno_piezas    >= 0),
    b1_piezas           INTEGER CHECK (b1_piezas       >= 0),
    extra_piezas        INTEGER CHECK (extra_piezas    >= 0),
    roto1_piezas        INTEGER CHECK (roto1_piezas    >= 0),
    roto2_piezas        INTEGER CHECK (roto2_piezas    >= 0),
    manchado_piezas     INTEGER CHECK (manchado_piezas >= 0),
    fragil1_piezas      INTEGER CHECK (fragil1_piezas  >= 0),
    fragil2_piezas      INTEGER CHECK (fragil2_piezas  >= 0),
    yema_piezas         INTEGER CHECK (yema_piezas     >= 0),
    piezas_total        INTEGER CHECK (piezas_total    >= 0),
    pct_prod_declarado  NUMERIC(5,2),
    pct_prod_calculado  NUMERIC(5,2),
    PRIMARY KEY (fecha, parvada_id, version)
);
COMMENT ON TABLE fact_produccion IS 'Todo en PIEZAS. La caja es de 360 EXCEPTO extra que es de 240 — guardar cajas invita a multiplicar todo por 360';
COMMENT ON COLUMN fact_produccion.bueno_piezas IS 'Huevo bueno de primera. El color sale de la raza de la parvada, no de aqui';
COMMENT ON COLUMN fact_produccion.b1_piezas IS 'PRIMERA CALIDAD con imperfecciones leves. En bodega entra como peso 24. NUNCA sumar a segunda';
COMMENT ON COLUMN fact_produccion.roto2_piezas IS 'Roto1 y Roto2 son GRADOS DE SEVERIDAD distintos, no turnos. Nunca sumarlos entre si';

CREATE TABLE fact_existencia (
    fecha           DATE NOT NULL,
    parvada_id      TEXT NOT NULL REFERENCES parvada,
    version         SMALLINT NOT NULL DEFAULT 1,
    vigente         BOOLEAN NOT NULL DEFAULT TRUE,
    estado          estado_dato,
    reporte_id      TEXT NOT NULL REFERENCES reporte,
    edad_semanas    SMALLINT CHECK (edad_semanas BETWEEN 0 AND 130),
    -- DIA 0 a 6, NO 1 a 7. Confirmado con S03 caseta 2: 76.5 el 05-ago pasa a
    -- 77.0 el 07-ago. Con dias 1-7 habria dado 76.7. El dia 0 existe y el 7 no.
    edad_dia        SMALLINT CHECK (edad_dia BETWEEN 0 AND 6),
    edad_dias_total INTEGER GENERATED ALWAYS AS (edad_semanas * 7 + edad_dia) STORED,
    ex_inicial      INTEGER CHECK (ex_inicial >= 0),
    entradas        INTEGER NOT NULL DEFAULT 0 CHECK (entradas   >= 0),
    mortalidad      INTEGER CHECK (mortalidad >= 0),
    salidas         INTEGER NOT NULL DEFAULT 0 CHECK (salidas    >= 0),
    ex_final        INTEGER CHECK (ex_final   >= 0),
    pct_mortalidad  NUMERIC(6,4),
    PRIMARY KEY (fecha, parvada_id, version)
);
COMMENT ON COLUMN fact_existencia.edad_semanas IS 'La edad viene como semana.dia (76.6 = semana 76 dia 6). Guardarla como FLOAT es un dato corrupto que se ve valido';
COMMENT ON COLUMN fact_existencia.pct_mortalidad IS 'Si ex_inicial = 0 este campo es NULL, nunca 0';

CREATE TABLE fact_alimento_silo (
    fecha           DATE NOT NULL,
    silo_id         TEXT NOT NULL REFERENCES dim_silo,
    version         SMALLINT NOT NULL DEFAULT 1,
    vigente         BOOLEAN NOT NULL DEFAULT TRUE,
    estado          estado_dato,
    reporte_id      TEXT NOT NULL REFERENCES reporte,
    tipo_alimento   TEXT REFERENCES dim_tipo_alimento,
    ex_inicial_kg   NUMERIC(10,2) CHECK (ex_inicial_kg >= 0),
    entrada_kg      NUMERIC(10,2) CHECK (entrada_kg    >= 0),
    consumo_kg      NUMERIC(10,2) CHECK (consumo_kg    >= 0),
    ex_final_kg     NUMERIC(10,2) CHECK (ex_final_kg   >= 0),
    tinta           TEXT CHECK (tinta IN ('negra','roja')),
    PRIMARY KEY (fecha, silo_id, version)
);

CREATE TABLE fact_alimento_caseta (
    fecha       DATE NOT NULL,
    caseta_id   TEXT NOT NULL REFERENCES dim_caseta,
    version     SMALLINT NOT NULL DEFAULT 1,
    vigente     BOOLEAN NOT NULL DEFAULT TRUE,
    estado      estado_dato,
    reporte_id  TEXT NOT NULL REFERENCES reporte,
    silo_id     TEXT REFERENCES dim_silo,
    consumo_kg  NUMERIC(10,2) CHECK (consumo_kg >= 0),
    PRIMARY KEY (fecha, caseta_id, version)
);
COMMENT ON TABLE fact_alimento_caseta IS 'Grano CASETA FISICA, no parvada: el alimento entra a la caseta. silo_id queda NULL hasta resolver P-16';

CREATE TABLE fact_envases (
    fecha       DATE NOT NULL,
    unidad_id   TEXT NOT NULL REFERENCES dim_unidad,
    tipo_envase TEXT NOT NULL REFERENCES dim_envase,
    version     SMALLINT NOT NULL DEFAULT 1,
    vigente     BOOLEAN NOT NULL DEFAULT TRUE,
    estado      estado_dato,
    reporte_id  TEXT NOT NULL REFERENCES reporte,
    ex_inicial  NUMERIC(8,3),
    recibido    NUMERIC(8,3),
    consumo     NUMERIC(8,3),
    ex_final    NUMERIC(8,3),
    PRIMARY KEY (fecha, unidad_id, tipo_envase, version)
);
COMMENT ON TABLE fact_envases IS 'NUMERIC y no INTEGER: los envases se registran en fracciones (2 1/4)';

-- =====================================================================
-- 7. EL PORQUE — sin esta tabla el proyecto solo dice QUE paso
-- =====================================================================

CREATE TABLE incidencia (
    incidencia_id   BIGSERIAL PRIMARY KEY,
    fecha_inicio    DATE NOT NULL,
    fecha_fin       DATE,
    unidad_id       TEXT REFERENCES dim_unidad,
    caseta_id       TEXT REFERENCES dim_caseta,
    parvada_id      TEXT REFERENCES parvada,
    tipo            TEXT NOT NULL CHECK (tipo IN (
                        'vacunacion','cambio_fase_alimento','corte_agua','corte_luz',
                        'clima','sanitario','despique','cambio_encargado',
                        'mantenimiento','muda','division_parvada','fusion_parvada','otro')),
    descripcion     TEXT NOT NULL,
    severidad       TEXT CHECK (severidad IN ('baja','media','alta')),
    fuente          TEXT,
    registrado_en   TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (fecha_fin IS NULL OR fecha_fin >= fecha_inicio)
);
COMMENT ON TABLE incidencia IS 'Es lo que convierte un reporte en una decision. Sin esto la causa de una baja o una mejora nunca es demostrable';

-- =====================================================================
-- 8. AUDITORIA
-- =====================================================================

CREATE TABLE validacion (
    validacion_id   BIGSERIAL PRIMARY KEY,
    reporte_id      TEXT NOT NULL REFERENCES reporte,
    regla           TEXT NOT NULL,
    nivel           TEXT NOT NULL CHECK (nivel IN ('ok','warn','error')),
    entidad         TEXT,
    mensaje         TEXT NOT NULL,
    valor_esperado  TEXT,
    valor_hallado   TEXT,
    resuelta        BOOLEAN NOT NULL DEFAULT FALSE,
    resuelta_en     TIMESTAMPTZ,
    resuelta_por    TEXT,
    nota_resolucion TEXT
);
COMMENT ON COLUMN validacion.regla IS 'V1..V12 segun el skill alze-reporte-diario';

CREATE TABLE correccion (
    correccion_id   BIGSERIAL PRIMARY KEY,
    tabla           TEXT NOT NULL,
    llave           TEXT NOT NULL,
    campo           TEXT NOT NULL,
    valor_anterior  TEXT,
    valor_nuevo     TEXT,
    motivo          TEXT NOT NULL,
    origen          TEXT NOT NULL CHECK (origen IN ('claude','control_produccion','campo')),
    corregido_por   TEXT NOT NULL,
    corregido_en    TIMESTAMPTZ NOT NULL DEFAULT now()
);
COMMENT ON TABLE correccion IS 'Nada se sobrescribe. La version vieja se conserva y aqui queda el rastro de quien corrige que — es la senal para arreglar la captura en campo';

-- =====================================================================
-- 9. BODEGA PALMAR — hueco listo (P-06)
-- =====================================================================

CREATE TABLE recepcion_bodega (
    recepcion_id    BIGSERIAL PRIMARY KEY,
    fecha           DATE NOT NULL,
    unidad_id       TEXT NOT NULL REFERENCES dim_unidad,
    reporte_id      TEXT REFERENCES reporte,
    chofer          TEXT,
    cajas_recibidas INTEGER CHECK (cajas_recibidas >= 0),
    observaciones   TEXT
);
COMMENT ON TABLE recepcion_bodega IS 'Bodega recibe POR SECCION. Es la trazabilidad granja -> bodega';

CREATE TABLE clasificacion_peso (
    recepcion_id    BIGINT NOT NULL REFERENCES recepcion_bodega,
    calidad         TEXT NOT NULL CHECK (calidad IN (
                        'blanco','rojo','extra_blanco','extra_rojo',
                        'roto','fragil','yema','manchado')),
    -- NOT NULL con centinela 'na': PostgreSQL NO admite NULL en una PRIMARY KEY.
    -- Dejarlo nullable rompia la insercion de toda la segunda y los extra.
    escalon_peso    TEXT NOT NULL DEFAULT 'na' CHECK (escalon_peso IN (
                        '17','18','19','20_bajo','20_alto','21_bajo','21_alto',
                        '22_bajo','22_alto','23','24','na')),
    cajas           INTEGER NOT NULL CHECK (cajas >= 0),
    kg_por_caja     NUMERIC(5,2),
    PRIMARY KEY (recepcion_id, calidad, escalon_peso),
    -- La segmentacion por peso SOLO aplica a blanco y rojo
    CHECK ( (calidad IN ('blanco','rojo')     AND escalon_peso <> 'na')
         OR (calidad NOT IN ('blanco','rojo') AND escalon_peso  = 'na') )
);
COMMENT ON TABLE clasificacion_peso IS 'El peso por caja es proxy del peso del huevo y decide el cambio de fase de alimentacion. El B1 de campo entra aqui como peso 24';
COMMENT ON COLUMN clasificacion_peso.calidad IS 'En SEGUNDA (roto, fragil, yema, manchado) NO importa el color: es un solo producto';

-- =====================================================================
-- 10. VISTAS DERIVADAS — se regeneran, nunca se editan
-- =====================================================================

-- Resuelve (unidad, caseta, fecha) -> parvada_id
CREATE OR REPLACE VIEW v_parvada_vigente AS
SELECT p.parvada_id, c.unidad_id, c.caseta_id, p.etiqueta_reporte,
       p.raza, r.color_huevo, p.fecha_ingreso,
       COALESCE(p.fecha_salida, DATE '9999-12-31') AS fecha_fin
FROM parvada p
JOIN dim_caseta c ON c.caseta_id = p.caseta_id
JOIN dim_raza   r ON r.raza      = p.raza;

-- Vista maestra de analisis: produccion + existencia + raza + estandar de SU raza
CREATE OR REPLACE VIEW v_parvada_dia AS
SELECT
    e.fecha,
    e.parvada_id,
    c.unidad_id,
    c.caseta_id,
    p.etiqueta_reporte,
    p.raza,
    r.color_huevo,
    e.edad_semanas,
    e.edad_dia,
    e.ex_inicial,
    e.mortalidad,
    e.ex_final,
    e.pct_mortalidad,
    f.bueno_piezas,
    f.b1_piezas,
    f.extra_piezas,
    (COALESCE(f.bueno_piezas,0) + COALESCE(f.b1_piezas,0) + COALESCE(f.extra_piezas,0)) AS primera_piezas,
    (COALESCE(f.roto1_piezas,0) + COALESCE(f.roto2_piezas,0) + COALESCE(f.manchado_piezas,0)
   + COALESCE(f.fragil1_piezas,0) + COALESCE(f.fragil2_piezas,0) + COALESCE(f.yema_piezas,0)) AS segunda_piezas,
    f.piezas_total,
    f.pct_prod_calculado,
    e.estado                AS estado_dato,
    rp.estado               AS estado_reporte,
    s.pct_postura           AS estandar_pct_postura,
    CASE WHEN s.pct_postura IS NULL OR s.pct_postura = 0 THEN NULL
         ELSE ROUND(f.pct_prod_calculado / s.pct_postura * 100, 2)
    END                     AS pct_cumplimiento,
    CASE WHEN p.raza IS NULL OR s.pct_postura IS NULL          THEN 'sin_referencia'
         WHEN f.pct_prod_calculado >= s.pct_postura            THEN 'verde'
         WHEN f.pct_prod_calculado >= s.pct_postura - 5        THEN 'amarillo'
         ELSE 'rojo'
    END                     AS semaforo
FROM fact_existencia e
JOIN parvada     p  ON p.parvada_id = e.parvada_id
JOIN dim_caseta  c  ON c.caseta_id  = p.caseta_id
JOIN dim_raza    r  ON r.raza       = p.raza
JOIN reporte     rp ON rp.reporte_id = e.reporte_id
LEFT JOIN fact_produccion f
       ON f.fecha = e.fecha AND f.parvada_id = e.parvada_id AND f.vigente
LEFT JOIN estandar s
       ON s.raza = p.raza AND s.semana = e.edad_semanas
WHERE e.vigente;

COMMENT ON VIEW v_parvada_dia IS 'Incluye datos PROVISIONALES. Revisar estado_dato antes de reportar. Comparar % de postura crudo entre razas distintas produce una conclusion falsa: usar pct_cumplimiento';

-- Dato oficial: solo lo que Control de Produccion firmo.
-- Es la vista que alimenta cualquier reporte que se presente como real.
CREATE OR REPLACE VIEW v_parvada_dia_oficial AS
SELECT * FROM v_parvada_dia WHERE estado_dato = 'validado';

COMMENT ON VIEW v_parvada_dia_oficial IS 'Solo datos con firma de Control de Produccion. Todo indicador oficial sale de aqui';

-- Cola de trabajo de Control de Produccion
CREATE OR REPLACE VIEW v_pendiente_validacion AS
SELECT r.reporte_id, r.unidad_id, r.fecha, r.estado, r.encargado_id,
       r.procesado_en, r.enviado_validacion_en,
       COUNT(*) FILTER (WHERE v.nivel = 'error' AND NOT v.resuelta) AS errores_abiertos,
       COUNT(*) FILTER (WHERE v.nivel = 'warn'  AND NOT v.resuelta) AS avisos_abiertos,
       CURRENT_DATE - r.fecha                                       AS dias_sin_validar
FROM reporte r
LEFT JOIN validacion v ON v.reporte_id = r.reporte_id
WHERE r.estado IN ('transcrito','en_validacion','devuelto')
GROUP BY r.reporte_id, r.unidad_id, r.fecha, r.estado, r.encargado_id,
         r.procesado_en, r.enviado_validacion_en
ORDER BY errores_abiertos DESC, r.fecha;

COMMENT ON VIEW v_pendiente_validacion IS 'Lo que Control de Produccion tiene en cola. Ordenado por errores abiertos: primero lo que mas riesgo tiene';

-- Salud del proceso de captura
CREATE OR REPLACE VIEW v_cobertura_diaria AS
SELECT r.fecha,
       COUNT(DISTINCT r.unidad_id)                                    AS unidades_reportaron,
       (SELECT COUNT(*) FROM dim_unidad WHERE activa)                 AS unidades_activas,
       ROUND(COUNT(DISTINCT r.unidad_id)::NUMERIC
             / NULLIF((SELECT COUNT(*) FROM dim_unidad WHERE activa),0) * 100, 1) AS pct_cobertura
FROM reporte r
WHERE r.estado <> 'rechazado'
GROUP BY r.fecha;

-- Cobertura de VALIDACION: cuanto del dia ya es dato real, no solo transcrito
CREATE OR REPLACE VIEW v_cobertura_validacion AS
SELECT r.fecha,
       COUNT(*) FILTER (WHERE r.estado = 'validado')                 AS validados,
       COUNT(*) FILTER (WHERE r.estado IN ('transcrito','en_validacion')) AS provisionales,
       COUNT(*) FILTER (WHERE r.estado = 'devuelto')                 AS devueltos,
       ROUND(COUNT(*) FILTER (WHERE r.estado = 'validado')::NUMERIC
             / NULLIF(COUNT(*),0) * 100, 1)                          AS pct_validado
FROM reporte r
WHERE r.estado <> 'rechazado'
GROUP BY r.fecha;

-- Criterio subjetivo B1 vs manchado, por encargado
CREATE OR REPLACE VIEW v_criterio_b1 AS
SELECT rp.encargado_id, rp.unidad_id, DATE_TRUNC('month', f.fecha) AS mes,
       SUM(f.b1_piezas)       AS b1,
       SUM(f.manchado_piezas) AS manchado,
       ROUND(SUM(f.b1_piezas)::NUMERIC
             / NULLIF(SUM(f.b1_piezas) + SUM(f.manchado_piezas),0) * 100, 2) AS pct_b1
FROM fact_produccion f
JOIN reporte rp ON rp.reporte_id = f.reporte_id
WHERE f.vigente
GROUP BY rp.encargado_id, rp.unidad_id, DATE_TRUNC('month', f.fecha);

COMMENT ON VIEW v_criterio_b1 IS 'La frontera B1/manchado la juzga el encargado. Una desviacion grande vs su historico indica criterio distinto, no produccion distinta';

-- =====================================================================
-- 11. INDICES
-- =====================================================================

-- Solo UNA version puede estar vigente por llave de negocio.
-- Sin estos indices el versionado permite dos filas vigentes a la vez y
-- todo agregado duplicaria silenciosamente. Es el riesgo real del modelo.
CREATE UNIQUE INDEX ux_fact_prod_vigente
    ON fact_produccion      (fecha, parvada_id)               WHERE vigente;
CREATE UNIQUE INDEX ux_fact_exist_vigente
    ON fact_existencia      (fecha, parvada_id)               WHERE vigente;
CREATE UNIQUE INDEX ux_fact_alim_silo_vigente
    ON fact_alimento_silo   (fecha, silo_id)                  WHERE vigente;
CREATE UNIQUE INDEX ux_fact_alim_caseta_vigente
    ON fact_alimento_caseta (fecha, caseta_id)                WHERE vigente;
CREATE UNIQUE INDEX ux_fact_envases_vigente
    ON fact_envases         (fecha, unidad_id, tipo_envase)   WHERE vigente;

CREATE INDEX ix_fact_prod_fecha    ON fact_produccion (fecha)  WHERE vigente;
CREATE INDEX ix_fact_exist_fecha   ON fact_existencia (fecha)  WHERE vigente;
CREATE INDEX ix_fact_exist_parvada ON fact_existencia (parvada_id, fecha) WHERE vigente;
CREATE INDEX ix_incidencia_fecha   ON incidencia (fecha_inicio);
CREATE INDEX ix_incidencia_unidad  ON incidencia (unidad_id, fecha_inicio);
CREATE INDEX ix_validacion_abierta ON validacion (reporte_id) WHERE NOT resuelta;
CREATE INDEX ix_reporte_pendiente  ON reporte (fecha) WHERE estado IN ('transcrito','en_validacion','devuelto');
CREATE INDEX ix_fact_prod_estado   ON fact_produccion (estado) WHERE vigente;
CREATE INDEX ix_fact_exist_estado  ON fact_existencia (estado) WHERE vigente;
CREATE INDEX ix_val_control_rep    ON validacion_control (reporte_id);
