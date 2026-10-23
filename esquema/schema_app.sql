-- =====================================================================
-- ALZE Avicola — capa de APLICACION
-- Usuarios, roles, permisos, configuracion, reglas de validacion,
-- catalogos administrables y auditoria.
--
-- Separada en el esquema 'app' a proposito: 'alze' es el dominio del
-- negocio (lo que se mide); 'app' es la aplicacion (quien la opera y
-- como esta configurada). Mezclarlas obliga a versionar juntas dos
-- cosas que cambian por razones distintas.
-- =====================================================================

CREATE SCHEMA IF NOT EXISTS app;

-- =====================================================================
-- 1. PERMISOS — la unidad atomica. Un permiso es una accion concreta.
-- =====================================================================

CREATE TABLE IF NOT EXISTS app.permiso (
    permiso     TEXT PRIMARY KEY,
    modulo      TEXT NOT NULL,
    accion      TEXT NOT NULL,
    descripcion TEXT NOT NULL,
    -- Un permiso 'peligroso' no puede otorgarse a un rol no-sistema
    -- desde la interfaz sin confirmacion explicita.
    sensible    BOOLEAN NOT NULL DEFAULT FALSE,
    orden       SMALLINT NOT NULL DEFAULT 0
);
COMMENT ON TABLE app.permiso IS 'Catalogo cerrado. Se agrega con migracion, nunca desde la interfaz: un permiso sin codigo que lo verifique es una mentira';

-- =====================================================================
-- 2. ROLES
-- =====================================================================

CREATE TABLE IF NOT EXISTS app.rol (
    rol_id      TEXT PRIMARY KEY,
    nombre      TEXT NOT NULL UNIQUE,
    descripcion TEXT NOT NULL,
    -- Los roles de sistema no se pueden borrar ni renombrar.
    es_sistema  BOOLEAN NOT NULL DEFAULT FALSE,
    orden       SMALLINT NOT NULL DEFAULT 0,
    creado_en   TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS app.rol_permiso (
    rol_id      TEXT NOT NULL REFERENCES app.rol ON DELETE CASCADE,
    permiso     TEXT NOT NULL REFERENCES app.permiso ON DELETE CASCADE,
    PRIMARY KEY (rol_id, permiso)
);

-- =====================================================================
-- 3. USUARIOS
--    La firma de Control de Produccion es un USUARIO, no un texto libre.
-- =====================================================================

CREATE TABLE IF NOT EXISTS app.usuario (
    usuario_id      BIGSERIAL PRIMARY KEY,
    usuario         TEXT NOT NULL UNIQUE,
    nombre          TEXT NOT NULL,
    correo          TEXT UNIQUE,
    rol_id          TEXT NOT NULL REFERENCES app.rol,
    -- scrypt de la biblioteca estandar. Formato: scrypt$n$r$p$salt$hash
    clave_hash      TEXT NOT NULL,
    debe_cambiar_clave BOOLEAN NOT NULL DEFAULT TRUE,
    activo          BOOLEAN NOT NULL DEFAULT TRUE,
    -- Ambito opcional: un encargado solo ve su unidad. NULL = todas.
    unidad_id       TEXT REFERENCES alze.dim_unidad,
    telefono        TEXT,
    intentos_fallidos SMALLINT NOT NULL DEFAULT 0,
    bloqueado_hasta TIMESTAMPTZ,
    ultimo_acceso   TIMESTAMPTZ,
    creado_en       TIMESTAMPTZ NOT NULL DEFAULT now(),
    creado_por      BIGINT REFERENCES app.usuario,
    CHECK (usuario = lower(usuario))
);
COMMENT ON COLUMN app.usuario.unidad_id IS 'Ambito de datos. NULL = ve todas las unidades';
COMMENT ON COLUMN app.usuario.bloqueado_hasta IS 'Bloqueo temporal tras intentos fallidos. Defensa basica contra fuerza bruta';

CREATE INDEX IF NOT EXISTS ix_usuario_activo ON app.usuario (activo) WHERE activo;

-- =====================================================================
-- 4. SESIONES — del lado del servidor, revocables.
-- =====================================================================

CREATE TABLE IF NOT EXISTS app.sesion (
    token_hash  TEXT PRIMARY KEY,
    usuario_id  BIGINT NOT NULL REFERENCES app.usuario ON DELETE CASCADE,
    creada_en   TIMESTAMPTZ NOT NULL DEFAULT now(),
    expira_en   TIMESTAMPTZ NOT NULL,
    ip          TEXT,
    agente      TEXT,
    revocada_en TIMESTAMPTZ
);
COMMENT ON TABLE app.sesion IS 'Se guarda el HASH del token, nunca el token. Un volcado de la base no permite suplantar a nadie';

CREATE INDEX IF NOT EXISTS ix_sesion_usuario ON app.sesion (usuario_id) WHERE revocada_en IS NULL;

-- =====================================================================
-- 5. CONFIGURACION — todo parametro operativo, editable sin tocar codigo
-- =====================================================================

CREATE TABLE IF NOT EXISTS app.configuracion (
    clave           TEXT PRIMARY KEY,
    grupo           TEXT NOT NULL,
    etiqueta        TEXT NOT NULL,
    descripcion     TEXT,
    valor           TEXT,
    valor_default   TEXT,
    tipo            TEXT NOT NULL CHECK (tipo IN ('texto','entero','decimal','booleano','hora','json','secreto','opcion')),
    opciones        TEXT,
    -- Quien puede cambiarla. Las llaves de API son solo de root.
    nivel_edicion   TEXT NOT NULL DEFAULT 'operador' CHECK (nivel_edicion IN ('root','operador')),
    requerido       BOOLEAN NOT NULL DEFAULT FALSE,
    orden           SMALLINT NOT NULL DEFAULT 0,
    actualizado_en  TIMESTAMPTZ,
    actualizado_por BIGINT REFERENCES app.usuario
);
COMMENT ON COLUMN app.configuracion.tipo IS 'secreto = se muestra enmascarado en la interfaz y no se registra su valor en auditoria';

-- =====================================================================
-- 6. REGLAS DE VALIDACION — administrables, no fijas en codigo
-- =====================================================================

CREATE TABLE IF NOT EXISTS app.regla_validacion (
    codigo      TEXT PRIMARY KEY,
    nombre      TEXT NOT NULL,
    descripcion TEXT NOT NULL,
    -- Que compara la regla, en lenguaje llano para la interfaz
    formula     TEXT,
    bloque      TEXT NOT NULL CHECK (bloque IN ('produccion','existencia','alimento','envases','general')),
    nivel       TEXT NOT NULL CHECK (nivel IN ('ok','warn','error','no_verificable')),
    activa      BOOLEAN NOT NULL DEFAULT TRUE,
    -- Tolerancias y umbrales configurables por regla
    parametros  JSONB NOT NULL DEFAULT '{}'::jsonb,
    es_sistema  BOOLEAN NOT NULL DEFAULT TRUE,
    orden       SMALLINT NOT NULL DEFAULT 0
);
COMMENT ON TABLE app.regla_validacion IS 'El catalogo de validaciones deja de vivir en un skill y pasa a ser configuracion. Se pueden desactivar y ajustar sin tocar codigo';

-- =====================================================================
-- 7. AUDITORIA — quien hizo que, cuando
-- =====================================================================

CREATE TABLE IF NOT EXISTS app.auditoria (
    auditoria_id BIGSERIAL PRIMARY KEY,
    momento     TIMESTAMPTZ NOT NULL DEFAULT now(),
    usuario_id  BIGINT REFERENCES app.usuario,
    usuario_txt TEXT,
    accion      TEXT NOT NULL,
    entidad     TEXT NOT NULL,
    llave       TEXT,
    antes       JSONB,
    despues     JSONB,
    ip          TEXT,
    nota        TEXT
);
COMMENT ON TABLE app.auditoria IS 'usuario_txt conserva el nombre aunque el usuario se borre: la auditoria no puede perder el actor';

CREATE INDEX IF NOT EXISTS ix_auditoria_momento ON app.auditoria (momento DESC);
CREATE INDEX IF NOT EXISTS ix_auditoria_entidad ON app.auditoria (entidad, llave);

-- =====================================================================
-- 8. IMPORTACIONES — rastro de cada carga de catalogo
-- =====================================================================

CREATE TABLE IF NOT EXISTS app.importacion (
    importacion_id BIGSERIAL PRIMARY KEY,
    tabla       TEXT NOT NULL,
    archivo     TEXT NOT NULL,
    filas_leidas    INTEGER NOT NULL DEFAULT 0,
    filas_insertadas INTEGER NOT NULL DEFAULT 0,
    filas_actualizadas INTEGER NOT NULL DEFAULT 0,
    filas_rechazadas INTEGER NOT NULL DEFAULT 0,
    detalle_rechazos JSONB,
    modo        TEXT NOT NULL CHECK (modo IN ('simulacion','aplicar')),
    usuario_id  BIGINT REFERENCES app.usuario,
    momento     TIMESTAMPTZ NOT NULL DEFAULT now()
);
COMMENT ON COLUMN app.importacion.modo IS 'simulacion = se valida y se reporta sin escribir. Toda importacion debe poder probarse antes de aplicarse';

-- =====================================================================
-- 9. ENLACE CON EL DOMINIO — la firma es un usuario
-- =====================================================================

ALTER TABLE alze.validacion_control
    ADD COLUMN IF NOT EXISTS usuario_id BIGINT REFERENCES app.usuario;
COMMENT ON COLUMN alze.validacion_control.usuario_id IS
    'La firma de Control de Produccion es un usuario real. validado_por queda como respaldo textual historico';

-- =====================================================================
-- 10. VISTAS
-- =====================================================================

CREATE OR REPLACE VIEW app.v_usuario_permiso AS
SELECT u.usuario_id, u.usuario, u.nombre, u.activo, u.unidad_id,
       r.rol_id, r.nombre AS rol, rp.permiso
FROM app.usuario u
JOIN app.rol r ON r.rol_id = u.rol_id
LEFT JOIN app.rol_permiso rp ON rp.rol_id = r.rol_id;

CREATE OR REPLACE VIEW app.v_matriz_permisos AS
SELECT p.modulo, p.accion, p.permiso, p.descripcion,
       bool_or(rp.rol_id = 'root')     AS root,
       bool_or(rp.rol_id = 'operador') AS operador,
       bool_or(rp.rol_id = 'consulta') AS consulta
FROM app.permiso p
LEFT JOIN app.rol_permiso rp ON rp.permiso = p.permiso
GROUP BY p.modulo, p.accion, p.permiso, p.descripcion, p.orden
ORDER BY p.orden, p.modulo, p.accion;
