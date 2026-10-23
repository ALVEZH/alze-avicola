-- ===================================================================
-- C5 · Flujo diario: cotejar foto por foto y cerrar el día
--
-- Son dos actos distintos y por eso son dos marcas distintas:
--   COTEJAR  una persona comparó la interpretación contra la foto y
--            corrigió lo que hacía falta. Todavía no firma nada.
--   CERRAR   con todo el día cotejado, se firma de una vez y los datos
--            del día dejan de ser provisionales.
-- Juntarlos obligaría a firmar foto por foto sin ver el día completo,
-- que es justo cuando se notan los faltantes.
-- ===================================================================
ALTER TABLE alze.reporte ADD COLUMN IF NOT EXISTS cotejado_en  TIMESTAMPTZ;
ALTER TABLE alze.reporte ADD COLUMN IF NOT EXISTS cotejado_por TEXT;
ALTER TABLE alze.reporte ADD COLUMN IF NOT EXISTS cotejo_nota  TEXT;

COMMENT ON COLUMN alze.reporte.cotejado_en IS
 'Cuando una persona comparo la interpretacion contra la foto. NO es la firma: la firma es el cierre del dia';

CREATE TABLE IF NOT EXISTS alze.cierre_dia (
    fecha        DATE PRIMARY KEY,
    cerrado_en   TIMESTAMPTZ NOT NULL DEFAULT now(),
    usuario_id   BIGINT REFERENCES app.usuario,
    usuario_txt  TEXT NOT NULL,
    persona_id   BIGINT REFERENCES app.persona,
    reportes     INTEGER NOT NULL DEFAULT 0,
    nota         TEXT
);
COMMENT ON TABLE alze.cierre_dia IS
 'La firma del dia completo, con doble rastro: el usuario que la captura y la persona que responde por el dato';

-- Avance de cada día: cuántas fotos llegaron, cuántas se leyeron, cuántas
-- se cotejaron y si el día ya está firmado.
CREATE OR REPLACE VIEW alze.v_dia AS
WITH reportes AS (
    SELECT r.fecha,
           count(*)                                              AS reportes,
           count(*) FILTER (WHERE r.cotejado_en IS NOT NULL)     AS cotejados,
           count(*) FILTER (WHERE r.estado = 'validado')         AS validados
    FROM alze.reporte r GROUP BY r.fecha
), fotos AS (
    SELECT COALESCE(i.fecha_detectada, i.recibida_en::date)      AS fecha,
           count(*)                                              AS fotos,
           count(*) FILTER (WHERE i.estado = 'recibida')          AS sin_leer,
           count(*) FILTER (WHERE i.estado = 'ilegible')          AS ilegibles
    FROM alze.imagen i
    WHERE i.estado <> 'descartada'
    GROUP BY 1
), dudas AS (
    SELECT r.fecha, count(*) AS celdas_en_duda
    FROM alze.validacion v
    JOIN alze.reporte r ON r.reporte_id = v.reporte_id
    WHERE NOT v.resuelta AND v.nivel IN ('warn', 'error')
    GROUP BY r.fecha
)
SELECT d.fecha,
       COALESCE(rp.reportes, 0)       AS reportes,
       COALESCE(rp.cotejados, 0)      AS cotejados,
       COALESCE(rp.validados, 0)      AS validados,
       COALESCE(f.fotos, 0)           AS fotos,
       COALESCE(f.sin_leer, 0)        AS sin_leer,
       COALESCE(f.ilegibles, 0)       AS ilegibles,
       COALESCE(du.celdas_en_duda, 0) AS celdas_en_duda,
       c.cerrado_en, c.usuario_txt AS cerrado_por, c.persona_id,
       (c.fecha IS NOT NULL)          AS cerrado
FROM (SELECT fecha FROM reportes UNION SELECT fecha FROM fotos) d
LEFT JOIN reportes rp     ON rp.fecha = d.fecha
LEFT JOIN fotos f         ON f.fecha  = d.fecha
LEFT JOIN dudas du        ON du.fecha = d.fecha
LEFT JOIN alze.cierre_dia c ON c.fecha = d.fecha;

COMMENT ON VIEW alze.v_dia IS
 'Avance del dia: fotos que llegaron, cuantas faltan por leer, cuantas se cotejaron y si el dia ya se firmo';

-- El universo plano para las tablas dinámicas: un renglón por parvada y día.
CREATE OR REPLACE VIEW alze.v_universo AS
SELECT
    e.fecha,
    to_char(e.fecha, 'IYYY-"S"IW')            AS semana_iso,
    to_char(e.fecha, 'YYYY-MM')               AS mes,
    c.unidad_id,
    un.nombre                                  AS unidad,
    c.caseta_id,
    p.etiqueta_reporte                         AS parvada,
    p.raza,
    ra.color_huevo,
    e.edad_semanas,
    r.encargado,
    r.reporte_id,
    r.estado                                   AS estado_reporte,
    e.estado                                   AS estado_dato,
    (e.estado = 'validado')                    AS firmado,
    e.ex_inicial, e.entradas, e.mortalidad, e.salidas, e.ex_final,
    e.pct_mortalidad,
    f.bueno_piezas, f.b1_piezas, f.extra_piezas,
    f.roto1_piezas, f.roto2_piezas, f.manchado_piezas,
    f.fragil1_piezas, f.fragil2_piezas, f.yema_piezas,
    COALESCE(f.bueno_piezas,0) + COALESCE(f.b1_piezas,0) + COALESCE(f.extra_piezas,0)
                                               AS primera_piezas,
    COALESCE(f.roto1_piezas,0) + COALESCE(f.roto2_piezas,0) + COALESCE(f.manchado_piezas,0)
      + COALESCE(f.fragil1_piezas,0) + COALESCE(f.fragil2_piezas,0) + COALESCE(f.yema_piezas,0)
                                               AS segunda_piezas,
    f.piezas_total,
    f.piezas_total - (COALESCE(f.bueno_piezas,0) + COALESCE(f.b1_piezas,0)
      + COALESCE(f.extra_piezas,0) + COALESCE(f.roto1_piezas,0) + COALESCE(f.roto2_piezas,0)
      + COALESCE(f.manchado_piezas,0) + COALESCE(f.fragil1_piezas,0)
      + COALESCE(f.fragil2_piezas,0) + COALESCE(f.yema_piezas,0))
                                               AS sin_desglosar_piezas,
    f.pct_prod_calculado,
    s.pct_postura                              AS estandar_pct_postura,
    al.consumo_kg                              AS alimento_kg
FROM alze.fact_existencia e
JOIN alze.parvada p      ON p.parvada_id = e.parvada_id
JOIN alze.dim_caseta c   ON c.caseta_id  = p.caseta_id
JOIN alze.dim_unidad un  ON un.unidad_id = c.unidad_id
LEFT JOIN alze.dim_raza ra ON ra.raza    = p.raza
JOIN alze.reporte r      ON r.reporte_id = e.reporte_id
LEFT JOIN alze.fact_produccion f
       ON f.fecha = e.fecha AND f.parvada_id = e.parvada_id AND f.vigente
LEFT JOIN alze.estandar s ON s.raza = p.raza AND s.semana = e.edad_semanas
LEFT JOIN alze.fact_alimento_caseta al
       ON al.fecha = e.fecha AND al.caseta_id = c.caseta_id AND al.vigente
WHERE e.vigente;

COMMENT ON VIEW alze.v_universo IS
 'Un renglon por parvada y dia, con todas las dimensiones y medidas. Es lo que alimenta las tablas dinamicas y lo que se descarga como universo de datos';

INSERT INTO app.configuracion
  (clave,grupo,etiqueta,descripcion,valor,valor_default,tipo,nivel_edicion,requerido,orden)
VALUES
 ('flujo.exigir_cotejo','Captura','Exigir cotejo antes de cerrar el día',
  'Si está encendido, el día no se puede firmar mientras quede una foto sin cotejar. Apagarlo permite firmar a medias, que es justo lo que hace que se cuelen errores',
  NULL,'true','booleano','root',FALSE,10)
ON CONFLICT (clave) DO NOTHING;
