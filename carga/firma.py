import psycopg
DSN = next(l.split("=",1)[1].strip() for l in open("/opt/avicola/.env",encoding="utf-8")
           if l.startswith("AVICOLA_DB_DSN="))
def log(m): print(m, flush=True)

SQL = [
("persona_id en la firma",
 "ALTER TABLE alze.validacion_control ADD COLUMN IF NOT EXISTS persona_id BIGINT REFERENCES app.persona"),

("quien captura es obligatorio",
 "COMMENT ON COLUMN alze.validacion_control.usuario_id IS "
 "'QUIEN LO CAPTURA. Usuario con sesion iniciada. Obligatorio: es el rastro tecnico'"),

("quien firma es el responsable",
 "COMMENT ON COLUMN alze.validacion_control.persona_id IS "
 "'QUIEN FIRMA como responsable. Por omision es la persona ligada al usuario que captura, "
 "pero puede ser otra del catalogo: quien opera el sistema no siempre es quien responde por el dato'"),

("texto libre queda como respaldo historico",
 "COMMENT ON COLUMN alze.validacion_control.validado_por IS "
 "'Respaldo textual. Conserva el nombre aunque la persona o el usuario se borren'"),

("indice para consultar por persona",
 "CREATE INDEX IF NOT EXISTS ix_val_control_persona ON alze.validacion_control (persona_id)"),
]

with psycopg.connect(DSN, autocommit=True) as cx:
    log("1. Esquema de la firma")
    for desc, sql in SQL:
        try:
            cx.execute(sql); log(f"   ok  {desc}")
        except Exception as e:
            log(f"   !   {desc}: {str(e).splitlines()[0][:110]}")

    log("\n2. Vista de trazabilidad de firmas")
    cx.execute("""
    CREATE OR REPLACE VIEW alze.v_firma AS
    SELECT vc.validacion_control_id,
           vc.reporte_id, r.unidad_id, r.fecha AS fecha_reporte,
           vc.resultado, vc.validado_en, vc.campos_corregidos, vc.observaciones,
           u.usuario        AS capturo_usuario,
           u.nombre         AS capturo_nombre,
           p.nombre         AS firma_persona,
           p.tipo           AS firma_tipo,
           COALESCE(p.nombre, u.nombre, vc.validado_por) AS responsable,
           (vc.persona_id IS NOT NULL AND up.persona_id IS DISTINCT FROM vc.persona_id)
                            AS firma_delegada
    FROM alze.validacion_control vc
    JOIN alze.reporte r   ON r.reporte_id = vc.reporte_id
    LEFT JOIN app.usuario u  ON u.usuario_id = vc.usuario_id
    LEFT JOIN app.usuario up ON up.usuario_id = vc.usuario_id
    LEFT JOIN app.persona p  ON p.persona_id = vc.persona_id;
    """)
    cx.execute("COMMENT ON VIEW alze.v_firma IS "
               "'Doble rastro: quien capturo la validacion en el sistema y quien firma como "
               "responsable. firma_delegada = TRUE cuando no son la misma persona'")
    log("   ok  alze.v_firma")

    log("\n3. Estado")
    cols = cx.execute("""SELECT column_name, is_nullable FROM information_schema.columns
                         WHERE table_schema='alze' AND table_name='validacion_control'
                         ORDER BY ordinal_position""").fetchall()
    for c, n in cols:
        log(f"   {c:22s} {'opcional' if n=='YES' else 'obligatorio'}")
    log(f"\n   personas en catalogo: {cx.execute('SELECT count(*) FROM app.persona').fetchone()[0]}")
    log(f"   usuarios ligados a persona: {cx.execute('SELECT count(*) FROM app.usuario WHERE persona_id IS NOT NULL').fetchone()[0]}")
