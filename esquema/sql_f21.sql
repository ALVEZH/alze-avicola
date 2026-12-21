-- sql_f21.sql — Colores por origen (plan de alertas, fase 1, 21-dic-2026, TODO W47)
--
-- Qué hace
--   1. app.color_marca: el catálogo de colores, figuras y textos de las marcas del cotejo. Editable en
--      Catálogos → Colores de las marcas. La paleta se comprobó el 21-dic con check_contrast.py y check_palette.py
--      (dataink): AA en todos los textos y ΔE >= 22.9 entre azul, ámbar, magenta y rojo con las tres formas de
--      daltonismo. La primera propuesta (azul, ámbar, morado, rojo) falló: azul y morado, ΔE 0.8.
--   2. app.regla_validacion.origen: de dónde viene cada marca. Se asignó leyendo la FÓRMULA de cada regla, no su
--      nombre (PROPUESTO hasta que Control de Producción lo confirme):
--        lectura  R5 (las dos lecturas no coinciden), R4 (bloque derecho corrido o ilegible), V12 (renglón sin parvada)
--        papel    V1 V2 V3 V4 V5 V6 V7 V8: cuentas del propio papel (renglón contra total, %, balances, arrastre, edad)
--        rango    V9 (más aves que la capacidad), V10 y V11 (valores imposibles), V13 (cajas imposibles)
--        catalogo V8b (la fecha de nacimiento de la parvada cambia entre hojas: no es de la hoja)
--
-- Se corre como postgres (la tabla queda de avicola, como las demás). Idempotente: la segunda corrida no cambia nada
-- (los INSERT llevan ON CONFLICT DO NOTHING y el UPDATE sólo llena los vacíos).
--
-- Reversa (en este orden):
--   ALTER TABLE app.regla_validacion DROP COLUMN IF EXISTS origen;
--   DROP TABLE IF EXISTS app.color_marca;
--   DELETE FROM app.menu_entrada WHERE clave='colores';   -- (no se agrega entrada de menú: vive en Catálogos)
--   El código anterior no lee ninguna de las dos: con la reversa vuelve a pintar por nivel.

BEGIN;

CREATE TABLE IF NOT EXISTS app.color_marca (
    clave          text PRIMARY KEY CHECK (clave ~ '^[a-z_]+$'),
    nombre         text NOT NULL,
    color          text NOT NULL CHECK (color ~ '^#[0-9a-fA-F]{6}$'),
    fondo          text NOT NULL CHECK (fondo ~ '^#[0-9a-fA-F]{6}$'),
    texto_color    text NOT NULL CHECK (texto_color ~ '^#[0-9a-fA-F]{6}$'),
    simbolo        text NOT NULL DEFAULT '',
    forma          text NOT NULL CHECK (forma IN ('circulo','triangulo','cuadro','candado','serie')),
    orden          integer NOT NULL,
    detiene_firma  boolean NOT NULL DEFAULT false,
    en_casilla     boolean NOT NULL DEFAULT true,
    descripcion    text,
    actualizado_en timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE app.color_marca OWNER TO avicola;
COMMENT ON TABLE app.color_marca IS 'Colores, figuras y textos de las marcas del cotejo (plan de alertas, fase 1, 21-dic-2026). El orden menor manda el color de la casilla.';

INSERT INTO app.color_marca (clave,nombre,color,fondo,texto_color,simbolo,forma,orden,detiene_firma,en_casilla,descripcion) VALUES
 ('lectura','Lectura dudosa','#1d4ed8','#dbeafe','#1e40af','?','circulo',1,TRUE,TRUE,
  'La máquina no está segura de lo que leyó. Mira la foto y escribe lo que dice. No cuenta contra nadie.'),
 ('papel','No cuadra','#a16207','#fef3c7','#713f12','≠','triangulo',2,TRUE,TRUE,
  'Las lecturas coinciden, pero la cuenta del propio papel no sale. Mira la foto y di por qué: se leyó mal, o así lo escribió la granja.'),
 ('rango','Fuera de rango','#be185d','#fce7f3','#9d174d','↕','cuadro',3,FALSE,TRUE,
  'Cuadra, pero el valor no es posible o se sale de lo normal. Confírmalo con la foto. No detiene la firma.'),
 ('firma','No deja firmar','#7f1d1d','#fee2e2','#7f1d1d','','candado',0,FALSE,FALSE,
  'Lo que falta para poder firmar la hoja: lecturas dudosas y cuentas que no cuadran.'),
 ('patron','Patrón a revisar','#1f2937','#f1f5f9','#334155','','serie',4,FALSE,FALSE,
  'Algo que se repite en la serie aunque cada hoja cuadre. Sólo lo ve Dirección.'),
 ('catalogo','Del catálogo','#475569','#f1f5f9','#334155','▤','cuadro',5,FALSE,FALSE,
  'No es de esta hoja sino del catálogo (por ejemplo, la fecha de nacimiento de una parvada). Se atiende una vez en Catálogos, no en cada hoja.')
ON CONFLICT (clave) DO NOTHING;

ALTER TABLE app.regla_validacion ADD COLUMN IF NOT EXISTS origen text REFERENCES app.color_marca(clave);
COMMENT ON COLUMN app.regla_validacion.origen IS 'De dónde viene la marca y por tanto su color: lectura | papel | rango | patron | catalogo. PROPUESTO el 21-dic-2026, leído de la fórmula.';

UPDATE app.regla_validacion SET origen = CASE
         WHEN codigo IN ('R5','R4','V12')            THEN 'lectura'
         WHEN codigo IN ('V9','V10','V11','V13')     THEN 'rango'
         WHEN codigo = 'V8b'                         THEN 'catalogo'
         ELSE 'papel' END
 WHERE origen IS NULL;

COMMIT;

SELECT codigo, origen FROM app.regla_validacion ORDER BY orden;
SELECT clave, nombre, color, orden, detiene_firma FROM app.color_marca ORDER BY orden;
