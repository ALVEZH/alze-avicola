--
-- PostgreSQL database dump
--

\restrict loCBfhGp5fNwPd51nE7vKilkNGP3m7QPgJGScIopHgIUYIqx3ZweRHDjOXWwkCq

-- Dumped from database version 16.15 (Ubuntu 16.15-0ubuntu0.24.04.1)
-- Dumped by pg_dump version 16.15 (Ubuntu 16.15-0ubuntu0.24.04.1)

SET statement_timeout = 0;
SET lock_timeout = 0;
SET idle_in_transaction_session_timeout = 0;
SET client_encoding = 'UTF8';
SET standard_conforming_strings = on;
SELECT pg_catalog.set_config('search_path', '', false);
SET check_function_bodies = false;
SET xmloption = content;
SET client_min_messages = warning;
SET row_security = off;

--
-- Name: alze; Type: SCHEMA; Schema: -; Owner: -
--

CREATE SCHEMA alze;


--
-- Name: app; Type: SCHEMA; Schema: -; Owner: -
--

CREATE SCHEMA app;


--
-- Name: estado_dato; Type: DOMAIN; Schema: alze; Owner: -
--

CREATE DOMAIN alze.estado_dato AS text NOT NULL DEFAULT 'provisional'::text
	CONSTRAINT estado_dato_check CHECK ((VALUE = ANY (ARRAY['provisional'::text, 'validado'::text, 'rechazado'::text])));


SET default_tablespace = '';

SET default_table_access_method = heap;

--
-- Name: caseta_silo; Type: TABLE; Schema: alze; Owner: -
--

CREATE TABLE alze.caseta_silo (
    caseta_id text NOT NULL,
    silo_id text NOT NULL,
    vigente_desde date NOT NULL,
    vigente_hasta date,
    CONSTRAINT caseta_silo_check CHECK (((vigente_hasta IS NULL) OR (vigente_hasta >= vigente_desde)))
);


--
-- Name: TABLE caseta_silo; Type: COMMENT; Schema: alze; Owner: -
--

COMMENT ON TABLE alze.caseta_silo IS 'Mapa muchos-a-uno con vigencia. PENDIENTE P-16: sin este mapa el tipo de alimento por caseta no es derivable donde hay mas de un silo';


--
-- Name: cierre_dia; Type: TABLE; Schema: alze; Owner: -
--

CREATE TABLE alze.cierre_dia (
    fecha date NOT NULL,
    cerrado_en timestamp with time zone DEFAULT now() NOT NULL,
    usuario_id bigint,
    usuario_txt text NOT NULL,
    persona_id bigint,
    reportes integer DEFAULT 0 NOT NULL,
    nota text
);


--
-- Name: TABLE cierre_dia; Type: COMMENT; Schema: alze; Owner: -
--

COMMENT ON TABLE alze.cierre_dia IS 'La firma del dia completo, con doble rastro: el usuario que la captura y la persona que responde por el dato';


--
-- Name: clasificacion_peso; Type: TABLE; Schema: alze; Owner: -
--

CREATE TABLE alze.clasificacion_peso (
    recepcion_id bigint NOT NULL,
    calidad text NOT NULL,
    escalon_peso text DEFAULT 'na'::text NOT NULL,
    cajas integer NOT NULL,
    kg_por_caja numeric(5,2),
    CONSTRAINT clasificacion_peso_cajas_check CHECK ((cajas >= 0)),
    CONSTRAINT clasificacion_peso_calidad_check CHECK ((calidad = ANY (ARRAY['blanco'::text, 'rojo'::text, 'extra_blanco'::text, 'extra_rojo'::text, 'roto'::text, 'fragil'::text, 'yema'::text, 'manchado'::text]))),
    CONSTRAINT clasificacion_peso_check CHECK ((((calidad = ANY (ARRAY['blanco'::text, 'rojo'::text])) AND (escalon_peso <> 'na'::text)) OR ((calidad <> ALL (ARRAY['blanco'::text, 'rojo'::text])) AND (escalon_peso = 'na'::text)))),
    CONSTRAINT clasificacion_peso_escalon_peso_check CHECK ((escalon_peso = ANY (ARRAY['17'::text, '18'::text, '19'::text, '20_bajo'::text, '20_alto'::text, '21_bajo'::text, '21_alto'::text, '22_bajo'::text, '22_alto'::text, '23'::text, '24'::text, 'na'::text])))
);


--
-- Name: TABLE clasificacion_peso; Type: COMMENT; Schema: alze; Owner: -
--

COMMENT ON TABLE alze.clasificacion_peso IS 'El peso por caja es proxy del peso del huevo y decide el cambio de fase de alimentacion. El B1 de campo entra aqui como peso 24';


--
-- Name: COLUMN clasificacion_peso.calidad; Type: COMMENT; Schema: alze; Owner: -
--

COMMENT ON COLUMN alze.clasificacion_peso.calidad IS 'En SEGUNDA (roto, fragil, yema, manchado) NO importa el color: es un solo producto';


--
-- Name: correccion; Type: TABLE; Schema: alze; Owner: -
--

CREATE TABLE alze.correccion (
    correccion_id bigint NOT NULL,
    tabla text NOT NULL,
    llave text NOT NULL,
    campo text NOT NULL,
    valor_anterior text,
    valor_nuevo text,
    motivo text NOT NULL,
    origen text NOT NULL,
    corregido_por text NOT NULL,
    corregido_en timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT correccion_origen_check CHECK ((origen = ANY (ARRAY['claude'::text, 'control_produccion'::text, 'campo'::text])))
);


--
-- Name: TABLE correccion; Type: COMMENT; Schema: alze; Owner: -
--

COMMENT ON TABLE alze.correccion IS 'Nada se sobrescribe. La version vieja se conserva y aqui queda el rastro de quien corrige que — es la senal para arreglar la captura en campo';


--
-- Name: correccion_correccion_id_seq; Type: SEQUENCE; Schema: alze; Owner: -
--

CREATE SEQUENCE alze.correccion_correccion_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: correccion_correccion_id_seq; Type: SEQUENCE OWNED BY; Schema: alze; Owner: -
--

ALTER SEQUENCE alze.correccion_correccion_id_seq OWNED BY alze.correccion.correccion_id;


--
-- Name: dim_caseta; Type: TABLE; Schema: alze; Owner: -
--

CREATE TABLE alze.dim_caseta (
    caseta_id text NOT NULL,
    unidad_id text NOT NULL,
    caseta text NOT NULL,
    capacidad_aves integer NOT NULL,
    CONSTRAINT dim_caseta_capacidad_aves_check CHECK ((capacidad_aves > 0))
);


--
-- Name: COLUMN dim_caseta.caseta; Type: COMMENT; Schema: alze; Owner: -
--

COMMENT ON COLUMN alze.dim_caseta.caseta IS 'Caseta FISICA, sin decimal. El decimal (1.1) es de la parvada, no de la caseta';


--
-- Name: COLUMN dim_caseta.capacidad_aves; Type: COMMENT; Schema: alze; Owner: -
--

COMMENT ON COLUMN alze.dim_caseta.capacidad_aves IS 'La capacidad pertenece a la caseta fisica. Dos parvadas 1 y 1.1 COMPARTEN esta capacidad';


--
-- Name: dim_encargado; Type: TABLE; Schema: alze; Owner: -
--

CREATE TABLE alze.dim_encargado (
    encargado_id text NOT NULL,
    nombre text NOT NULL,
    unidad_id text,
    activo boolean DEFAULT true NOT NULL
);


--
-- Name: TABLE dim_encargado; Type: COMMENT; Schema: alze; Owner: -
--

COMMENT ON TABLE alze.dim_encargado IS 'Necesario para vigilar el criterio subjetivo B1 vs manchado por persona';


--
-- Name: dim_envase; Type: TABLE; Schema: alze; Owner: -
--

CREATE TABLE alze.dim_envase (
    tipo_envase text NOT NULL,
    nombre text NOT NULL,
    rinde_cajas numeric(6,2),
    notas text
);


--
-- Name: COLUMN dim_envase.rinde_cajas; Type: COMMENT; Schema: alze; Owner: -
--

COMMENT ON COLUMN alze.dim_envase.rinde_cajas IS 'Cuadre vs produccion: caja=1, paquete de cono=10, cinta=85';


--
-- Name: dim_raza; Type: TABLE; Schema: alze; Owner: -
--

CREATE TABLE alze.dim_raza (
    raza text NOT NULL,
    nombre text NOT NULL,
    color_huevo text NOT NULL,
    sistema_guia text,
    fuente_estandar text,
    en_operacion boolean DEFAULT true NOT NULL,
    notas text,
    CONSTRAINT dim_raza_color_huevo_check CHECK ((color_huevo = ANY (ARRAY['blanco'::text, 'rojo'::text]))),
    CONSTRAINT dim_raza_sistema_guia_check CHECK ((sistema_guia = ANY (ARRAY['jaula'::text, 'libre_de_jaulas'::text])))
);


--
-- Name: COLUMN dim_raza.color_huevo; Type: COMMENT; Schema: alze; Owner: -
--

COMMENT ON COLUMN alze.dim_raza.color_huevo IS 'El color del huevo se DERIVA de aqui. Nunca se captura ni se almacena en los hechos';


--
-- Name: dim_silo; Type: TABLE; Schema: alze; Owner: -
--

CREATE TABLE alze.dim_silo (
    silo_id text NOT NULL,
    unidad_id text NOT NULL,
    numero smallint NOT NULL,
    capacidad_kg numeric(10,2),
    CONSTRAINT dim_silo_numero_check CHECK ((numero > 0))
);


--
-- Name: TABLE dim_silo; Type: COMMENT; Schema: alze; Owner: -
--

COMMENT ON TABLE alze.dim_silo IS 'El alimento pertenece al silo, no a la caseta ni a la seccion. Varias casetas comparten silo';


--
-- Name: dim_tipo_alimento; Type: TABLE; Schema: alze; Owner: -
--

CREATE TABLE alze.dim_tipo_alimento (
    tipo_alimento text NOT NULL,
    nombre text NOT NULL,
    etapa text NOT NULL,
    orden smallint NOT NULL,
    alias_campo text,
    CONSTRAINT dim_tipo_alimento_etapa_check CHECK ((etapa = ANY (ARRAY['crianza'::text, 'desarrollo'::text, 'postura'::text])))
);


--
-- Name: COLUMN dim_tipo_alimento.alias_campo; Type: COMMENT; Schema: alze; Owner: -
--

COMMENT ON COLUMN alze.dim_tipo_alimento.alias_campo IS 'Como lo escribe el encargado en el papel: F1, F2, Fase 2, Booster. Separados por |';


--
-- Name: dim_unidad; Type: TABLE; Schema: alze; Owner: -
--

CREATE TABLE alze.dim_unidad (
    unidad_id text NOT NULL,
    nombre text NOT NULL,
    tipo text NOT NULL,
    ubicacion text NOT NULL,
    municipio text NOT NULL,
    capacidad_aves integer NOT NULL,
    activa boolean DEFAULT true NOT NULL,
    CONSTRAINT dim_unidad_capacidad_aves_check CHECK ((capacidad_aves > 0)),
    CONSTRAINT dim_unidad_tipo_check CHECK ((tipo = ANY (ARRAY['produccion'::text, 'crianza'::text, 'desarrollo'::text, 'crianza_desarrollo'::text])))
);


--
-- Name: TABLE dim_unidad; Type: COMMENT; Schema: alze; Owner: -
--

COMMENT ON TABLE alze.dim_unidad IS '13 unidades productivas: S01-S11 postura, CC y CA crianza/desarrollo';


--
-- Name: estandar; Type: TABLE; Schema: alze; Owner: -
--

CREATE TABLE alze.estandar (
    raza text NOT NULL,
    semana smallint NOT NULL,
    pct_postura numeric(5,2),
    pct_postura_min numeric(5,2),
    pct_postura_max numeric(5,2),
    peso_huevo_g numeric(5,2),
    consumo_g_ave_dia numeric(5,1),
    conversion_kg_kg numeric(5,3),
    viabilidad_pct numeric(5,2),
    peso_corporal_g integer,
    fuente text,
    CONSTRAINT estandar_pct_postura_check CHECK (((pct_postura >= (0)::numeric) AND (pct_postura <= (100)::numeric))),
    CONSTRAINT estandar_semana_check CHECK (((semana >= 0) AND (semana <= 130)))
);


--
-- Name: TABLE estandar; Type: COMMENT; Schema: alze; Owner: -
--

COMMENT ON TABLE alze.estandar IS 'LLAVE (raza, semana). Llavear solo por semana es error de diseno: no admite las tres geneticas';


--
-- Name: fact_alimento_caseta; Type: TABLE; Schema: alze; Owner: -
--

CREATE TABLE alze.fact_alimento_caseta (
    fecha date NOT NULL,
    caseta_id text NOT NULL,
    version smallint DEFAULT 1 NOT NULL,
    vigente boolean DEFAULT true NOT NULL,
    estado alze.estado_dato,
    reporte_id text NOT NULL,
    silo_id text,
    consumo_kg numeric(10,2),
    CONSTRAINT fact_alimento_caseta_consumo_kg_check CHECK ((consumo_kg >= (0)::numeric))
);


--
-- Name: TABLE fact_alimento_caseta; Type: COMMENT; Schema: alze; Owner: -
--

COMMENT ON TABLE alze.fact_alimento_caseta IS 'Grano CASETA FISICA, no parvada: el alimento entra a la caseta. silo_id queda NULL hasta resolver P-16';


--
-- Name: fact_alimento_silo; Type: TABLE; Schema: alze; Owner: -
--

CREATE TABLE alze.fact_alimento_silo (
    fecha date NOT NULL,
    silo_id text NOT NULL,
    version smallint DEFAULT 1 NOT NULL,
    vigente boolean DEFAULT true NOT NULL,
    estado alze.estado_dato,
    reporte_id text NOT NULL,
    tipo_alimento text,
    ex_inicial_kg numeric(10,2),
    entrada_kg numeric(10,2),
    consumo_kg numeric(10,2),
    ex_final_kg numeric(10,2),
    tinta text,
    CONSTRAINT fact_alimento_silo_consumo_kg_check CHECK ((consumo_kg >= (0)::numeric)),
    CONSTRAINT fact_alimento_silo_entrada_kg_check CHECK ((entrada_kg >= (0)::numeric)),
    CONSTRAINT fact_alimento_silo_ex_final_kg_check CHECK ((ex_final_kg >= (0)::numeric)),
    CONSTRAINT fact_alimento_silo_ex_inicial_kg_check CHECK ((ex_inicial_kg >= (0)::numeric)),
    CONSTRAINT fact_alimento_silo_tinta_check CHECK ((tinta = ANY (ARRAY['negra'::text, 'roja'::text])))
);


--
-- Name: fact_envases; Type: TABLE; Schema: alze; Owner: -
--

CREATE TABLE alze.fact_envases (
    fecha date NOT NULL,
    unidad_id text NOT NULL,
    tipo_envase text NOT NULL,
    version smallint DEFAULT 1 NOT NULL,
    vigente boolean DEFAULT true NOT NULL,
    estado alze.estado_dato,
    reporte_id text NOT NULL,
    ex_inicial numeric(8,3),
    recibido numeric(8,3),
    consumo numeric(8,3),
    ex_final numeric(8,3)
);


--
-- Name: TABLE fact_envases; Type: COMMENT; Schema: alze; Owner: -
--

COMMENT ON TABLE alze.fact_envases IS 'NUMERIC y no INTEGER: los envases se registran en fracciones (2 1/4)';


--
-- Name: fact_existencia; Type: TABLE; Schema: alze; Owner: -
--

CREATE TABLE alze.fact_existencia (
    fecha date NOT NULL,
    parvada_id text NOT NULL,
    version smallint DEFAULT 1 NOT NULL,
    vigente boolean DEFAULT true NOT NULL,
    estado alze.estado_dato,
    reporte_id text NOT NULL,
    edad_semanas smallint,
    edad_dia smallint,
    edad_dias_total integer GENERATED ALWAYS AS (((edad_semanas * 7) + edad_dia)) STORED,
    ex_inicial integer,
    entradas integer DEFAULT 0 NOT NULL,
    mortalidad integer,
    salidas integer DEFAULT 0 NOT NULL,
    ex_final integer,
    pct_mortalidad numeric(9,4),
    CONSTRAINT fact_existencia_edad_dia_check CHECK (((edad_dia >= 0) AND (edad_dia <= 6))),
    CONSTRAINT fact_existencia_edad_semanas_check CHECK (((edad_semanas >= 0) AND (edad_semanas <= 130))),
    CONSTRAINT fact_existencia_entradas_check CHECK ((entradas >= 0)),
    CONSTRAINT fact_existencia_ex_final_check CHECK ((ex_final >= 0)),
    CONSTRAINT fact_existencia_ex_inicial_check CHECK ((ex_inicial >= 0)),
    CONSTRAINT fact_existencia_mortalidad_check CHECK ((mortalidad >= 0)),
    CONSTRAINT fact_existencia_salidas_check CHECK ((salidas >= 0))
);


--
-- Name: COLUMN fact_existencia.edad_semanas; Type: COMMENT; Schema: alze; Owner: -
--

COMMENT ON COLUMN alze.fact_existencia.edad_semanas IS 'La edad viene como semana.dia (76.6 = semana 76 dia 6). Guardarla como FLOAT es un dato corrupto que se ve valido';


--
-- Name: COLUMN fact_existencia.pct_mortalidad; Type: COMMENT; Schema: alze; Owner: -
--

COMMENT ON COLUMN alze.fact_existencia.pct_mortalidad IS 'NUMERIC(9,4): el 100% es un valor real posible y una transcripcion mala puede dar mas. Se guarda y V10 lo marca, en vez de tronar la carga';


--
-- Name: fact_produccion; Type: TABLE; Schema: alze; Owner: -
--

CREATE TABLE alze.fact_produccion (
    fecha date NOT NULL,
    parvada_id text NOT NULL,
    version smallint DEFAULT 1 NOT NULL,
    vigente boolean DEFAULT true NOT NULL,
    estado alze.estado_dato,
    reporte_id text NOT NULL,
    bueno_piezas integer,
    b1_piezas integer,
    extra_piezas integer,
    roto1_piezas integer,
    roto2_piezas integer,
    manchado_piezas integer,
    fragil1_piezas integer,
    fragil2_piezas integer,
    yema_piezas integer,
    piezas_total integer,
    pct_prod_declarado numeric(5,2),
    pct_prod_calculado numeric(5,2),
    CONSTRAINT fact_produccion_b1_piezas_check CHECK ((b1_piezas >= 0)),
    CONSTRAINT fact_produccion_bueno_piezas_check CHECK ((bueno_piezas >= 0)),
    CONSTRAINT fact_produccion_extra_piezas_check CHECK ((extra_piezas >= 0)),
    CONSTRAINT fact_produccion_fragil1_piezas_check CHECK ((fragil1_piezas >= 0)),
    CONSTRAINT fact_produccion_fragil2_piezas_check CHECK ((fragil2_piezas >= 0)),
    CONSTRAINT fact_produccion_manchado_piezas_check CHECK ((manchado_piezas >= 0)),
    CONSTRAINT fact_produccion_piezas_total_check CHECK ((piezas_total >= 0)),
    CONSTRAINT fact_produccion_roto1_piezas_check CHECK ((roto1_piezas >= 0)),
    CONSTRAINT fact_produccion_roto2_piezas_check CHECK ((roto2_piezas >= 0)),
    CONSTRAINT fact_produccion_yema_piezas_check CHECK ((yema_piezas >= 0))
);


--
-- Name: TABLE fact_produccion; Type: COMMENT; Schema: alze; Owner: -
--

COMMENT ON TABLE alze.fact_produccion IS 'Todo en PIEZAS. La caja es de 360 EXCEPTO extra que es de 240 — guardar cajas invita a multiplicar todo por 360';


--
-- Name: COLUMN fact_produccion.bueno_piezas; Type: COMMENT; Schema: alze; Owner: -
--

COMMENT ON COLUMN alze.fact_produccion.bueno_piezas IS 'Huevo bueno de primera. El color sale de la raza de la parvada, no de aqui';


--
-- Name: COLUMN fact_produccion.b1_piezas; Type: COMMENT; Schema: alze; Owner: -
--

COMMENT ON COLUMN alze.fact_produccion.b1_piezas IS 'PRIMERA CALIDAD con imperfecciones leves. En bodega entra como peso 24. NUNCA sumar a segunda';


--
-- Name: COLUMN fact_produccion.roto2_piezas; Type: COMMENT; Schema: alze; Owner: -
--

COMMENT ON COLUMN alze.fact_produccion.roto2_piezas IS 'Roto1 y Roto2 son GRADOS DE SEVERIDAD distintos, no turnos. Nunca sumarlos entre si';


--
-- Name: imagen; Type: TABLE; Schema: alze; Owner: -
--

CREATE TABLE alze.imagen (
    imagen_id bigint NOT NULL,
    huella text NOT NULL,
    nombre_origen text NOT NULL,
    ruta text NOT NULL,
    bytes integer NOT NULL,
    origen text NOT NULL,
    remitente text,
    grupo_jid text,
    mensaje_id text,
    recibida_en timestamp with time zone DEFAULT now() NOT NULL,
    recibida_por text,
    estado text DEFAULT 'recibida'::text NOT NULL,
    unidad_id text,
    fecha_detectada date,
    reporte_id text,
    confianza numeric(5,2),
    nota text,
    ancho integer,
    alto integer,
    nitidez numeric(8,2),
    CONSTRAINT imagen_bytes_check CHECK ((bytes > 0)),
    CONSTRAINT imagen_estado_check CHECK ((estado = ANY (ARRAY['recibida'::text, 'identificada'::text, 'procesada'::text, 'descartada'::text, 'ilegible'::text, 'en_proceso'::text, 'error'::text]))),
    CONSTRAINT imagen_origen_check CHECK ((origen = ANY (ARRAY['webhook'::text, 'manual'::text, 'importada'::text])))
);


--
-- Name: TABLE imagen; Type: COMMENT; Schema: alze; Owner: -
--

COMMENT ON TABLE alze.imagen IS 'Toda foto que entra, venga del grupo o cargada a mano. El archivo original nunca se modifica: es el respaldo de cualquier cifra que despues aparezca en un reporte';


--
-- Name: COLUMN imagen.huella; Type: COMMENT; Schema: alze; Owner: -
--

COMMENT ON COLUMN alze.imagen.huella IS 'SHA-256 del archivo. Es lo que evita procesar dos veces la misma foto reenviada';


--
-- Name: COLUMN imagen.estado; Type: COMMENT; Schema: alze; Owner: -
--

COMMENT ON COLUMN alze.imagen.estado IS 'recibida = guardada, falta identificar seccion y fecha (eso lo hace B5)';


--
-- Name: COLUMN imagen.nitidez; Type: COMMENT; Schema: alze; Owner: -
--

COMMENT ON COLUMN alze.imagen.nitidez IS 'Desviacion estandar del realce de bordes. Una foto movida o desenfocada da un numero bajo. Se mide al recibirla, sin costo';


--
-- Name: imagen_imagen_id_seq; Type: SEQUENCE; Schema: alze; Owner: -
--

CREATE SEQUENCE alze.imagen_imagen_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: imagen_imagen_id_seq; Type: SEQUENCE OWNED BY; Schema: alze; Owner: -
--

ALTER SEQUENCE alze.imagen_imagen_id_seq OWNED BY alze.imagen.imagen_id;


--
-- Name: incidencia; Type: TABLE; Schema: alze; Owner: -
--

CREATE TABLE alze.incidencia (
    incidencia_id bigint NOT NULL,
    fecha_inicio date NOT NULL,
    fecha_fin date,
    unidad_id text,
    caseta_id text,
    parvada_id text,
    tipo text NOT NULL,
    descripcion text NOT NULL,
    severidad text,
    fuente text,
    registrado_en timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT incidencia_check CHECK (((fecha_fin IS NULL) OR (fecha_fin >= fecha_inicio))),
    CONSTRAINT incidencia_severidad_check CHECK ((severidad = ANY (ARRAY['baja'::text, 'media'::text, 'alta'::text]))),
    CONSTRAINT incidencia_tipo_check CHECK ((tipo = ANY (ARRAY['vacunacion'::text, 'cambio_fase_alimento'::text, 'corte_agua'::text, 'corte_luz'::text, 'clima'::text, 'sanitario'::text, 'despique'::text, 'cambio_encargado'::text, 'mantenimiento'::text, 'muda'::text, 'division_parvada'::text, 'fusion_parvada'::text, 'otro'::text])))
);


--
-- Name: TABLE incidencia; Type: COMMENT; Schema: alze; Owner: -
--

COMMENT ON TABLE alze.incidencia IS 'Es lo que convierte un reporte en una decision. Sin esto la causa de una baja o una mejora nunca es demostrable';


--
-- Name: incidencia_incidencia_id_seq; Type: SEQUENCE; Schema: alze; Owner: -
--

CREATE SEQUENCE alze.incidencia_incidencia_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: incidencia_incidencia_id_seq; Type: SEQUENCE OWNED BY; Schema: alze; Owner: -
--

ALTER SEQUENCE alze.incidencia_incidencia_id_seq OWNED BY alze.incidencia.incidencia_id;


--
-- Name: interpretacion; Type: TABLE; Schema: alze; Owner: -
--

CREATE TABLE alze.interpretacion (
    interpretacion_id bigint NOT NULL,
    imagen_id bigint,
    reporte_id text,
    corrida_en timestamp with time zone DEFAULT now() NOT NULL,
    modelo text,
    lecturas smallint DEFAULT 1 NOT NULL,
    tokens_entrada integer DEFAULT 0 NOT NULL,
    tokens_salida integer DEFAULT 0 NOT NULL,
    costo_usd numeric(10,4),
    segundos numeric(8,2),
    discrepancias integer DEFAULT 0 NOT NULL,
    disparada_por text,
    detalle jsonb,
    CONSTRAINT interpretacion_lecturas_check CHECK (((lecturas >= 1) AND (lecturas <= 3)))
);


--
-- Name: TABLE interpretacion; Type: COMMENT; Schema: alze; Owner: -
--

COMMENT ON TABLE alze.interpretacion IS 'Una fila por cada vez que se mandó una foto al modelo. Guarda costo, tiempo y en qué celdas no coincidieron las dos lecturas';


--
-- Name: COLUMN interpretacion.lecturas; Type: COMMENT; Schema: alze; Owner: -
--

COMMENT ON COLUMN alze.interpretacion.lecturas IS '2 = doble lectura independiente. Donde las dos no coinciden el valor se deja en null y se marca: nunca se escoge la mas probable';


--
-- Name: COLUMN interpretacion.discrepancias; Type: COMMENT; Schema: alze; Owner: -
--

COMMENT ON COLUMN alze.interpretacion.discrepancias IS 'Celdas en las que las dos lecturas difirieron. Es el indicador de que tan legible estaba la foto';


--
-- Name: interpretacion_interpretacion_id_seq; Type: SEQUENCE; Schema: alze; Owner: -
--

CREATE SEQUENCE alze.interpretacion_interpretacion_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: interpretacion_interpretacion_id_seq; Type: SEQUENCE OWNED BY; Schema: alze; Owner: -
--

ALTER SEQUENCE alze.interpretacion_interpretacion_id_seq OWNED BY alze.interpretacion.interpretacion_id;


--
-- Name: parvada; Type: TABLE; Schema: alze; Owner: -
--

CREATE TABLE alze.parvada (
    parvada_id text NOT NULL,
    caseta_id text NOT NULL,
    etiqueta_reporte text NOT NULL,
    raza text,
    fecha_nacimiento date,
    fecha_ingreso date,
    aves_alojadas integer,
    edad_ingreso_sem smallint,
    fecha_salida date,
    motivo_salida text,
    estado text NOT NULL,
    parvada_origen_id text,
    edad_ref text,
    fecha_edad_ref date,
    aves_existencia_ref integer,
    origen text,
    estado_dato text DEFAULT 'provisional'::text,
    observaciones text,
    CONSTRAINT parvada_aves_alojadas_check CHECK ((aves_alojadas > 0)),
    CONSTRAINT parvada_check CHECK (((fecha_salida IS NULL) OR (fecha_salida >= fecha_ingreso))),
    CONSTRAINT parvada_estado_check CHECK ((estado = ANY (ARRAY['crianza'::text, 'desarrollo'::text, 'postura'::text, 'desechada'::text, 'vacia'::text, 'por_confirmar'::text]))),
    CONSTRAINT parvada_motivo_salida_check CHECK ((motivo_salida = ANY (ARRAY['desecho'::text, 'traslado'::text, 'siniestro'::text, 'fusion'::text])))
);


--
-- Name: COLUMN parvada.parvada_id; Type: COMMENT; Schema: alze; Owner: -
--

COMMENT ON COLUMN alze.parvada.parvada_id IS 'Formato legible: S03-C1-20250401 (unidad-caseta-fecha_ingreso)';


--
-- Name: COLUMN parvada.etiqueta_reporte; Type: COMMENT; Schema: alze; Owner: -
--

COMMENT ON COLUMN alze.parvada.etiqueta_reporte IS 'Como aparece en el papel: 1 o 1.1. Es la llave de resolucion desde el reporte';


--
-- Name: COLUMN parvada.raza; Type: COMMENT; Schema: alze; Owner: -
--

COMMENT ON COLUMN alze.parvada.raza IS 'NULL = sin_referencia. Nunca se asume la raza mayoritaria (regla D8)';


--
-- Name: COLUMN parvada.fecha_ingreso; Type: COMMENT; Schema: alze; Owner: -
--

COMMENT ON COLUMN alze.parvada.fecha_ingreso IS 'NULL permitido a proposito: P-01b abierto. Un null explicito vale mas que una fecha inventada';


--
-- Name: COLUMN parvada.parvada_origen_id; Type: COMMENT; Schema: alze; Owner: -
--

COMMENT ON COLUMN alze.parvada.parvada_origen_id IS 'Si nacio de una division o fusion de casetas con decimal';


--
-- Name: raw_alimento; Type: TABLE; Schema: alze; Owner: -
--

CREATE TABLE alze.raw_alimento (
    reporte_id text NOT NULL,
    fila smallint NOT NULL,
    etiqueta_caseta text,
    ex_inicial text,
    entrada text,
    consumo text,
    ex_final text,
    tipo_alimento text,
    tinta text,
    es_silo text,
    CONSTRAINT raw_alimento_tinta_check CHECK ((tinta = ANY (ARRAY['negra'::text, 'roja'::text])))
);


--
-- Name: COLUMN raw_alimento.tinta; Type: COMMENT; Schema: alze; Owner: -
--

COMMENT ON COLUMN alze.raw_alimento.tinta IS 'Un renglon en rojo con balance propio y cero aves es un SILO, no una caseta. No es error';


--
-- Name: raw_envases; Type: TABLE; Schema: alze; Owner: -
--

CREATE TABLE alze.raw_envases (
    reporte_id text NOT NULL,
    fila smallint NOT NULL,
    etiqueta_envase text,
    ex_inicial text,
    recibido text,
    consumo text,
    ex_final text
);


--
-- Name: TABLE raw_envases; Type: COMMENT; Schema: alze; Owner: -
--

COMMENT ON TABLE alze.raw_envases IS 'Se registran en fracciones: 2 1/4, 2 1/2, 1/3. Literal';


--
-- Name: raw_existencia; Type: TABLE; Schema: alze; Owner: -
--

CREATE TABLE alze.raw_existencia (
    reporte_id text NOT NULL,
    fila smallint NOT NULL,
    etiqueta_caseta text,
    edad text,
    ex_inicial text,
    entradas text,
    mortalidad text,
    salidas text,
    ex_final text,
    pct_mor text
);


--
-- Name: COLUMN raw_existencia.edad; Type: COMMENT; Schema: alze; Owner: -
--

COMMENT ON COLUMN alze.raw_existencia.edad IS 'Literal "76.6". Es semana.dia, NO decimal. Se separa en la capa limpia';


--
-- Name: raw_produccion; Type: TABLE; Schema: alze; Owner: -
--

CREATE TABLE alze.raw_produccion (
    reporte_id text NOT NULL,
    fila smallint NOT NULL,
    etiqueta_caseta text,
    blanco_cajas text,
    blanco_restos text,
    roto1_cajas text,
    roto1_restos text,
    roto2_cajas text,
    roto2_restos text,
    manchado_cajas text,
    manchado_restos text,
    fragil1_cajas text,
    fragil1_restos text,
    fragil2_cajas text,
    fragil2_restos text,
    yema_cajas text,
    yema_restos text,
    b1_cajas text,
    b1_restos text,
    extra_cajas text,
    extra_restos text,
    total_cajas text,
    total_restos text,
    pct_prod text
);


--
-- Name: TABLE raw_produccion; Type: COMMENT; Schema: alze; Owner: -
--

COMMENT ON TABLE alze.raw_produccion IS 'Literal. La notacion a+b se guarda como texto "3+67", sin normalizar';


--
-- Name: recepcion_bodega; Type: TABLE; Schema: alze; Owner: -
--

CREATE TABLE alze.recepcion_bodega (
    recepcion_id bigint NOT NULL,
    fecha date NOT NULL,
    unidad_id text NOT NULL,
    reporte_id text,
    chofer text,
    cajas_recibidas integer,
    observaciones text,
    CONSTRAINT recepcion_bodega_cajas_recibidas_check CHECK ((cajas_recibidas >= 0))
);


--
-- Name: TABLE recepcion_bodega; Type: COMMENT; Schema: alze; Owner: -
--

COMMENT ON TABLE alze.recepcion_bodega IS 'Bodega recibe POR SECCION. Es la trazabilidad granja -> bodega';


--
-- Name: recepcion_bodega_recepcion_id_seq; Type: SEQUENCE; Schema: alze; Owner: -
--

CREATE SEQUENCE alze.recepcion_bodega_recepcion_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: recepcion_bodega_recepcion_id_seq; Type: SEQUENCE OWNED BY; Schema: alze; Owner: -
--

ALTER SEQUENCE alze.recepcion_bodega_recepcion_id_seq OWNED BY alze.recepcion_bodega.recepcion_id;


--
-- Name: reporte; Type: TABLE; Schema: alze; Owner: -
--

CREATE TABLE alze.reporte (
    reporte_id text NOT NULL,
    unidad_id text NOT NULL,
    fecha date NOT NULL,
    version smallint DEFAULT 1 NOT NULL,
    archivo_origen text NOT NULL,
    archivo_canonico text,
    encargado_id text,
    supervisor text,
    chofer text,
    observaciones text,
    n_casetas_leidas smallint,
    estado text DEFAULT 'transcrito'::text NOT NULL,
    motivo_rechazo text,
    procesado_en timestamp with time zone DEFAULT now() NOT NULL,
    procesado_por text NOT NULL,
    enviado_validacion_en timestamp with time zone,
    encargado text,
    cotejado_en timestamp with time zone,
    cotejado_por text,
    cotejo_nota text,
    CONSTRAINT reporte_estado_check CHECK ((estado = ANY (ARRAY['transcrito'::text, 'en_validacion'::text, 'validado'::text, 'devuelto'::text, 'rechazado'::text])))
);


--
-- Name: COLUMN reporte.reporte_id; Type: COMMENT; Schema: alze; Owner: -
--

COMMENT ON COLUMN alze.reporte.reporte_id IS 'Formato canonico: 26-08-05-S03';


--
-- Name: COLUMN reporte.estado; Type: COMMENT; Schema: alze; Owner: -
--

COMMENT ON COLUMN alze.reporte.estado IS 'Un reporte solo llega a validado con una fila en validacion_control con resultado = aprobado';


--
-- Name: COLUMN reporte.encargado; Type: COMMENT; Schema: alze; Owner: -
--

COMMENT ON COLUMN alze.reporte.encargado IS 'Quien firma el reporte en la granja, leido del encabezado del papel. Es la llave para saber de quien vienen las fotos ilegibles';


--
-- Name: COLUMN reporte.cotejado_en; Type: COMMENT; Schema: alze; Owner: -
--

COMMENT ON COLUMN alze.reporte.cotejado_en IS 'Cuando una persona comparo la interpretacion contra la foto. NO es la firma: la firma es el cierre del dia';


--
-- Name: v_calidad_foto; Type: VIEW; Schema: alze; Owner: -
--

CREATE VIEW alze.v_calidad_foto AS
 SELECT i.imagen_id,
    i.recibida_en,
    i.origen,
    i.remitente,
    i.recibida_por,
    i.bytes,
    i.ancho,
    i.alto,
        CASE
            WHEN ((i.ancho IS NULL) OR (i.alto IS NULL)) THEN NULL::numeric
            ELSE round((((i.ancho)::numeric * (i.alto)::numeric) / 1000000.0), 2)
        END AS megapixeles,
    i.nitidez,
    i.estado,
    i.nota,
    i.reporte_id,
    COALESCE(r.unidad_id, i.unidad_id) AS unidad_id,
    COALESCE(r.encargado, i.remitente) AS encargado,
    COALESCE(r.fecha, i.fecha_detectada) AS fecha,
    COALESCE(x.discrepancias, 0) AS discrepancias,
    x.corrida_en AS leida_en,
        CASE
            WHEN (i.estado = 'ilegible'::text) THEN 'ilegible'::text
            WHEN (i.estado = 'descartada'::text) THEN 'descartada'::text
            WHEN (i.reporte_id IS NULL) THEN 'sin leer'::text
            WHEN (COALESCE(x.discrepancias, 0) = 0) THEN 'legible'::text
            ELSE 'con dudas'::text
        END AS resultado
   FROM ((alze.imagen i
     LEFT JOIN alze.reporte r ON ((r.reporte_id = i.reporte_id)))
     LEFT JOIN LATERAL ( SELECT ip.discrepancias,
            ip.corrida_en
           FROM alze.interpretacion ip
          WHERE (ip.imagen_id = i.imagen_id)
          ORDER BY ip.corrida_en DESC
         LIMIT 1) x ON (true));


--
-- Name: VIEW v_calidad_foto; Type: COMMENT; Schema: alze; Owner: -
--

COMMENT ON VIEW alze.v_calidad_foto IS 'Una fila por foto con su calidad tecnica y su calidad de lectura. Los umbrales NO viven aqui: son configuracion, y se aplican al mostrar';


--
-- Name: v_cobertura_dia; Type: VIEW; Schema: alze; Owner: -
--

CREATE VIEW alze.v_cobertura_dia AS
 SELECT d.fecha,
    ( SELECT count(*) AS count
           FROM alze.dim_unidad
          WHERE dim_unidad.activa) AS unidades_activas,
    count(DISTINCT r.unidad_id) AS unidades_con_reporte,
    count(DISTINCT r.unidad_id) FILTER (WHERE (r.estado = 'validado'::text)) AS unidades_validadas
   FROM (( SELECT DISTINCT reporte.fecha
           FROM alze.reporte) d
     LEFT JOIN alze.reporte r ON ((r.fecha = d.fecha)))
  GROUP BY d.fecha;


--
-- Name: VIEW v_cobertura_dia; Type: COMMENT; Schema: alze; Owner: -
--

COMMENT ON VIEW alze.v_cobertura_dia IS 'Cuantas unidades reportaron y de esas cuantas quedaron firmadas. Son dos numeros distintos: capturar no es validar';


--
-- Name: v_cobertura_diaria; Type: VIEW; Schema: alze; Owner: -
--

CREATE VIEW alze.v_cobertura_diaria AS
 SELECT fecha,
    count(DISTINCT unidad_id) AS unidades_reportaron,
    ( SELECT count(*) AS count
           FROM alze.dim_unidad
          WHERE dim_unidad.activa) AS unidades_activas,
    round((((count(DISTINCT unidad_id))::numeric / (NULLIF(( SELECT count(*) AS count
           FROM alze.dim_unidad
          WHERE dim_unidad.activa), 0))::numeric) * (100)::numeric), 1) AS pct_cobertura
   FROM alze.reporte r
  WHERE (estado <> 'rechazado'::text)
  GROUP BY fecha;


--
-- Name: v_cobertura_validacion; Type: VIEW; Schema: alze; Owner: -
--

CREATE VIEW alze.v_cobertura_validacion AS
 SELECT fecha,
    count(*) FILTER (WHERE (estado = 'validado'::text)) AS validados,
    count(*) FILTER (WHERE (estado = ANY (ARRAY['transcrito'::text, 'en_validacion'::text]))) AS provisionales,
    count(*) FILTER (WHERE (estado = 'devuelto'::text)) AS devueltos,
    round((((count(*) FILTER (WHERE (estado = 'validado'::text)))::numeric / (NULLIF(count(*), 0))::numeric) * (100)::numeric), 1) AS pct_validado
   FROM alze.reporte r
  WHERE (estado <> 'rechazado'::text)
  GROUP BY fecha;


--
-- Name: v_criterio_b1; Type: VIEW; Schema: alze; Owner: -
--

CREATE VIEW alze.v_criterio_b1 AS
 SELECT rp.encargado_id,
    rp.unidad_id,
    date_trunc('month'::text, (f.fecha)::timestamp with time zone) AS mes,
    sum(f.b1_piezas) AS b1,
    sum(f.manchado_piezas) AS manchado,
    round((((sum(f.b1_piezas))::numeric / (NULLIF((sum(f.b1_piezas) + sum(f.manchado_piezas)), 0))::numeric) * (100)::numeric), 2) AS pct_b1
   FROM (alze.fact_produccion f
     JOIN alze.reporte rp ON ((rp.reporte_id = f.reporte_id)))
  WHERE f.vigente
  GROUP BY rp.encargado_id, rp.unidad_id, (date_trunc('month'::text, (f.fecha)::timestamp with time zone));


--
-- Name: VIEW v_criterio_b1; Type: COMMENT; Schema: alze; Owner: -
--

COMMENT ON VIEW alze.v_criterio_b1 IS 'La frontera B1/manchado la juzga el encargado. Una desviacion grande vs su historico indica criterio distinto, no produccion distinta';


--
-- Name: validacion; Type: TABLE; Schema: alze; Owner: -
--

CREATE TABLE alze.validacion (
    validacion_id bigint NOT NULL,
    reporte_id text NOT NULL,
    regla text NOT NULL,
    nivel text NOT NULL,
    entidad text,
    mensaje text NOT NULL,
    valor_esperado text,
    valor_hallado text,
    resuelta boolean DEFAULT false NOT NULL,
    resuelta_en timestamp with time zone,
    resuelta_por text,
    nota_resolucion text,
    CONSTRAINT validacion_nivel_check CHECK ((nivel = ANY (ARRAY['ok'::text, 'warn'::text, 'error'::text, 'no_verificable'::text])))
);


--
-- Name: COLUMN validacion.regla; Type: COMMENT; Schema: alze; Owner: -
--

COMMENT ON COLUMN alze.validacion.regla IS 'V1..V12 segun el skill alze-reporte-diario';


--
-- Name: v_dia; Type: VIEW; Schema: alze; Owner: -
--

CREATE VIEW alze.v_dia AS
 WITH reportes AS (
         SELECT r.fecha,
            count(*) AS reportes,
            count(*) FILTER (WHERE (r.cotejado_en IS NOT NULL)) AS cotejados,
            count(*) FILTER (WHERE (r.estado = 'validado'::text)) AS validados
           FROM alze.reporte r
          GROUP BY r.fecha
        ), fotos AS (
         SELECT COALESCE(i.fecha_detectada, (i.recibida_en)::date) AS fecha,
            count(*) AS fotos,
            count(*) FILTER (WHERE (i.estado = 'recibida'::text)) AS sin_leer,
            count(*) FILTER (WHERE (i.estado = 'ilegible'::text)) AS ilegibles
           FROM alze.imagen i
          WHERE (i.estado <> 'descartada'::text)
          GROUP BY COALESCE(i.fecha_detectada, (i.recibida_en)::date)
        ), dudas AS (
         SELECT r.fecha,
            count(*) AS celdas_en_duda
           FROM (alze.validacion v
             JOIN alze.reporte r ON ((r.reporte_id = v.reporte_id)))
          WHERE ((NOT v.resuelta) AND (v.nivel = ANY (ARRAY['warn'::text, 'error'::text])))
          GROUP BY r.fecha
        )
 SELECT d.fecha,
    COALESCE(rp.reportes, (0)::bigint) AS reportes,
    COALESCE(rp.cotejados, (0)::bigint) AS cotejados,
    COALESCE(rp.validados, (0)::bigint) AS validados,
    COALESCE(f.fotos, (0)::bigint) AS fotos,
    COALESCE(f.sin_leer, (0)::bigint) AS sin_leer,
    COALESCE(f.ilegibles, (0)::bigint) AS ilegibles,
    COALESCE(du.celdas_en_duda, (0)::bigint) AS celdas_en_duda,
    c.cerrado_en,
    c.usuario_txt AS cerrado_por,
    c.persona_id,
    (c.fecha IS NOT NULL) AS cerrado
   FROM ((((( SELECT reportes.fecha
           FROM reportes
        UNION
         SELECT fotos.fecha
           FROM fotos) d
     LEFT JOIN reportes rp ON ((rp.fecha = d.fecha)))
     LEFT JOIN fotos f ON ((f.fecha = d.fecha)))
     LEFT JOIN dudas du ON ((du.fecha = d.fecha)))
     LEFT JOIN alze.cierre_dia c ON ((c.fecha = d.fecha)));


--
-- Name: VIEW v_dia; Type: COMMENT; Schema: alze; Owner: -
--

COMMENT ON VIEW alze.v_dia IS 'Avance del dia: fotos que llegaron, cuantas faltan por leer, cuantas se cotejaron y si el dia ya se firmo';


--
-- Name: validacion_control; Type: TABLE; Schema: alze; Owner: -
--

CREATE TABLE alze.validacion_control (
    validacion_control_id bigint NOT NULL,
    reporte_id text NOT NULL,
    resultado text NOT NULL,
    validado_por text NOT NULL,
    validado_en timestamp with time zone DEFAULT now() NOT NULL,
    observaciones text,
    campos_corregidos smallint DEFAULT 0 NOT NULL,
    usuario_id bigint,
    persona_id bigint,
    CONSTRAINT validacion_control_check CHECK (((resultado <> 'devuelto'::text) OR (observaciones IS NOT NULL))),
    CONSTRAINT validacion_control_resultado_check CHECK ((resultado = ANY (ARRAY['aprobado'::text, 'aprobado_con_correcciones'::text, 'devuelto'::text])))
);


--
-- Name: TABLE validacion_control; Type: COMMENT; Schema: alze; Owner: -
--

COMMENT ON TABLE alze.validacion_control IS 'Sin una fila aqui, los datos del reporte son PROVISIONALES. No se reportan a direccion como reales';


--
-- Name: COLUMN validacion_control.validado_por; Type: COMMENT; Schema: alze; Owner: -
--

COMMENT ON COLUMN alze.validacion_control.validado_por IS 'Respaldo textual. Conserva el nombre aunque la persona o el usuario se borren';


--
-- Name: COLUMN validacion_control.usuario_id; Type: COMMENT; Schema: alze; Owner: -
--

COMMENT ON COLUMN alze.validacion_control.usuario_id IS 'QUIEN LO CAPTURA. Usuario con sesion iniciada. Obligatorio: es el rastro tecnico';


--
-- Name: COLUMN validacion_control.persona_id; Type: COMMENT; Schema: alze; Owner: -
--

COMMENT ON COLUMN alze.validacion_control.persona_id IS 'QUIEN FIRMA como responsable. Por omision es la persona ligada al usuario que captura, pero puede ser otra del catalogo: quien opera el sistema no siempre es quien responde por el dato';


--
-- Name: persona; Type: TABLE; Schema: app; Owner: -
--

CREATE TABLE app.persona (
    persona_id bigint NOT NULL,
    nombre text NOT NULL,
    tipo text DEFAULT 'encargado'::text NOT NULL,
    unidad_id text,
    telefono text,
    notas text,
    activa boolean DEFAULT true NOT NULL,
    creada_en timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT persona_tipo_check CHECK ((tipo = ANY (ARRAY['encargado'::text, 'supervisor'::text, 'chofer'::text, 'control_produccion'::text, 'direccion'::text, 'otro'::text])))
);


--
-- Name: TABLE persona; Type: COMMENT; Schema: app; Owner: -
--

COMMENT ON TABLE app.persona IS 'Personas que aparecen en el papel aunque nunca entren al sistema: encargado, supervisor, chofer. Un usuario puede ligarse a una persona, pero no toda persona es usuario';


--
-- Name: usuario; Type: TABLE; Schema: app; Owner: -
--

CREATE TABLE app.usuario (
    usuario_id bigint NOT NULL,
    usuario text NOT NULL,
    nombre text NOT NULL,
    correo text,
    rol_id text NOT NULL,
    clave_hash text NOT NULL,
    debe_cambiar_clave boolean DEFAULT true NOT NULL,
    activo boolean DEFAULT true NOT NULL,
    unidad_id text,
    telefono text,
    intentos_fallidos smallint DEFAULT 0 NOT NULL,
    bloqueado_hasta timestamp with time zone,
    ultimo_acceso timestamp with time zone,
    creado_en timestamp with time zone DEFAULT now() NOT NULL,
    creado_por bigint,
    persona_id bigint,
    CONSTRAINT usuario_usuario_check CHECK ((usuario = lower(usuario)))
);


--
-- Name: COLUMN usuario.unidad_id; Type: COMMENT; Schema: app; Owner: -
--

COMMENT ON COLUMN app.usuario.unidad_id IS 'Ambito de datos. NULL = ve todas las unidades';


--
-- Name: COLUMN usuario.bloqueado_hasta; Type: COMMENT; Schema: app; Owner: -
--

COMMENT ON COLUMN app.usuario.bloqueado_hasta IS 'Bloqueo temporal tras intentos fallidos. Defensa basica contra fuerza bruta';


--
-- Name: v_firma; Type: VIEW; Schema: alze; Owner: -
--

CREATE VIEW alze.v_firma AS
 SELECT vc.validacion_control_id,
    vc.reporte_id,
    r.unidad_id,
    r.fecha AS fecha_reporte,
    vc.resultado,
    vc.validado_en,
    vc.campos_corregidos,
    vc.observaciones,
    u.usuario AS capturo_usuario,
    u.nombre AS capturo_nombre,
    p.nombre AS firma_persona,
    p.tipo AS firma_tipo,
    COALESCE(p.nombre, u.nombre, vc.validado_por) AS responsable,
    ((vc.persona_id IS NOT NULL) AND (up.persona_id IS DISTINCT FROM vc.persona_id)) AS firma_delegada
   FROM ((((alze.validacion_control vc
     JOIN alze.reporte r ON ((r.reporte_id = vc.reporte_id)))
     LEFT JOIN app.usuario u ON ((u.usuario_id = vc.usuario_id)))
     LEFT JOIN app.usuario up ON ((up.usuario_id = vc.usuario_id)))
     LEFT JOIN app.persona p ON ((p.persona_id = vc.persona_id)));


--
-- Name: VIEW v_firma; Type: COMMENT; Schema: alze; Owner: -
--

COMMENT ON VIEW alze.v_firma IS 'Doble rastro: quien capturo la validacion en el sistema y quien firma como responsable. firma_delegada = TRUE cuando no son la misma persona';


--
-- Name: v_parvada_dia; Type: VIEW; Schema: alze; Owner: -
--

CREATE VIEW alze.v_parvada_dia AS
 SELECT e.fecha,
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
    ((COALESCE(f.bueno_piezas, 0) + COALESCE(f.b1_piezas, 0)) + COALESCE(f.extra_piezas, 0)) AS primera_piezas,
    (((((COALESCE(f.roto1_piezas, 0) + COALESCE(f.roto2_piezas, 0)) + COALESCE(f.manchado_piezas, 0)) + COALESCE(f.fragil1_piezas, 0)) + COALESCE(f.fragil2_piezas, 0)) + COALESCE(f.yema_piezas, 0)) AS segunda_piezas,
    f.piezas_total,
    f.pct_prod_calculado,
    e.estado AS estado_dato,
    rp.estado AS estado_reporte,
    s.pct_postura AS estandar_pct_postura,
        CASE
            WHEN ((s.pct_postura IS NULL) OR (s.pct_postura = (0)::numeric)) THEN NULL::numeric
            ELSE round(((f.pct_prod_calculado / s.pct_postura) * (100)::numeric), 2)
        END AS pct_cumplimiento,
        CASE
            WHEN ((p.raza IS NULL) OR (s.pct_postura IS NULL)) THEN 'sin_referencia'::text
            WHEN (f.pct_prod_calculado >= s.pct_postura) THEN 'verde'::text
            WHEN (f.pct_prod_calculado >= (s.pct_postura - (5)::numeric)) THEN 'amarillo'::text
            ELSE 'rojo'::text
        END AS semaforo
   FROM ((((((alze.fact_existencia e
     JOIN alze.parvada p ON ((p.parvada_id = e.parvada_id)))
     JOIN alze.dim_caseta c ON ((c.caseta_id = p.caseta_id)))
     JOIN alze.dim_raza r ON ((r.raza = p.raza)))
     JOIN alze.reporte rp ON ((rp.reporte_id = e.reporte_id)))
     LEFT JOIN alze.fact_produccion f ON (((f.fecha = e.fecha) AND (f.parvada_id = e.parvada_id) AND f.vigente)))
     LEFT JOIN alze.estandar s ON (((s.raza = p.raza) AND (s.semana = e.edad_semanas))))
  WHERE e.vigente;


--
-- Name: v_parvada_dia_oficial; Type: VIEW; Schema: alze; Owner: -
--

CREATE VIEW alze.v_parvada_dia_oficial AS
 SELECT fecha,
    parvada_id,
    unidad_id,
    caseta_id,
    etiqueta_reporte,
    raza,
    color_huevo,
    edad_semanas,
    edad_dia,
    ex_inicial,
    mortalidad,
    ex_final,
    pct_mortalidad,
    bueno_piezas,
    b1_piezas,
    extra_piezas,
    primera_piezas,
    segunda_piezas,
    piezas_total,
    pct_prod_calculado,
    estado_dato,
    estado_reporte,
    estandar_pct_postura,
    pct_cumplimiento,
    semaforo
   FROM alze.v_parvada_dia
  WHERE ((estado_dato)::text = 'validado'::text);


--
-- Name: v_parvada_vigente; Type: VIEW; Schema: alze; Owner: -
--

CREATE VIEW alze.v_parvada_vigente AS
 SELECT p.parvada_id,
    c.unidad_id,
    c.caseta_id,
    p.etiqueta_reporte,
    p.raza,
    r.color_huevo,
    p.fecha_ingreso,
    COALESCE(p.fecha_salida, '9999-12-31'::date) AS fecha_fin
   FROM ((alze.parvada p
     JOIN alze.dim_caseta c ON ((c.caseta_id = p.caseta_id)))
     JOIN alze.dim_raza r ON ((r.raza = p.raza)));


--
-- Name: v_pendiente_validacion; Type: VIEW; Schema: alze; Owner: -
--

CREATE VIEW alze.v_pendiente_validacion AS
 SELECT r.reporte_id,
    r.unidad_id,
    r.fecha,
    r.estado,
    r.encargado_id,
    r.procesado_en,
    r.enviado_validacion_en,
    count(*) FILTER (WHERE ((v.nivel = 'error'::text) AND (NOT v.resuelta))) AS errores_abiertos,
    count(*) FILTER (WHERE ((v.nivel = 'warn'::text) AND (NOT v.resuelta))) AS avisos_abiertos,
    (CURRENT_DATE - r.fecha) AS dias_sin_validar
   FROM (alze.reporte r
     LEFT JOIN alze.validacion v ON ((v.reporte_id = r.reporte_id)))
  WHERE (r.estado = ANY (ARRAY['transcrito'::text, 'en_validacion'::text, 'devuelto'::text]))
  GROUP BY r.reporte_id, r.unidad_id, r.fecha, r.estado, r.encargado_id, r.procesado_en, r.enviado_validacion_en
  ORDER BY (count(*) FILTER (WHERE ((v.nivel = 'error'::text) AND (NOT v.resuelta)))) DESC, r.fecha;


--
-- Name: VIEW v_pendiente_validacion; Type: COMMENT; Schema: alze; Owner: -
--

COMMENT ON VIEW alze.v_pendiente_validacion IS 'Lo que Control de Produccion tiene en cola. Ordenado por errores abiertos: primero lo que mas riesgo tiene';


--
-- Name: v_universo; Type: VIEW; Schema: alze; Owner: -
--

CREATE VIEW alze.v_universo AS
 SELECT e.fecha,
    to_char((e.fecha)::timestamp with time zone, 'IYYY-"S"IW'::text) AS semana_iso,
    to_char((e.fecha)::timestamp with time zone, 'YYYY-MM'::text) AS mes,
    c.unidad_id,
    un.nombre AS unidad,
    c.caseta_id,
    p.etiqueta_reporte AS parvada,
    p.raza,
    ra.color_huevo,
    e.edad_semanas,
    r.encargado,
    r.reporte_id,
    r.estado AS estado_reporte,
    e.estado AS estado_dato,
    ((e.estado)::text = 'validado'::text) AS firmado,
    e.ex_inicial,
    e.entradas,
    e.mortalidad,
    e.salidas,
    e.ex_final,
    e.pct_mortalidad,
    f.bueno_piezas,
    f.b1_piezas,
    f.extra_piezas,
    f.roto1_piezas,
    f.roto2_piezas,
    f.manchado_piezas,
    f.fragil1_piezas,
    f.fragil2_piezas,
    f.yema_piezas,
    ((COALESCE(f.bueno_piezas, 0) + COALESCE(f.b1_piezas, 0)) + COALESCE(f.extra_piezas, 0)) AS primera_piezas,
    (((((COALESCE(f.roto1_piezas, 0) + COALESCE(f.roto2_piezas, 0)) + COALESCE(f.manchado_piezas, 0)) + COALESCE(f.fragil1_piezas, 0)) + COALESCE(f.fragil2_piezas, 0)) + COALESCE(f.yema_piezas, 0)) AS segunda_piezas,
    f.piezas_total,
    (f.piezas_total - ((((((((COALESCE(f.bueno_piezas, 0) + COALESCE(f.b1_piezas, 0)) + COALESCE(f.extra_piezas, 0)) + COALESCE(f.roto1_piezas, 0)) + COALESCE(f.roto2_piezas, 0)) + COALESCE(f.manchado_piezas, 0)) + COALESCE(f.fragil1_piezas, 0)) + COALESCE(f.fragil2_piezas, 0)) + COALESCE(f.yema_piezas, 0))) AS sin_desglosar_piezas,
    f.pct_prod_calculado,
    s.pct_postura AS estandar_pct_postura,
    al.consumo_kg AS alimento_kg
   FROM ((((((((alze.fact_existencia e
     JOIN alze.parvada p ON ((p.parvada_id = e.parvada_id)))
     JOIN alze.dim_caseta c ON ((c.caseta_id = p.caseta_id)))
     JOIN alze.dim_unidad un ON ((un.unidad_id = c.unidad_id)))
     LEFT JOIN alze.dim_raza ra ON ((ra.raza = p.raza)))
     JOIN alze.reporte r ON ((r.reporte_id = e.reporte_id)))
     LEFT JOIN alze.fact_produccion f ON (((f.fecha = e.fecha) AND (f.parvada_id = e.parvada_id) AND f.vigente)))
     LEFT JOIN alze.estandar s ON (((s.raza = p.raza) AND (s.semana = e.edad_semanas))))
     LEFT JOIN alze.fact_alimento_caseta al ON (((al.fecha = e.fecha) AND (al.caseta_id = c.caseta_id) AND al.vigente)))
  WHERE e.vigente;


--
-- Name: VIEW v_universo; Type: COMMENT; Schema: alze; Owner: -
--

COMMENT ON VIEW alze.v_universo IS 'Un renglon por parvada y dia, con todas las dimensiones y medidas. Es lo que alimenta las tablas dinamicas y lo que se descarga como universo de datos';


--
-- Name: validacion_control_validacion_control_id_seq; Type: SEQUENCE; Schema: alze; Owner: -
--

CREATE SEQUENCE alze.validacion_control_validacion_control_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: validacion_control_validacion_control_id_seq; Type: SEQUENCE OWNED BY; Schema: alze; Owner: -
--

ALTER SEQUENCE alze.validacion_control_validacion_control_id_seq OWNED BY alze.validacion_control.validacion_control_id;


--
-- Name: validacion_validacion_id_seq; Type: SEQUENCE; Schema: alze; Owner: -
--

CREATE SEQUENCE alze.validacion_validacion_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: validacion_validacion_id_seq; Type: SEQUENCE OWNED BY; Schema: alze; Owner: -
--

ALTER SEQUENCE alze.validacion_validacion_id_seq OWNED BY alze.validacion.validacion_id;


--
-- Name: alerta; Type: TABLE; Schema: app; Owner: -
--

CREATE TABLE app.alerta (
    alerta_id text NOT NULL,
    nombre text NOT NULL,
    descripcion text NOT NULL,
    activa boolean DEFAULT false NOT NULL,
    umbral text,
    destino text,
    orden smallint DEFAULT 0 NOT NULL
);


--
-- Name: TABLE alerta; Type: COMMENT; Schema: app; Owner: -
--

COMMENT ON TABLE app.alerta IS 'Que se vigila y con que umbral. Nacen apagadas: encender una alerta es decidir a quien se le va a interrumpir el dia';


--
-- Name: alerta_enviada; Type: TABLE; Schema: app; Owner: -
--

CREATE TABLE app.alerta_enviada (
    envio_id bigint NOT NULL,
    alerta_id text NOT NULL,
    huella text NOT NULL,
    momento timestamp with time zone DEFAULT now() NOT NULL,
    destino text,
    mensaje text NOT NULL,
    simulada boolean DEFAULT false NOT NULL,
    entregada boolean DEFAULT false NOT NULL,
    respuesta text
);


--
-- Name: COLUMN alerta_enviada.huella; Type: COMMENT; Schema: app; Owner: -
--

COMMENT ON COLUMN app.alerta_enviada.huella IS 'Identifica la CONDICION, no el envio: mientras la huella no cambie, no se vuelve a mandar';


--
-- Name: COLUMN alerta_enviada.simulada; Type: COMMENT; Schema: app; Owner: -
--

COMMENT ON COLUMN app.alerta_enviada.simulada IS 'true = se evaluo y se redacto, pero no se mando a nadie. Sirve para probar sin molestar';


--
-- Name: alerta_enviada_envio_id_seq; Type: SEQUENCE; Schema: app; Owner: -
--

CREATE SEQUENCE app.alerta_enviada_envio_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: alerta_enviada_envio_id_seq; Type: SEQUENCE OWNED BY; Schema: app; Owner: -
--

ALTER SEQUENCE app.alerta_enviada_envio_id_seq OWNED BY app.alerta_enviada.envio_id;


--
-- Name: auditoria; Type: TABLE; Schema: app; Owner: -
--

CREATE TABLE app.auditoria (
    auditoria_id bigint NOT NULL,
    momento timestamp with time zone DEFAULT now() NOT NULL,
    usuario_id bigint,
    usuario_txt text,
    accion text NOT NULL,
    entidad text NOT NULL,
    llave text,
    antes jsonb,
    despues jsonb,
    ip text,
    nota text
);


--
-- Name: TABLE auditoria; Type: COMMENT; Schema: app; Owner: -
--

COMMENT ON TABLE app.auditoria IS 'usuario_txt conserva el nombre aunque el usuario se borre: la auditoria no puede perder el actor';


--
-- Name: auditoria_auditoria_id_seq; Type: SEQUENCE; Schema: app; Owner: -
--

CREATE SEQUENCE app.auditoria_auditoria_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: auditoria_auditoria_id_seq; Type: SEQUENCE OWNED BY; Schema: app; Owner: -
--

ALTER SEQUENCE app.auditoria_auditoria_id_seq OWNED BY app.auditoria.auditoria_id;


--
-- Name: bitacora; Type: TABLE; Schema: app; Owner: -
--

CREATE TABLE app.bitacora (
    entrada_id bigint NOT NULL,
    momento timestamp with time zone DEFAULT now() NOT NULL,
    nivel text DEFAULT 'error'::text NOT NULL,
    origen text NOT NULL,
    mensaje text NOT NULL,
    ruta text,
    usuario_txt text,
    ip text,
    detalle text,
    CONSTRAINT bitacora_nivel_check CHECK ((nivel = ANY (ARRAY['info'::text, 'aviso'::text, 'error'::text])))
);


--
-- Name: TABLE bitacora; Type: COMMENT; Schema: app; Owner: -
--

COMMENT ON TABLE app.bitacora IS 'Lo que fallo, visto desde la aplicacion. Existe para no tener que entrar por SSH a leer el journal cuando algo se rompe';


--
-- Name: COLUMN bitacora.detalle; Type: COMMENT; Schema: app; Owner: -
--

COMMENT ON COLUMN app.bitacora.detalle IS 'La traza tecnica. Se guarda recortada: lo que importa es la primera linea y donde reviento';


--
-- Name: bitacora_entrada_id_seq; Type: SEQUENCE; Schema: app; Owner: -
--

CREATE SEQUENCE app.bitacora_entrada_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: bitacora_entrada_id_seq; Type: SEQUENCE OWNED BY; Schema: app; Owner: -
--

ALTER SEQUENCE app.bitacora_entrada_id_seq OWNED BY app.bitacora.entrada_id;


--
-- Name: configuracion; Type: TABLE; Schema: app; Owner: -
--

CREATE TABLE app.configuracion (
    clave text NOT NULL,
    grupo text NOT NULL,
    etiqueta text NOT NULL,
    descripcion text,
    valor text,
    valor_default text,
    tipo text NOT NULL,
    opciones text,
    nivel_edicion text DEFAULT 'operador'::text NOT NULL,
    requerido boolean DEFAULT false NOT NULL,
    orden smallint DEFAULT 0 NOT NULL,
    actualizado_en timestamp with time zone,
    actualizado_por bigint,
    CONSTRAINT configuracion_nivel_edicion_check CHECK ((nivel_edicion = ANY (ARRAY['root'::text, 'operador'::text]))),
    CONSTRAINT configuracion_tipo_check CHECK ((tipo = ANY (ARRAY['texto'::text, 'entero'::text, 'decimal'::text, 'booleano'::text, 'hora'::text, 'json'::text, 'secreto'::text, 'opcion'::text])))
);


--
-- Name: COLUMN configuracion.tipo; Type: COMMENT; Schema: app; Owner: -
--

COMMENT ON COLUMN app.configuracion.tipo IS 'secreto = se muestra enmascarado en la interfaz y no se registra su valor en auditoria';


--
-- Name: importacion; Type: TABLE; Schema: app; Owner: -
--

CREATE TABLE app.importacion (
    importacion_id bigint NOT NULL,
    tabla text NOT NULL,
    archivo text NOT NULL,
    filas_leidas integer DEFAULT 0 NOT NULL,
    filas_insertadas integer DEFAULT 0 NOT NULL,
    filas_actualizadas integer DEFAULT 0 NOT NULL,
    filas_rechazadas integer DEFAULT 0 NOT NULL,
    detalle_rechazos jsonb,
    modo text NOT NULL,
    usuario_id bigint,
    momento timestamp with time zone DEFAULT now() NOT NULL,
    datos jsonb,
    CONSTRAINT importacion_modo_check CHECK ((modo = ANY (ARRAY['simulacion'::text, 'aplicar'::text])))
);


--
-- Name: COLUMN importacion.modo; Type: COMMENT; Schema: app; Owner: -
--

COMMENT ON COLUMN app.importacion.modo IS 'simulacion = se valida y se reporta sin escribir. Toda importacion debe poder probarse antes de aplicarse';


--
-- Name: COLUMN importacion.datos; Type: COMMENT; Schema: app; Owner: -
--

COMMENT ON COLUMN app.importacion.datos IS 'Renglones de la simulacion, para poder aplicarlos sin volver a subir el archivo';


--
-- Name: importacion_importacion_id_seq; Type: SEQUENCE; Schema: app; Owner: -
--

CREATE SEQUENCE app.importacion_importacion_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: importacion_importacion_id_seq; Type: SEQUENCE OWNED BY; Schema: app; Owner: -
--

ALTER SEQUENCE app.importacion_importacion_id_seq OWNED BY app.importacion.importacion_id;


--
-- Name: laboratorio; Type: TABLE; Schema: app; Owner: -
--

CREATE TABLE app.laboratorio (
    ensayo_id bigint NOT NULL,
    imagen_id bigint,
    paso text NOT NULL,
    corrida_en timestamp with time zone DEFAULT now() NOT NULL,
    usuario_txt text NOT NULL,
    en_seco boolean DEFAULT true NOT NULL,
    simulado boolean DEFAULT false NOT NULL,
    segundos numeric(8,2),
    costo_usd numeric(10,4),
    resumen text,
    salida jsonb
);


--
-- Name: TABLE laboratorio; Type: COMMENT; Schema: app; Owner: -
--

COMMENT ON TABLE app.laboratorio IS 'Bitacora de los ensayos del laboratorio. "en_seco" quiere decir que el paso NO escribio en la base; "simulado" que la lectura vino de un cliente de demostracion y por tanto no se puede guardar';


--
-- Name: COLUMN laboratorio.simulado; Type: COMMENT; Schema: app; Owner: -
--

COMMENT ON COLUMN app.laboratorio.simulado IS 'Una lectura simulada sirve para recorrer el flujo sin gastar, pero NUNCA se puede guardar: seria meter datos inventados en la base';


--
-- Name: laboratorio_ensayo_id_seq; Type: SEQUENCE; Schema: app; Owner: -
--

CREATE SEQUENCE app.laboratorio_ensayo_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: laboratorio_ensayo_id_seq; Type: SEQUENCE OWNED BY; Schema: app; Owner: -
--

ALTER SEQUENCE app.laboratorio_ensayo_id_seq OWNED BY app.laboratorio.ensayo_id;


--
-- Name: permiso; Type: TABLE; Schema: app; Owner: -
--

CREATE TABLE app.permiso (
    permiso text NOT NULL,
    modulo text NOT NULL,
    accion text NOT NULL,
    descripcion text NOT NULL,
    sensible boolean DEFAULT false NOT NULL,
    orden smallint DEFAULT 0 NOT NULL
);


--
-- Name: TABLE permiso; Type: COMMENT; Schema: app; Owner: -
--

COMMENT ON TABLE app.permiso IS 'Catalogo cerrado. Se agrega con migracion, nunca desde la interfaz: un permiso sin codigo que lo verifique es una mentira';


--
-- Name: persona_persona_id_seq; Type: SEQUENCE; Schema: app; Owner: -
--

CREATE SEQUENCE app.persona_persona_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: persona_persona_id_seq; Type: SEQUENCE OWNED BY; Schema: app; Owner: -
--

ALTER SEQUENCE app.persona_persona_id_seq OWNED BY app.persona.persona_id;


--
-- Name: regla_validacion; Type: TABLE; Schema: app; Owner: -
--

CREATE TABLE app.regla_validacion (
    codigo text NOT NULL,
    nombre text NOT NULL,
    descripcion text NOT NULL,
    formula text,
    bloque text NOT NULL,
    nivel text NOT NULL,
    activa boolean DEFAULT true NOT NULL,
    parametros jsonb DEFAULT '{}'::jsonb NOT NULL,
    es_sistema boolean DEFAULT true NOT NULL,
    orden smallint DEFAULT 0 NOT NULL,
    CONSTRAINT regla_validacion_bloque_check CHECK ((bloque = ANY (ARRAY['produccion'::text, 'existencia'::text, 'alimento'::text, 'envases'::text, 'general'::text]))),
    CONSTRAINT regla_validacion_nivel_check CHECK ((nivel = ANY (ARRAY['ok'::text, 'warn'::text, 'error'::text, 'no_verificable'::text])))
);


--
-- Name: TABLE regla_validacion; Type: COMMENT; Schema: app; Owner: -
--

COMMENT ON TABLE app.regla_validacion IS 'El catalogo de validaciones deja de vivir en un skill y pasa a ser configuracion. Se pueden desactivar y ajustar sin tocar codigo';


--
-- Name: rol; Type: TABLE; Schema: app; Owner: -
--

CREATE TABLE app.rol (
    rol_id text NOT NULL,
    nombre text NOT NULL,
    descripcion text NOT NULL,
    es_sistema boolean DEFAULT false NOT NULL,
    orden smallint DEFAULT 0 NOT NULL,
    creado_en timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: rol_permiso; Type: TABLE; Schema: app; Owner: -
--

CREATE TABLE app.rol_permiso (
    rol_id text NOT NULL,
    permiso text NOT NULL
);


--
-- Name: sesion; Type: TABLE; Schema: app; Owner: -
--

CREATE TABLE app.sesion (
    token_hash text NOT NULL,
    usuario_id bigint NOT NULL,
    creada_en timestamp with time zone DEFAULT now() NOT NULL,
    expira_en timestamp with time zone NOT NULL,
    ip text,
    agente text,
    revocada_en timestamp with time zone
);


--
-- Name: TABLE sesion; Type: COMMENT; Schema: app; Owner: -
--

COMMENT ON TABLE app.sesion IS 'Se guarda el HASH del token, nunca el token. Un volcado de la base no permite suplantar a nadie';


--
-- Name: tarea; Type: TABLE; Schema: app; Owner: -
--

CREATE TABLE app.tarea (
    tarea_id text NOT NULL,
    nombre text NOT NULL,
    descripcion text NOT NULL,
    activa boolean DEFAULT true NOT NULL,
    modo text DEFAULT 'horas'::text NOT NULL,
    horas text,
    intervalo_min integer,
    ultima_corrida timestamp with time zone,
    ultimo_estado text,
    proxima_corrida timestamp with time zone,
    es_sistema boolean DEFAULT true NOT NULL,
    actualizado_por text,
    actualizado_en timestamp with time zone,
    orden smallint DEFAULT 0 NOT NULL,
    CONSTRAINT tarea_horario_coherente CHECK ((((modo = 'horas'::text) AND (horas IS NOT NULL) AND (horas <> ''::text)) OR ((modo = 'intervalo'::text) AND (intervalo_min IS NOT NULL)))),
    CONSTRAINT tarea_intervalo_min_check CHECK (((intervalo_min IS NULL) OR ((intervalo_min >= 1) AND (intervalo_min <= 1440)))),
    CONSTRAINT tarea_modo_check CHECK ((modo = ANY (ARRAY['horas'::text, 'intervalo'::text])))
);


--
-- Name: TABLE tarea; Type: COMMENT; Schema: app; Owner: -
--

COMMENT ON TABLE app.tarea IS 'El horario se configura desde la aplicacion, no en el sistema operativo: quien decide la hora es Control de Produccion, no quien tiene acceso root';


--
-- Name: COLUMN tarea.horas; Type: COMMENT; Schema: app; Owner: -
--

COMMENT ON COLUMN app.tarea.horas IS 'Lista de horas locales separadas por coma, por ejemplo 06:30,12:00,18:00. La zona horaria es la configurada en sistema.zona_horaria';


--
-- Name: COLUMN tarea.proxima_corrida; Type: COMMENT; Schema: app; Owner: -
--

COMMENT ON COLUMN app.tarea.proxima_corrida IS 'Se recalcula sola cada vez que corre o que cambia el horario. Es informativa: la verdad la decide el planificador al despertar';


--
-- Name: tarea_corrida; Type: TABLE; Schema: app; Owner: -
--

CREATE TABLE app.tarea_corrida (
    corrida_id bigint NOT NULL,
    tarea_id text NOT NULL,
    inicio timestamp with time zone DEFAULT now() NOT NULL,
    fin timestamp with time zone,
    segundos numeric(9,2),
    estado text DEFAULT 'corriendo'::text NOT NULL,
    disparada_por text DEFAULT 'horario'::text NOT NULL,
    procesadas integer DEFAULT 0 NOT NULL,
    fallidas integer DEFAULT 0 NOT NULL,
    costo_usd numeric(10,4),
    mensaje text,
    detalle jsonb,
    CONSTRAINT tarea_corrida_estado_check CHECK ((estado = ANY (ARRAY['corriendo'::text, 'ok'::text, 'error'::text, 'omitida'::text])))
);


--
-- Name: TABLE tarea_corrida; Type: COMMENT; Schema: app; Owner: -
--

COMMENT ON TABLE app.tarea_corrida IS 'Bitacora de cada corrida. Una corrida omitida tambien se registra: saber que NO corrio es tan importante como saber que corrio';


--
-- Name: tarea_corrida_corrida_id_seq; Type: SEQUENCE; Schema: app; Owner: -
--

CREATE SEQUENCE app.tarea_corrida_corrida_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: tarea_corrida_corrida_id_seq; Type: SEQUENCE OWNED BY; Schema: app; Owner: -
--

ALTER SEQUENCE app.tarea_corrida_corrida_id_seq OWNED BY app.tarea_corrida.corrida_id;


--
-- Name: usuario_usuario_id_seq; Type: SEQUENCE; Schema: app; Owner: -
--

CREATE SEQUENCE app.usuario_usuario_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: usuario_usuario_id_seq; Type: SEQUENCE OWNED BY; Schema: app; Owner: -
--

ALTER SEQUENCE app.usuario_usuario_id_seq OWNED BY app.usuario.usuario_id;


--
-- Name: v_matriz_permisos; Type: VIEW; Schema: app; Owner: -
--

CREATE VIEW app.v_matriz_permisos AS
 SELECT p.modulo,
    p.accion,
    p.permiso,
    p.descripcion,
    bool_or((rp.rol_id = 'root'::text)) AS root,
    bool_or((rp.rol_id = 'operador'::text)) AS operador,
    bool_or((rp.rol_id = 'consulta'::text)) AS consulta
   FROM (app.permiso p
     LEFT JOIN app.rol_permiso rp ON ((rp.permiso = p.permiso)))
  GROUP BY p.modulo, p.accion, p.permiso, p.descripcion, p.orden
  ORDER BY p.orden, p.modulo, p.accion;


--
-- Name: v_usuario_permiso; Type: VIEW; Schema: app; Owner: -
--

CREATE VIEW app.v_usuario_permiso AS
 SELECT u.usuario_id,
    u.usuario,
    u.nombre,
    u.activo,
    u.unidad_id,
    r.rol_id,
    r.nombre AS rol,
    rp.permiso
   FROM ((app.usuario u
     JOIN app.rol r ON ((r.rol_id = u.rol_id)))
     LEFT JOIN app.rol_permiso rp ON ((rp.rol_id = r.rol_id)));


--
-- Name: correccion correccion_id; Type: DEFAULT; Schema: alze; Owner: -
--

ALTER TABLE ONLY alze.correccion ALTER COLUMN correccion_id SET DEFAULT nextval('alze.correccion_correccion_id_seq'::regclass);


--
-- Name: imagen imagen_id; Type: DEFAULT; Schema: alze; Owner: -
--

ALTER TABLE ONLY alze.imagen ALTER COLUMN imagen_id SET DEFAULT nextval('alze.imagen_imagen_id_seq'::regclass);


--
-- Name: incidencia incidencia_id; Type: DEFAULT; Schema: alze; Owner: -
--

ALTER TABLE ONLY alze.incidencia ALTER COLUMN incidencia_id SET DEFAULT nextval('alze.incidencia_incidencia_id_seq'::regclass);


--
-- Name: interpretacion interpretacion_id; Type: DEFAULT; Schema: alze; Owner: -
--

ALTER TABLE ONLY alze.interpretacion ALTER COLUMN interpretacion_id SET DEFAULT nextval('alze.interpretacion_interpretacion_id_seq'::regclass);


--
-- Name: recepcion_bodega recepcion_id; Type: DEFAULT; Schema: alze; Owner: -
--

ALTER TABLE ONLY alze.recepcion_bodega ALTER COLUMN recepcion_id SET DEFAULT nextval('alze.recepcion_bodega_recepcion_id_seq'::regclass);


--
-- Name: validacion validacion_id; Type: DEFAULT; Schema: alze; Owner: -
--

ALTER TABLE ONLY alze.validacion ALTER COLUMN validacion_id SET DEFAULT nextval('alze.validacion_validacion_id_seq'::regclass);


--
-- Name: validacion_control validacion_control_id; Type: DEFAULT; Schema: alze; Owner: -
--

ALTER TABLE ONLY alze.validacion_control ALTER COLUMN validacion_control_id SET DEFAULT nextval('alze.validacion_control_validacion_control_id_seq'::regclass);


--
-- Name: alerta_enviada envio_id; Type: DEFAULT; Schema: app; Owner: -
--

ALTER TABLE ONLY app.alerta_enviada ALTER COLUMN envio_id SET DEFAULT nextval('app.alerta_enviada_envio_id_seq'::regclass);


--
-- Name: auditoria auditoria_id; Type: DEFAULT; Schema: app; Owner: -
--

ALTER TABLE ONLY app.auditoria ALTER COLUMN auditoria_id SET DEFAULT nextval('app.auditoria_auditoria_id_seq'::regclass);


--
-- Name: bitacora entrada_id; Type: DEFAULT; Schema: app; Owner: -
--

ALTER TABLE ONLY app.bitacora ALTER COLUMN entrada_id SET DEFAULT nextval('app.bitacora_entrada_id_seq'::regclass);


--
-- Name: importacion importacion_id; Type: DEFAULT; Schema: app; Owner: -
--

ALTER TABLE ONLY app.importacion ALTER COLUMN importacion_id SET DEFAULT nextval('app.importacion_importacion_id_seq'::regclass);


--
-- Name: laboratorio ensayo_id; Type: DEFAULT; Schema: app; Owner: -
--

ALTER TABLE ONLY app.laboratorio ALTER COLUMN ensayo_id SET DEFAULT nextval('app.laboratorio_ensayo_id_seq'::regclass);


--
-- Name: persona persona_id; Type: DEFAULT; Schema: app; Owner: -
--

ALTER TABLE ONLY app.persona ALTER COLUMN persona_id SET DEFAULT nextval('app.persona_persona_id_seq'::regclass);


--
-- Name: tarea_corrida corrida_id; Type: DEFAULT; Schema: app; Owner: -
--

ALTER TABLE ONLY app.tarea_corrida ALTER COLUMN corrida_id SET DEFAULT nextval('app.tarea_corrida_corrida_id_seq'::regclass);


--
-- Name: usuario usuario_id; Type: DEFAULT; Schema: app; Owner: -
--

ALTER TABLE ONLY app.usuario ALTER COLUMN usuario_id SET DEFAULT nextval('app.usuario_usuario_id_seq'::regclass);


--
-- Name: caseta_silo caseta_silo_pkey; Type: CONSTRAINT; Schema: alze; Owner: -
--

ALTER TABLE ONLY alze.caseta_silo
    ADD CONSTRAINT caseta_silo_pkey PRIMARY KEY (caseta_id, vigente_desde);


--
-- Name: cierre_dia cierre_dia_pkey; Type: CONSTRAINT; Schema: alze; Owner: -
--

ALTER TABLE ONLY alze.cierre_dia
    ADD CONSTRAINT cierre_dia_pkey PRIMARY KEY (fecha);


--
-- Name: clasificacion_peso clasificacion_peso_pkey; Type: CONSTRAINT; Schema: alze; Owner: -
--

ALTER TABLE ONLY alze.clasificacion_peso
    ADD CONSTRAINT clasificacion_peso_pkey PRIMARY KEY (recepcion_id, calidad, escalon_peso);


--
-- Name: correccion correccion_pkey; Type: CONSTRAINT; Schema: alze; Owner: -
--

ALTER TABLE ONLY alze.correccion
    ADD CONSTRAINT correccion_pkey PRIMARY KEY (correccion_id);


--
-- Name: dim_caseta dim_caseta_pkey; Type: CONSTRAINT; Schema: alze; Owner: -
--

ALTER TABLE ONLY alze.dim_caseta
    ADD CONSTRAINT dim_caseta_pkey PRIMARY KEY (caseta_id);


--
-- Name: dim_caseta dim_caseta_unidad_id_caseta_key; Type: CONSTRAINT; Schema: alze; Owner: -
--

ALTER TABLE ONLY alze.dim_caseta
    ADD CONSTRAINT dim_caseta_unidad_id_caseta_key UNIQUE (unidad_id, caseta);


--
-- Name: dim_encargado dim_encargado_pkey; Type: CONSTRAINT; Schema: alze; Owner: -
--

ALTER TABLE ONLY alze.dim_encargado
    ADD CONSTRAINT dim_encargado_pkey PRIMARY KEY (encargado_id);


--
-- Name: dim_envase dim_envase_pkey; Type: CONSTRAINT; Schema: alze; Owner: -
--

ALTER TABLE ONLY alze.dim_envase
    ADD CONSTRAINT dim_envase_pkey PRIMARY KEY (tipo_envase);


--
-- Name: dim_raza dim_raza_pkey; Type: CONSTRAINT; Schema: alze; Owner: -
--

ALTER TABLE ONLY alze.dim_raza
    ADD CONSTRAINT dim_raza_pkey PRIMARY KEY (raza);


--
-- Name: dim_silo dim_silo_pkey; Type: CONSTRAINT; Schema: alze; Owner: -
--

ALTER TABLE ONLY alze.dim_silo
    ADD CONSTRAINT dim_silo_pkey PRIMARY KEY (silo_id);


--
-- Name: dim_silo dim_silo_unidad_id_numero_key; Type: CONSTRAINT; Schema: alze; Owner: -
--

ALTER TABLE ONLY alze.dim_silo
    ADD CONSTRAINT dim_silo_unidad_id_numero_key UNIQUE (unidad_id, numero);


--
-- Name: dim_tipo_alimento dim_tipo_alimento_pkey; Type: CONSTRAINT; Schema: alze; Owner: -
--

ALTER TABLE ONLY alze.dim_tipo_alimento
    ADD CONSTRAINT dim_tipo_alimento_pkey PRIMARY KEY (tipo_alimento);


--
-- Name: dim_unidad dim_unidad_pkey; Type: CONSTRAINT; Schema: alze; Owner: -
--

ALTER TABLE ONLY alze.dim_unidad
    ADD CONSTRAINT dim_unidad_pkey PRIMARY KEY (unidad_id);


--
-- Name: estandar estandar_pkey; Type: CONSTRAINT; Schema: alze; Owner: -
--

ALTER TABLE ONLY alze.estandar
    ADD CONSTRAINT estandar_pkey PRIMARY KEY (raza, semana);


--
-- Name: fact_alimento_caseta fact_alimento_caseta_pkey; Type: CONSTRAINT; Schema: alze; Owner: -
--

ALTER TABLE ONLY alze.fact_alimento_caseta
    ADD CONSTRAINT fact_alimento_caseta_pkey PRIMARY KEY (fecha, caseta_id, version);


--
-- Name: fact_alimento_silo fact_alimento_silo_pkey; Type: CONSTRAINT; Schema: alze; Owner: -
--

ALTER TABLE ONLY alze.fact_alimento_silo
    ADD CONSTRAINT fact_alimento_silo_pkey PRIMARY KEY (fecha, silo_id, version);


--
-- Name: fact_envases fact_envases_pkey; Type: CONSTRAINT; Schema: alze; Owner: -
--

ALTER TABLE ONLY alze.fact_envases
    ADD CONSTRAINT fact_envases_pkey PRIMARY KEY (fecha, unidad_id, tipo_envase, version);


--
-- Name: fact_existencia fact_existencia_pkey; Type: CONSTRAINT; Schema: alze; Owner: -
--

ALTER TABLE ONLY alze.fact_existencia
    ADD CONSTRAINT fact_existencia_pkey PRIMARY KEY (fecha, parvada_id, version);


--
-- Name: fact_produccion fact_produccion_pkey; Type: CONSTRAINT; Schema: alze; Owner: -
--

ALTER TABLE ONLY alze.fact_produccion
    ADD CONSTRAINT fact_produccion_pkey PRIMARY KEY (fecha, parvada_id, version);


--
-- Name: imagen imagen_huella_key; Type: CONSTRAINT; Schema: alze; Owner: -
--

ALTER TABLE ONLY alze.imagen
    ADD CONSTRAINT imagen_huella_key UNIQUE (huella);


--
-- Name: imagen imagen_pkey; Type: CONSTRAINT; Schema: alze; Owner: -
--

ALTER TABLE ONLY alze.imagen
    ADD CONSTRAINT imagen_pkey PRIMARY KEY (imagen_id);


--
-- Name: incidencia incidencia_pkey; Type: CONSTRAINT; Schema: alze; Owner: -
--

ALTER TABLE ONLY alze.incidencia
    ADD CONSTRAINT incidencia_pkey PRIMARY KEY (incidencia_id);


--
-- Name: interpretacion interpretacion_pkey; Type: CONSTRAINT; Schema: alze; Owner: -
--

ALTER TABLE ONLY alze.interpretacion
    ADD CONSTRAINT interpretacion_pkey PRIMARY KEY (interpretacion_id);


--
-- Name: parvada parvada_pkey; Type: CONSTRAINT; Schema: alze; Owner: -
--

ALTER TABLE ONLY alze.parvada
    ADD CONSTRAINT parvada_pkey PRIMARY KEY (parvada_id);


--
-- Name: raw_alimento raw_alimento_pkey; Type: CONSTRAINT; Schema: alze; Owner: -
--

ALTER TABLE ONLY alze.raw_alimento
    ADD CONSTRAINT raw_alimento_pkey PRIMARY KEY (reporte_id, fila);


--
-- Name: raw_envases raw_envases_pkey; Type: CONSTRAINT; Schema: alze; Owner: -
--

ALTER TABLE ONLY alze.raw_envases
    ADD CONSTRAINT raw_envases_pkey PRIMARY KEY (reporte_id, fila);


--
-- Name: raw_existencia raw_existencia_pkey; Type: CONSTRAINT; Schema: alze; Owner: -
--

ALTER TABLE ONLY alze.raw_existencia
    ADD CONSTRAINT raw_existencia_pkey PRIMARY KEY (reporte_id, fila);


--
-- Name: raw_produccion raw_produccion_pkey; Type: CONSTRAINT; Schema: alze; Owner: -
--

ALTER TABLE ONLY alze.raw_produccion
    ADD CONSTRAINT raw_produccion_pkey PRIMARY KEY (reporte_id, fila);


--
-- Name: recepcion_bodega recepcion_bodega_pkey; Type: CONSTRAINT; Schema: alze; Owner: -
--

ALTER TABLE ONLY alze.recepcion_bodega
    ADD CONSTRAINT recepcion_bodega_pkey PRIMARY KEY (recepcion_id);


--
-- Name: reporte reporte_pkey; Type: CONSTRAINT; Schema: alze; Owner: -
--

ALTER TABLE ONLY alze.reporte
    ADD CONSTRAINT reporte_pkey PRIMARY KEY (reporte_id);


--
-- Name: reporte reporte_unidad_id_fecha_version_key; Type: CONSTRAINT; Schema: alze; Owner: -
--

ALTER TABLE ONLY alze.reporte
    ADD CONSTRAINT reporte_unidad_id_fecha_version_key UNIQUE (unidad_id, fecha, version);


--
-- Name: validacion_control validacion_control_pkey; Type: CONSTRAINT; Schema: alze; Owner: -
--

ALTER TABLE ONLY alze.validacion_control
    ADD CONSTRAINT validacion_control_pkey PRIMARY KEY (validacion_control_id);


--
-- Name: validacion validacion_pkey; Type: CONSTRAINT; Schema: alze; Owner: -
--

ALTER TABLE ONLY alze.validacion
    ADD CONSTRAINT validacion_pkey PRIMARY KEY (validacion_id);


--
-- Name: alerta_enviada alerta_enviada_pkey; Type: CONSTRAINT; Schema: app; Owner: -
--

ALTER TABLE ONLY app.alerta_enviada
    ADD CONSTRAINT alerta_enviada_pkey PRIMARY KEY (envio_id);


--
-- Name: alerta alerta_pkey; Type: CONSTRAINT; Schema: app; Owner: -
--

ALTER TABLE ONLY app.alerta
    ADD CONSTRAINT alerta_pkey PRIMARY KEY (alerta_id);


--
-- Name: auditoria auditoria_pkey; Type: CONSTRAINT; Schema: app; Owner: -
--

ALTER TABLE ONLY app.auditoria
    ADD CONSTRAINT auditoria_pkey PRIMARY KEY (auditoria_id);


--
-- Name: bitacora bitacora_pkey; Type: CONSTRAINT; Schema: app; Owner: -
--

ALTER TABLE ONLY app.bitacora
    ADD CONSTRAINT bitacora_pkey PRIMARY KEY (entrada_id);


--
-- Name: configuracion configuracion_pkey; Type: CONSTRAINT; Schema: app; Owner: -
--

ALTER TABLE ONLY app.configuracion
    ADD CONSTRAINT configuracion_pkey PRIMARY KEY (clave);


--
-- Name: importacion importacion_pkey; Type: CONSTRAINT; Schema: app; Owner: -
--

ALTER TABLE ONLY app.importacion
    ADD CONSTRAINT importacion_pkey PRIMARY KEY (importacion_id);


--
-- Name: laboratorio laboratorio_pkey; Type: CONSTRAINT; Schema: app; Owner: -
--

ALTER TABLE ONLY app.laboratorio
    ADD CONSTRAINT laboratorio_pkey PRIMARY KEY (ensayo_id);


--
-- Name: permiso permiso_pkey; Type: CONSTRAINT; Schema: app; Owner: -
--

ALTER TABLE ONLY app.permiso
    ADD CONSTRAINT permiso_pkey PRIMARY KEY (permiso);


--
-- Name: persona persona_pkey; Type: CONSTRAINT; Schema: app; Owner: -
--

ALTER TABLE ONLY app.persona
    ADD CONSTRAINT persona_pkey PRIMARY KEY (persona_id);


--
-- Name: regla_validacion regla_validacion_pkey; Type: CONSTRAINT; Schema: app; Owner: -
--

ALTER TABLE ONLY app.regla_validacion
    ADD CONSTRAINT regla_validacion_pkey PRIMARY KEY (codigo);


--
-- Name: rol rol_nombre_key; Type: CONSTRAINT; Schema: app; Owner: -
--

ALTER TABLE ONLY app.rol
    ADD CONSTRAINT rol_nombre_key UNIQUE (nombre);


--
-- Name: rol_permiso rol_permiso_pkey; Type: CONSTRAINT; Schema: app; Owner: -
--

ALTER TABLE ONLY app.rol_permiso
    ADD CONSTRAINT rol_permiso_pkey PRIMARY KEY (rol_id, permiso);


--
-- Name: rol rol_pkey; Type: CONSTRAINT; Schema: app; Owner: -
--

ALTER TABLE ONLY app.rol
    ADD CONSTRAINT rol_pkey PRIMARY KEY (rol_id);


--
-- Name: sesion sesion_pkey; Type: CONSTRAINT; Schema: app; Owner: -
--

ALTER TABLE ONLY app.sesion
    ADD CONSTRAINT sesion_pkey PRIMARY KEY (token_hash);


--
-- Name: tarea_corrida tarea_corrida_pkey; Type: CONSTRAINT; Schema: app; Owner: -
--

ALTER TABLE ONLY app.tarea_corrida
    ADD CONSTRAINT tarea_corrida_pkey PRIMARY KEY (corrida_id);


--
-- Name: tarea tarea_pkey; Type: CONSTRAINT; Schema: app; Owner: -
--

ALTER TABLE ONLY app.tarea
    ADD CONSTRAINT tarea_pkey PRIMARY KEY (tarea_id);


--
-- Name: usuario usuario_correo_key; Type: CONSTRAINT; Schema: app; Owner: -
--

ALTER TABLE ONLY app.usuario
    ADD CONSTRAINT usuario_correo_key UNIQUE (correo);


--
-- Name: usuario usuario_pkey; Type: CONSTRAINT; Schema: app; Owner: -
--

ALTER TABLE ONLY app.usuario
    ADD CONSTRAINT usuario_pkey PRIMARY KEY (usuario_id);


--
-- Name: usuario usuario_usuario_key; Type: CONSTRAINT; Schema: app; Owner: -
--

ALTER TABLE ONLY app.usuario
    ADD CONSTRAINT usuario_usuario_key UNIQUE (usuario);


--
-- Name: ix_fact_exist_estado; Type: INDEX; Schema: alze; Owner: -
--

CREATE INDEX ix_fact_exist_estado ON alze.fact_existencia USING btree (estado) WHERE vigente;


--
-- Name: ix_fact_exist_fecha; Type: INDEX; Schema: alze; Owner: -
--

CREATE INDEX ix_fact_exist_fecha ON alze.fact_existencia USING btree (fecha) WHERE vigente;


--
-- Name: ix_fact_exist_parvada; Type: INDEX; Schema: alze; Owner: -
--

CREATE INDEX ix_fact_exist_parvada ON alze.fact_existencia USING btree (parvada_id, fecha) WHERE vigente;


--
-- Name: ix_fact_prod_estado; Type: INDEX; Schema: alze; Owner: -
--

CREATE INDEX ix_fact_prod_estado ON alze.fact_produccion USING btree (estado) WHERE vigente;


--
-- Name: ix_fact_prod_fecha; Type: INDEX; Schema: alze; Owner: -
--

CREATE INDEX ix_fact_prod_fecha ON alze.fact_produccion USING btree (fecha) WHERE vigente;


--
-- Name: ix_imagen_estado; Type: INDEX; Schema: alze; Owner: -
--

CREATE INDEX ix_imagen_estado ON alze.imagen USING btree (estado, recibida_en DESC);


--
-- Name: ix_imagen_reporte; Type: INDEX; Schema: alze; Owner: -
--

CREATE INDEX ix_imagen_reporte ON alze.imagen USING btree (reporte_id);


--
-- Name: ix_incidencia_fecha; Type: INDEX; Schema: alze; Owner: -
--

CREATE INDEX ix_incidencia_fecha ON alze.incidencia USING btree (fecha_inicio);


--
-- Name: ix_incidencia_unidad; Type: INDEX; Schema: alze; Owner: -
--

CREATE INDEX ix_incidencia_unidad ON alze.incidencia USING btree (unidad_id, fecha_inicio);


--
-- Name: ix_interpretacion_fecha; Type: INDEX; Schema: alze; Owner: -
--

CREATE INDEX ix_interpretacion_fecha ON alze.interpretacion USING btree (corrida_en DESC);


--
-- Name: ix_interpretacion_imagen; Type: INDEX; Schema: alze; Owner: -
--

CREATE INDEX ix_interpretacion_imagen ON alze.interpretacion USING btree (imagen_id);


--
-- Name: ix_parvada_resolucion; Type: INDEX; Schema: alze; Owner: -
--

CREATE INDEX ix_parvada_resolucion ON alze.parvada USING btree (caseta_id, etiqueta_reporte, fecha_ingreso, fecha_salida);


--
-- Name: ix_reporte_pendiente; Type: INDEX; Schema: alze; Owner: -
--

CREATE INDEX ix_reporte_pendiente ON alze.reporte USING btree (fecha) WHERE (estado = ANY (ARRAY['transcrito'::text, 'en_validacion'::text, 'devuelto'::text]));


--
-- Name: ix_val_control_persona; Type: INDEX; Schema: alze; Owner: -
--

CREATE INDEX ix_val_control_persona ON alze.validacion_control USING btree (persona_id);


--
-- Name: ix_val_control_rep; Type: INDEX; Schema: alze; Owner: -
--

CREATE INDEX ix_val_control_rep ON alze.validacion_control USING btree (reporte_id);


--
-- Name: ix_validacion_abierta; Type: INDEX; Schema: alze; Owner: -
--

CREATE INDEX ix_validacion_abierta ON alze.validacion USING btree (reporte_id) WHERE (NOT resuelta);


--
-- Name: ux_fact_alim_caseta_vigente; Type: INDEX; Schema: alze; Owner: -
--

CREATE UNIQUE INDEX ux_fact_alim_caseta_vigente ON alze.fact_alimento_caseta USING btree (fecha, caseta_id) WHERE vigente;


--
-- Name: ux_fact_alim_silo_vigente; Type: INDEX; Schema: alze; Owner: -
--

CREATE UNIQUE INDEX ux_fact_alim_silo_vigente ON alze.fact_alimento_silo USING btree (fecha, silo_id) WHERE vigente;


--
-- Name: ux_fact_envases_vigente; Type: INDEX; Schema: alze; Owner: -
--

CREATE UNIQUE INDEX ux_fact_envases_vigente ON alze.fact_envases USING btree (fecha, unidad_id, tipo_envase) WHERE vigente;


--
-- Name: ux_fact_exist_vigente; Type: INDEX; Schema: alze; Owner: -
--

CREATE UNIQUE INDEX ux_fact_exist_vigente ON alze.fact_existencia USING btree (fecha, parvada_id) WHERE vigente;


--
-- Name: ux_fact_prod_vigente; Type: INDEX; Schema: alze; Owner: -
--

CREATE UNIQUE INDEX ux_fact_prod_vigente ON alze.fact_produccion USING btree (fecha, parvada_id) WHERE vigente;


--
-- Name: ix_alerta_enviada; Type: INDEX; Schema: app; Owner: -
--

CREATE INDEX ix_alerta_enviada ON app.alerta_enviada USING btree (alerta_id, momento DESC);


--
-- Name: ix_alerta_huella; Type: INDEX; Schema: app; Owner: -
--

CREATE INDEX ix_alerta_huella ON app.alerta_enviada USING btree (huella, momento DESC);


--
-- Name: ix_auditoria_entidad; Type: INDEX; Schema: app; Owner: -
--

CREATE INDEX ix_auditoria_entidad ON app.auditoria USING btree (entidad, llave);


--
-- Name: ix_auditoria_momento; Type: INDEX; Schema: app; Owner: -
--

CREATE INDEX ix_auditoria_momento ON app.auditoria USING btree (momento DESC);


--
-- Name: ix_bitacora_momento; Type: INDEX; Schema: app; Owner: -
--

CREATE INDEX ix_bitacora_momento ON app.bitacora USING btree (momento DESC);


--
-- Name: ix_bitacora_nivel; Type: INDEX; Schema: app; Owner: -
--

CREATE INDEX ix_bitacora_nivel ON app.bitacora USING btree (nivel, momento DESC);


--
-- Name: ix_corrida_tarea; Type: INDEX; Schema: app; Owner: -
--

CREATE INDEX ix_corrida_tarea ON app.tarea_corrida USING btree (tarea_id, inicio DESC);


--
-- Name: ix_laboratorio_imagen; Type: INDEX; Schema: app; Owner: -
--

CREATE INDEX ix_laboratorio_imagen ON app.laboratorio USING btree (imagen_id, corrida_en DESC);


--
-- Name: ix_sesion_usuario; Type: INDEX; Schema: app; Owner: -
--

CREATE INDEX ix_sesion_usuario ON app.sesion USING btree (usuario_id) WHERE (revocada_en IS NULL);


--
-- Name: ix_usuario_activo; Type: INDEX; Schema: app; Owner: -
--

CREATE INDEX ix_usuario_activo ON app.usuario USING btree (activo) WHERE activo;


--
-- Name: caseta_silo caseta_silo_caseta_id_fkey; Type: FK CONSTRAINT; Schema: alze; Owner: -
--

ALTER TABLE ONLY alze.caseta_silo
    ADD CONSTRAINT caseta_silo_caseta_id_fkey FOREIGN KEY (caseta_id) REFERENCES alze.dim_caseta(caseta_id);


--
-- Name: caseta_silo caseta_silo_silo_id_fkey; Type: FK CONSTRAINT; Schema: alze; Owner: -
--

ALTER TABLE ONLY alze.caseta_silo
    ADD CONSTRAINT caseta_silo_silo_id_fkey FOREIGN KEY (silo_id) REFERENCES alze.dim_silo(silo_id);


--
-- Name: cierre_dia cierre_dia_persona_id_fkey; Type: FK CONSTRAINT; Schema: alze; Owner: -
--

ALTER TABLE ONLY alze.cierre_dia
    ADD CONSTRAINT cierre_dia_persona_id_fkey FOREIGN KEY (persona_id) REFERENCES app.persona(persona_id);


--
-- Name: cierre_dia cierre_dia_usuario_id_fkey; Type: FK CONSTRAINT; Schema: alze; Owner: -
--

ALTER TABLE ONLY alze.cierre_dia
    ADD CONSTRAINT cierre_dia_usuario_id_fkey FOREIGN KEY (usuario_id) REFERENCES app.usuario(usuario_id);


--
-- Name: clasificacion_peso clasificacion_peso_recepcion_id_fkey; Type: FK CONSTRAINT; Schema: alze; Owner: -
--

ALTER TABLE ONLY alze.clasificacion_peso
    ADD CONSTRAINT clasificacion_peso_recepcion_id_fkey FOREIGN KEY (recepcion_id) REFERENCES alze.recepcion_bodega(recepcion_id);


--
-- Name: dim_caseta dim_caseta_unidad_id_fkey; Type: FK CONSTRAINT; Schema: alze; Owner: -
--

ALTER TABLE ONLY alze.dim_caseta
    ADD CONSTRAINT dim_caseta_unidad_id_fkey FOREIGN KEY (unidad_id) REFERENCES alze.dim_unidad(unidad_id);


--
-- Name: dim_encargado dim_encargado_unidad_id_fkey; Type: FK CONSTRAINT; Schema: alze; Owner: -
--

ALTER TABLE ONLY alze.dim_encargado
    ADD CONSTRAINT dim_encargado_unidad_id_fkey FOREIGN KEY (unidad_id) REFERENCES alze.dim_unidad(unidad_id);


--
-- Name: dim_silo dim_silo_unidad_id_fkey; Type: FK CONSTRAINT; Schema: alze; Owner: -
--

ALTER TABLE ONLY alze.dim_silo
    ADD CONSTRAINT dim_silo_unidad_id_fkey FOREIGN KEY (unidad_id) REFERENCES alze.dim_unidad(unidad_id);


--
-- Name: estandar estandar_raza_fkey; Type: FK CONSTRAINT; Schema: alze; Owner: -
--

ALTER TABLE ONLY alze.estandar
    ADD CONSTRAINT estandar_raza_fkey FOREIGN KEY (raza) REFERENCES alze.dim_raza(raza);


--
-- Name: fact_alimento_caseta fact_alimento_caseta_caseta_id_fkey; Type: FK CONSTRAINT; Schema: alze; Owner: -
--

ALTER TABLE ONLY alze.fact_alimento_caseta
    ADD CONSTRAINT fact_alimento_caseta_caseta_id_fkey FOREIGN KEY (caseta_id) REFERENCES alze.dim_caseta(caseta_id);


--
-- Name: fact_alimento_caseta fact_alimento_caseta_reporte_id_fkey; Type: FK CONSTRAINT; Schema: alze; Owner: -
--

ALTER TABLE ONLY alze.fact_alimento_caseta
    ADD CONSTRAINT fact_alimento_caseta_reporte_id_fkey FOREIGN KEY (reporte_id) REFERENCES alze.reporte(reporte_id);


--
-- Name: fact_alimento_caseta fact_alimento_caseta_silo_id_fkey; Type: FK CONSTRAINT; Schema: alze; Owner: -
--

ALTER TABLE ONLY alze.fact_alimento_caseta
    ADD CONSTRAINT fact_alimento_caseta_silo_id_fkey FOREIGN KEY (silo_id) REFERENCES alze.dim_silo(silo_id);


--
-- Name: fact_alimento_silo fact_alimento_silo_reporte_id_fkey; Type: FK CONSTRAINT; Schema: alze; Owner: -
--

ALTER TABLE ONLY alze.fact_alimento_silo
    ADD CONSTRAINT fact_alimento_silo_reporte_id_fkey FOREIGN KEY (reporte_id) REFERENCES alze.reporte(reporte_id);


--
-- Name: fact_alimento_silo fact_alimento_silo_silo_id_fkey; Type: FK CONSTRAINT; Schema: alze; Owner: -
--

ALTER TABLE ONLY alze.fact_alimento_silo
    ADD CONSTRAINT fact_alimento_silo_silo_id_fkey FOREIGN KEY (silo_id) REFERENCES alze.dim_silo(silo_id);


--
-- Name: fact_alimento_silo fact_alimento_silo_tipo_alimento_fkey; Type: FK CONSTRAINT; Schema: alze; Owner: -
--

ALTER TABLE ONLY alze.fact_alimento_silo
    ADD CONSTRAINT fact_alimento_silo_tipo_alimento_fkey FOREIGN KEY (tipo_alimento) REFERENCES alze.dim_tipo_alimento(tipo_alimento);


--
-- Name: fact_envases fact_envases_reporte_id_fkey; Type: FK CONSTRAINT; Schema: alze; Owner: -
--

ALTER TABLE ONLY alze.fact_envases
    ADD CONSTRAINT fact_envases_reporte_id_fkey FOREIGN KEY (reporte_id) REFERENCES alze.reporte(reporte_id);


--
-- Name: fact_envases fact_envases_tipo_envase_fkey; Type: FK CONSTRAINT; Schema: alze; Owner: -
--

ALTER TABLE ONLY alze.fact_envases
    ADD CONSTRAINT fact_envases_tipo_envase_fkey FOREIGN KEY (tipo_envase) REFERENCES alze.dim_envase(tipo_envase);


--
-- Name: fact_envases fact_envases_unidad_id_fkey; Type: FK CONSTRAINT; Schema: alze; Owner: -
--

ALTER TABLE ONLY alze.fact_envases
    ADD CONSTRAINT fact_envases_unidad_id_fkey FOREIGN KEY (unidad_id) REFERENCES alze.dim_unidad(unidad_id);


--
-- Name: fact_existencia fact_existencia_parvada_id_fkey; Type: FK CONSTRAINT; Schema: alze; Owner: -
--

ALTER TABLE ONLY alze.fact_existencia
    ADD CONSTRAINT fact_existencia_parvada_id_fkey FOREIGN KEY (parvada_id) REFERENCES alze.parvada(parvada_id);


--
-- Name: fact_existencia fact_existencia_reporte_id_fkey; Type: FK CONSTRAINT; Schema: alze; Owner: -
--

ALTER TABLE ONLY alze.fact_existencia
    ADD CONSTRAINT fact_existencia_reporte_id_fkey FOREIGN KEY (reporte_id) REFERENCES alze.reporte(reporte_id);


--
-- Name: fact_produccion fact_produccion_parvada_id_fkey; Type: FK CONSTRAINT; Schema: alze; Owner: -
--

ALTER TABLE ONLY alze.fact_produccion
    ADD CONSTRAINT fact_produccion_parvada_id_fkey FOREIGN KEY (parvada_id) REFERENCES alze.parvada(parvada_id);


--
-- Name: fact_produccion fact_produccion_reporte_id_fkey; Type: FK CONSTRAINT; Schema: alze; Owner: -
--

ALTER TABLE ONLY alze.fact_produccion
    ADD CONSTRAINT fact_produccion_reporte_id_fkey FOREIGN KEY (reporte_id) REFERENCES alze.reporte(reporte_id);


--
-- Name: imagen imagen_reporte_id_fkey; Type: FK CONSTRAINT; Schema: alze; Owner: -
--

ALTER TABLE ONLY alze.imagen
    ADD CONSTRAINT imagen_reporte_id_fkey FOREIGN KEY (reporte_id) REFERENCES alze.reporte(reporte_id);


--
-- Name: imagen imagen_unidad_id_fkey; Type: FK CONSTRAINT; Schema: alze; Owner: -
--

ALTER TABLE ONLY alze.imagen
    ADD CONSTRAINT imagen_unidad_id_fkey FOREIGN KEY (unidad_id) REFERENCES alze.dim_unidad(unidad_id);


--
-- Name: incidencia incidencia_caseta_id_fkey; Type: FK CONSTRAINT; Schema: alze; Owner: -
--

ALTER TABLE ONLY alze.incidencia
    ADD CONSTRAINT incidencia_caseta_id_fkey FOREIGN KEY (caseta_id) REFERENCES alze.dim_caseta(caseta_id);


--
-- Name: incidencia incidencia_parvada_id_fkey; Type: FK CONSTRAINT; Schema: alze; Owner: -
--

ALTER TABLE ONLY alze.incidencia
    ADD CONSTRAINT incidencia_parvada_id_fkey FOREIGN KEY (parvada_id) REFERENCES alze.parvada(parvada_id);


--
-- Name: incidencia incidencia_unidad_id_fkey; Type: FK CONSTRAINT; Schema: alze; Owner: -
--

ALTER TABLE ONLY alze.incidencia
    ADD CONSTRAINT incidencia_unidad_id_fkey FOREIGN KEY (unidad_id) REFERENCES alze.dim_unidad(unidad_id);


--
-- Name: interpretacion interpretacion_imagen_id_fkey; Type: FK CONSTRAINT; Schema: alze; Owner: -
--

ALTER TABLE ONLY alze.interpretacion
    ADD CONSTRAINT interpretacion_imagen_id_fkey FOREIGN KEY (imagen_id) REFERENCES alze.imagen(imagen_id);


--
-- Name: interpretacion interpretacion_reporte_id_fkey; Type: FK CONSTRAINT; Schema: alze; Owner: -
--

ALTER TABLE ONLY alze.interpretacion
    ADD CONSTRAINT interpretacion_reporte_id_fkey FOREIGN KEY (reporte_id) REFERENCES alze.reporte(reporte_id);


--
-- Name: parvada parvada_caseta_id_fkey; Type: FK CONSTRAINT; Schema: alze; Owner: -
--

ALTER TABLE ONLY alze.parvada
    ADD CONSTRAINT parvada_caseta_id_fkey FOREIGN KEY (caseta_id) REFERENCES alze.dim_caseta(caseta_id);


--
-- Name: parvada parvada_parvada_origen_id_fkey; Type: FK CONSTRAINT; Schema: alze; Owner: -
--

ALTER TABLE ONLY alze.parvada
    ADD CONSTRAINT parvada_parvada_origen_id_fkey FOREIGN KEY (parvada_origen_id) REFERENCES alze.parvada(parvada_id);


--
-- Name: parvada parvada_raza_fkey; Type: FK CONSTRAINT; Schema: alze; Owner: -
--

ALTER TABLE ONLY alze.parvada
    ADD CONSTRAINT parvada_raza_fkey FOREIGN KEY (raza) REFERENCES alze.dim_raza(raza);


--
-- Name: raw_alimento raw_alimento_reporte_id_fkey; Type: FK CONSTRAINT; Schema: alze; Owner: -
--

ALTER TABLE ONLY alze.raw_alimento
    ADD CONSTRAINT raw_alimento_reporte_id_fkey FOREIGN KEY (reporte_id) REFERENCES alze.reporte(reporte_id);


--
-- Name: raw_envases raw_envases_reporte_id_fkey; Type: FK CONSTRAINT; Schema: alze; Owner: -
--

ALTER TABLE ONLY alze.raw_envases
    ADD CONSTRAINT raw_envases_reporte_id_fkey FOREIGN KEY (reporte_id) REFERENCES alze.reporte(reporte_id);


--
-- Name: raw_existencia raw_existencia_reporte_id_fkey; Type: FK CONSTRAINT; Schema: alze; Owner: -
--

ALTER TABLE ONLY alze.raw_existencia
    ADD CONSTRAINT raw_existencia_reporte_id_fkey FOREIGN KEY (reporte_id) REFERENCES alze.reporte(reporte_id);


--
-- Name: raw_produccion raw_produccion_reporte_id_fkey; Type: FK CONSTRAINT; Schema: alze; Owner: -
--

ALTER TABLE ONLY alze.raw_produccion
    ADD CONSTRAINT raw_produccion_reporte_id_fkey FOREIGN KEY (reporte_id) REFERENCES alze.reporte(reporte_id);


--
-- Name: recepcion_bodega recepcion_bodega_reporte_id_fkey; Type: FK CONSTRAINT; Schema: alze; Owner: -
--

ALTER TABLE ONLY alze.recepcion_bodega
    ADD CONSTRAINT recepcion_bodega_reporte_id_fkey FOREIGN KEY (reporte_id) REFERENCES alze.reporte(reporte_id);


--
-- Name: recepcion_bodega recepcion_bodega_unidad_id_fkey; Type: FK CONSTRAINT; Schema: alze; Owner: -
--

ALTER TABLE ONLY alze.recepcion_bodega
    ADD CONSTRAINT recepcion_bodega_unidad_id_fkey FOREIGN KEY (unidad_id) REFERENCES alze.dim_unidad(unidad_id);


--
-- Name: reporte reporte_encargado_id_fkey; Type: FK CONSTRAINT; Schema: alze; Owner: -
--

ALTER TABLE ONLY alze.reporte
    ADD CONSTRAINT reporte_encargado_id_fkey FOREIGN KEY (encargado_id) REFERENCES alze.dim_encargado(encargado_id);


--
-- Name: reporte reporte_unidad_id_fkey; Type: FK CONSTRAINT; Schema: alze; Owner: -
--

ALTER TABLE ONLY alze.reporte
    ADD CONSTRAINT reporte_unidad_id_fkey FOREIGN KEY (unidad_id) REFERENCES alze.dim_unidad(unidad_id);


--
-- Name: validacion_control validacion_control_persona_id_fkey; Type: FK CONSTRAINT; Schema: alze; Owner: -
--

ALTER TABLE ONLY alze.validacion_control
    ADD CONSTRAINT validacion_control_persona_id_fkey FOREIGN KEY (persona_id) REFERENCES app.persona(persona_id);


--
-- Name: validacion_control validacion_control_reporte_id_fkey; Type: FK CONSTRAINT; Schema: alze; Owner: -
--

ALTER TABLE ONLY alze.validacion_control
    ADD CONSTRAINT validacion_control_reporte_id_fkey FOREIGN KEY (reporte_id) REFERENCES alze.reporte(reporte_id);


--
-- Name: validacion_control validacion_control_usuario_id_fkey; Type: FK CONSTRAINT; Schema: alze; Owner: -
--

ALTER TABLE ONLY alze.validacion_control
    ADD CONSTRAINT validacion_control_usuario_id_fkey FOREIGN KEY (usuario_id) REFERENCES app.usuario(usuario_id);


--
-- Name: validacion validacion_reporte_id_fkey; Type: FK CONSTRAINT; Schema: alze; Owner: -
--

ALTER TABLE ONLY alze.validacion
    ADD CONSTRAINT validacion_reporte_id_fkey FOREIGN KEY (reporte_id) REFERENCES alze.reporte(reporte_id);


--
-- Name: alerta_enviada alerta_enviada_alerta_id_fkey; Type: FK CONSTRAINT; Schema: app; Owner: -
--

ALTER TABLE ONLY app.alerta_enviada
    ADD CONSTRAINT alerta_enviada_alerta_id_fkey FOREIGN KEY (alerta_id) REFERENCES app.alerta(alerta_id);


--
-- Name: auditoria auditoria_usuario_id_fkey; Type: FK CONSTRAINT; Schema: app; Owner: -
--

ALTER TABLE ONLY app.auditoria
    ADD CONSTRAINT auditoria_usuario_id_fkey FOREIGN KEY (usuario_id) REFERENCES app.usuario(usuario_id);


--
-- Name: configuracion configuracion_actualizado_por_fkey; Type: FK CONSTRAINT; Schema: app; Owner: -
--

ALTER TABLE ONLY app.configuracion
    ADD CONSTRAINT configuracion_actualizado_por_fkey FOREIGN KEY (actualizado_por) REFERENCES app.usuario(usuario_id);


--
-- Name: importacion importacion_usuario_id_fkey; Type: FK CONSTRAINT; Schema: app; Owner: -
--

ALTER TABLE ONLY app.importacion
    ADD CONSTRAINT importacion_usuario_id_fkey FOREIGN KEY (usuario_id) REFERENCES app.usuario(usuario_id);


--
-- Name: laboratorio laboratorio_imagen_id_fkey; Type: FK CONSTRAINT; Schema: app; Owner: -
--

ALTER TABLE ONLY app.laboratorio
    ADD CONSTRAINT laboratorio_imagen_id_fkey FOREIGN KEY (imagen_id) REFERENCES alze.imagen(imagen_id) ON DELETE CASCADE;


--
-- Name: persona persona_unidad_id_fkey; Type: FK CONSTRAINT; Schema: app; Owner: -
--

ALTER TABLE ONLY app.persona
    ADD CONSTRAINT persona_unidad_id_fkey FOREIGN KEY (unidad_id) REFERENCES alze.dim_unidad(unidad_id);


--
-- Name: rol_permiso rol_permiso_permiso_fkey; Type: FK CONSTRAINT; Schema: app; Owner: -
--

ALTER TABLE ONLY app.rol_permiso
    ADD CONSTRAINT rol_permiso_permiso_fkey FOREIGN KEY (permiso) REFERENCES app.permiso(permiso) ON DELETE CASCADE;


--
-- Name: rol_permiso rol_permiso_rol_id_fkey; Type: FK CONSTRAINT; Schema: app; Owner: -
--

ALTER TABLE ONLY app.rol_permiso
    ADD CONSTRAINT rol_permiso_rol_id_fkey FOREIGN KEY (rol_id) REFERENCES app.rol(rol_id) ON DELETE CASCADE;


--
-- Name: sesion sesion_usuario_id_fkey; Type: FK CONSTRAINT; Schema: app; Owner: -
--

ALTER TABLE ONLY app.sesion
    ADD CONSTRAINT sesion_usuario_id_fkey FOREIGN KEY (usuario_id) REFERENCES app.usuario(usuario_id) ON DELETE CASCADE;


--
-- Name: tarea_corrida tarea_corrida_tarea_id_fkey; Type: FK CONSTRAINT; Schema: app; Owner: -
--

ALTER TABLE ONLY app.tarea_corrida
    ADD CONSTRAINT tarea_corrida_tarea_id_fkey FOREIGN KEY (tarea_id) REFERENCES app.tarea(tarea_id) ON DELETE CASCADE;


--
-- Name: usuario usuario_creado_por_fkey; Type: FK CONSTRAINT; Schema: app; Owner: -
--

ALTER TABLE ONLY app.usuario
    ADD CONSTRAINT usuario_creado_por_fkey FOREIGN KEY (creado_por) REFERENCES app.usuario(usuario_id);


--
-- Name: usuario usuario_persona_id_fkey; Type: FK CONSTRAINT; Schema: app; Owner: -
--

ALTER TABLE ONLY app.usuario
    ADD CONSTRAINT usuario_persona_id_fkey FOREIGN KEY (persona_id) REFERENCES app.persona(persona_id);


--
-- Name: usuario usuario_rol_id_fkey; Type: FK CONSTRAINT; Schema: app; Owner: -
--

ALTER TABLE ONLY app.usuario
    ADD CONSTRAINT usuario_rol_id_fkey FOREIGN KEY (rol_id) REFERENCES app.rol(rol_id);


--
-- Name: usuario usuario_unidad_id_fkey; Type: FK CONSTRAINT; Schema: app; Owner: -
--

ALTER TABLE ONLY app.usuario
    ADD CONSTRAINT usuario_unidad_id_fkey FOREIGN KEY (unidad_id) REFERENCES alze.dim_unidad(unidad_id);


--
-- PostgreSQL database dump complete
--

\unrestrict loCBfhGp5fNwPd51nE7vKilkNGP3m7QPgJGScIopHgIUYIqx3ZweRHDjOXWwkCq

