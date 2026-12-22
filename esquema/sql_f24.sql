-- sql_f24.sql — Patrones a revisar y panel privado de auditoría (plan de alertas, fase 4, W47, 21-dic-2026)
--
-- Lo que cuadra pero se sale de lo normal, o se repite, medido por sección contra su propia historia. NO va en la
-- casilla ni en rojo: es una pregunta para Dirección, no una alarma para quien coteja.
--
--   1. Permisos nuevos, sólo Root: patrones.ver (ver el panel y dejar constancia) y patrones.configurar (encender por
--      sección, fijar umbrales, medir). «auditoria.ver» ya existía y lo tienen los tres perfiles: no sirve.
--   2. app.patron_regla: las reglas, con su referencia, cómo se confirma y sus umbrales PROPUESTOS. Van aparte de
--      app.regla_validacion A PROPÓSITO: ésa la ven Operador y Consulta en Catálogos, y enseñarle el umbral a quien
--      coteja es enseñarle dónde no se nota (skill control-interno-y-fraude-operativo, §7).
--   3. app.patron_seccion: qué regla está encendida en qué sección. Todo nace APAGADO: mide en sombra.
--   4. app.patron_hallazgo: lo que encontró cada medición, con su serie, sus hojas y la constancia de quien lo revisó.
--   5. app.patron_medicion: cada medición en sombra, con cuántos avisos daría cada regla por sección.
--   6. Parámetro patrones.ventana_dias (56, PROPUESTO) y la entrada del menú.
--
-- Idempotente: correrlo dos veces no cambia nada la segunda (INSERT … ON CONFLICT DO NOTHING, IF NOT EXISTS).
--
-- REVERSA (sólo deshace lo que este script creó):
--   DELETE FROM app.menu_entrada WHERE clave='patrones';
--   DELETE FROM app.configuracion WHERE clave='patrones.ventana_dias';
--   DROP TABLE IF EXISTS app.patron_hallazgo, app.patron_seccion, app.patron_medicion, app.patron_regla;
--   DELETE FROM app.rol_permiso WHERE permiso IN ('patrones.ver','patrones.configurar');
--   DELETE FROM app.permiso WHERE permiso IN ('patrones.ver','patrones.configurar');

BEGIN;

INSERT INTO app.permiso (permiso, modulo, accion, descripcion, sensible, orden) VALUES
 ('patrones.ver', 'patrones', 'ver',
  'Ver los patrones a revisar por sección y dejar constancia de lo revisado. Privado de Dirección', true, 96),
 ('patrones.configurar', 'patrones', 'configurar',
  'Encender patrones por sección, fijar sus umbrales y medir', true, 97)
ON CONFLICT (permiso) DO NOTHING;

INSERT INTO app.rol_permiso (rol_id, permiso) VALUES ('root', 'patrones.ver'), ('root', 'patrones.configurar')
ON CONFLICT DO NOTHING;

CREATE TABLE IF NOT EXISTS app.patron_regla (
    codigo         text PRIMARY KEY,
    nombre         text NOT NULL,
    corto          text NOT NULL,
    que_mira       text NOT NULL,
    contra_que     text NOT NULL,
    como_confirmar text NOT NULL,
    medida         text NOT NULL,
    parametros     jsonb NOT NULL DEFAULT '{}'::jsonb,
    etiquetas      jsonb NOT NULL DEFAULT '{}'::jsonb,
    activa         boolean NOT NULL DEFAULT true,
    orden          smallint NOT NULL DEFAULT 0,
    actualizado_por text,
    actualizado_en timestamptz
);
ALTER TABLE app.patron_regla OWNER TO avicola;
COMMENT ON TABLE app.patron_regla IS 'Reglas de patrón (fase 4). Aparte de regla_validacion: sus umbrales no los ve quien coteja.';

INSERT INTO app.patron_regla (codigo, nombre, corto, que_mira, contra_que, como_confirmar, medida, parametros, etiquetas, orden) VALUES
 ('P01', 'Diferencias siempre del mismo lado', 'Mismo lado',
  'Entre lo escrito en el TOTAL de producción y la suma de las casetas, hoja por hoja: si muchas hojas seguidas quedan del mismo lado.',
  'El azar: si las diferencias fueran errores, caerían a los dos lados. Ocho hojas seguidas del mismo lado pasa 1 vez en 256.',
  'Mirar en la foto las hojas de la racha: si el TOTAL se escribió antes de sumar, o si una caseta se anota aparte. Después, contar en sitio un día sin avisar.',
  'hojas', '{"racha": 8}',
  '{"racha": "Hojas seguidas del mismo lado"}', 10),
 ('P02', 'Postura por debajo de su propia historia', 'Postura',
  'El porcentaje de postura de cada caseta (piezas entre aves), varios días seguidos por debajo de su mediana reciente. El mínimo del estándar de la raza se muestra como contexto.',
  'La mediana de la misma caseta en los días anteriores y el estándar de la raza a esa edad (punto de partida, no norma).',
  'Descartar primero edad del lote, clima, enfermedad, cambio de alimento o falla de equipo. Si no, conteo sorpresa del huevo de la caseta y cruce con lo que salió de la granja ese día.',
  'piezas', '{"dias": 5, "caida_puntos": 3, "ventana": 14}',
  '{"dias": "Días seguidos abajo", "caida_puntos": "Puntos de postura abajo de su mediana", "ventana": "Días de historia que se comparan"}', 20),
 ('P03', 'Mortalidad arriba de su banda', 'Mortalidad',
  'Las aves muertas por día de cada caseta, por encima de la banda de su propia historia.',
  'La mediana de la misma caseta en los días anteriores, más k veces su variación normal.',
  'Revisar con el encargado y el veterinario si hubo causa (calor, enfermedad, manejo). Si no, contar las aves de la caseta y cotejar contra la existencia.',
  'aves', '{"ventana": 28, "k": 3, "minimo": 3, "dias": 3, "de_ultimos": 7}',
  '{"ventana": "Días de historia que se comparan", "k": "Veces su variación normal", "minimo": "Aves de más, como mínimo", "dias": "Días fuera de banda", "de_ultimos": "Dentro de cuántos días"}', 30),
 ('P04', 'Alimento por ave fuera de su banda', 'Alimento',
  'Los gramos de alimento por ave al día de cada caseta, varios días seguidos por encima de lo que esa caseta consume normalmente.',
  'La mediana de la misma caseta en los días anteriores y el consumo del estándar de la raza.',
  'Cruzar el alimento recibido y el pesaje del silo contra el consumo anotado; revisar si cambió el tipo de alimento.',
  'kg', '{"ventana": 14, "pct": 15, "dias": 3}',
  '{"ventana": "Días de historia que se comparan", "pct": "% arriba de lo normal", "dias": "Días seguidos"}', 40),
 ('P05', 'Correcciones siempre hacia el mismo lado', 'Correcciones',
  'Las correcciones a mano de una misma cuenta: si casi todas van hacia menos huevo o más mortalidad.',
  'El error de lectura, que se corrige hacia los dos lados.',
  'Abrir la historia de cada número corregido y compararlo con la foto. Si la foto respalda la corrección, no hay patrón.',
  'correcciones', '{"minimo": 10, "pct": 90}',
  '{"minimo": "Correcciones, como mínimo", "pct": "% hacia el mismo lado"}', 50),
 ('P06', 'Hojas firmadas que se reabren', 'Reaperturas',
  'Cuántas hojas firmadas de la sección se reabrieron en los últimos días.',
  'Una hoja firmada se reabre por excepción.',
  'Leer el motivo y el texto de cada reapertura en la bitácora, y qué cifras cambiaron después de firmar.',
  'reaperturas', '{"minimo": 2, "dias": 30}',
  '{"minimo": "Hojas reabiertas", "dias": "En los últimos días"}', 60),
 ('P07', 'Días sin hoja', 'Sin hoja',
  'Días seguidos en que la sección no mandó hoja. No cuentan los días en que faltó la hoja de más de la mitad de las secciones: eso es del sistema, no de la sección.',
  'Una hoja por sección y por día.',
  'Preguntar a la granja si la hoja existe en papel y pedir la foto; revisar si el bot estuvo caído esos días.',
  'días', '{"dias_seguidos": 3, "caida_general_pct": 50}',
  '{"dias_seguidos": "Días seguidos sin hoja", "caida_general_pct": "% de secciones sin hoja que lo vuelve del sistema"}', 70),
 ('P08', 'Cifras redondas de más', 'Redondas',
  'Las piezas sueltas (restos) que terminan en 0 o en 5, más de lo que daría contar una por una.',
  'Contando de verdad, 2 de cada 10 cifras terminan en 0 o en 5.',
  'Dice que esas cifras no se contaron una por una; no dice que falte producto. Contar en sitio un día y comparar contra lo anotado.',
  '% redondas', '{"minimo": 30, "pct": 40}',
  '{"minimo": "Cifras, como mínimo", "pct": "% que terminan en 0 o en 5"}', 80),
 ('P09', 'La misma cifra repetida', 'Repetida',
  'La misma producción, o la misma mortalidad de 5 aves o más, en una caseta varias hojas seguidas; o la misma producción en dos casetas el mismo día.',
  'Contando de verdad, la cifra cambia de un día a otro y de una caseta a otra.',
  'Ver en la foto si la cifra se copió del día o de la caseta anterior; contar en sitio.',
  'repeticiones', '{"dias": 3, "minimo_mortalidad": 5}',
  '{"dias": "Hojas seguidas con la misma cifra", "minimo_mortalidad": "Mortalidad repetida desde (aves)"}', 90),
 ('P10', 'Hojas que no cuadran, concentradas', 'Marcas',
  'Cuántas marcas de «no cuadra» por hoja tiene la sección, contra lo que tienen las demás.',
  'La mediana de marcas de «no cuadra» por hoja de todas las secciones.',
  'Revisar con el encargado cómo se llena la hoja; una capacitación suele bastar. Si sigue, revisar las hojas en la foto.',
  'marcas por hoja', '{"veces": 2, "minimo_hojas": 10}',
  '{"veces": "Veces la mediana de las secciones", "minimo_hojas": "Hojas, como mínimo"}', 100)
ON CONFLICT (codigo) DO NOTHING;

CREATE TABLE IF NOT EXISTS app.patron_seccion (
    unidad_id      text NOT NULL REFERENCES alze.dim_unidad (unidad_id) ON DELETE CASCADE,
    codigo         text NOT NULL REFERENCES app.patron_regla (codigo) ON DELETE CASCADE,
    encendida      boolean NOT NULL DEFAULT false,
    actualizado_por text,
    actualizado_en timestamptz,
    PRIMARY KEY (unidad_id, codigo)
);
ALTER TABLE app.patron_seccion OWNER TO avicola;
COMMENT ON TABLE app.patron_seccion IS 'Qué patrón está encendido en qué sección. Sin renglón = apagado: mide en sombra.';

CREATE TABLE IF NOT EXISTS app.patron_hallazgo (
    hallazgo_id    bigserial PRIMARY KEY,
    codigo         text NOT NULL REFERENCES app.patron_regla (codigo) ON DELETE CASCADE,
    unidad_id      text NOT NULL,
    clave          text NOT NULL,
    desde          date,
    hasta          date,
    valor          numeric,
    referencia     numeric,
    magnitud       numeric,
    texto          text NOT NULL,
    serie          jsonb,
    hojas          jsonb,
    revisores      jsonb,
    primera_vez    timestamptz NOT NULL DEFAULT now(),
    medido_en      timestamptz NOT NULL DEFAULT now(),
    vigente        boolean NOT NULL DEFAULT true,
    revisado_en    timestamptz,
    revisado_por   text,
    hasta_revisado date,
    constancia     text CHECK (constancia IN ('sin_hallazgos', 'hallazgo')),
    nota           text,
    UNIQUE (codigo, unidad_id, clave)
);
ALTER TABLE app.patron_hallazgo OWNER TO avicola;
COMMENT ON TABLE app.patron_hallazgo IS 'Lo que encontró la medición de patrones; la constancia dice quién lo revisó y qué halló.';
CREATE INDEX IF NOT EXISTS patron_hallazgo_abiertos ON app.patron_hallazgo (unidad_id) WHERE vigente AND revisado_en IS NULL;

CREATE TABLE IF NOT EXISTS app.patron_medicion (
    medicion_id    bigserial PRIMARY KEY,
    medido_en      timestamptz NOT NULL DEFAULT now(),
    desde          date NOT NULL,
    hasta          date NOT NULL,
    por            text,
    resumen        jsonb NOT NULL
);
ALTER TABLE app.patron_medicion OWNER TO avicola;
COMMENT ON TABLE app.patron_medicion IS 'Cada medición en sombra: avisos por regla y sección, por día y por quien cotejó.';

INSERT INTO app.configuracion (clave, grupo, etiqueta, descripcion, valor, valor_default, tipo, nivel_edicion, requerido, orden)
VALUES ('patrones.ventana_dias', 'Patrones', 'Días que mide cada medición de patrones',
        'Cuántos días hacia atrás revisa cada medición de patrones. PROPUESTO: 56 (ocho semanas).',
        '56', '56', 'entero', 'root', true, 90)
ON CONFLICT (clave) DO NOTHING;

INSERT INTO app.menu_entrada (clave, grupo, grupo_orden, texto, ruta, permiso, orden, activa)
VALUES ('patrones', 'Administración', 6, 'Patrones a revisar', '/patrones', 'patrones.ver', 9, true)
ON CONFLICT (clave) DO NOTHING;

COMMIT;
