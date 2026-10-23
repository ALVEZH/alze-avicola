# Modelo de datos

> Generado desde la base.

Dos esquemas, separados a propósito: **`alze`** es el negocio —lo que pasa en las granjas— y **`app`** es la aplicación —usuarios, configuración, tareas—. Un cambio en cómo opera el sistema no debería poder tocar los datos de producción.

## Esquema `alze`

29 tablas y 12 vistas.

### `alze.v_calidad_foto` (vista)

> Una fila por foto con su calidad tecnica y su calidad de lectura. Los umbrales NO viven aqui: son configuracion, y se aplican al mostrar

| Columna | Tipo | | Nota |
|---|---|---|---|
| `imagen_id` | bigint |  |  |
| `recibida_en` | timestamp with time zone |  |  |
| `origen` | text |  |  |
| `remitente` | text |  |  |
| `recibida_por` | text |  |  |
| `bytes` | integer |  |  |
| `ancho` | integer |  |  |
| `alto` | integer |  |  |
| `megapixeles` | numeric |  |  |
| `nitidez` | numeric(8,2) |  |  |
| `estado` | text |  |  |
| `nota` | text |  |  |
| `reporte_id` | text |  |  |
| `unidad_id` | text |  |  |
| `encargado` | text |  |  |
| `fecha` | date |  |  |
| `discrepancias` | integer |  |  |
| `leida_en` | timestamp with time zone |  |  |
| `resultado` | text |  |  |

### `alze.v_cobertura_dia` (vista)

> Cuantas unidades reportaron y de esas cuantas quedaron firmadas. Son dos numeros distintos: capturar no es validar

| Columna | Tipo | | Nota |
|---|---|---|---|
| `fecha` | date |  |  |
| `unidades_activas` | bigint |  |  |
| `unidades_con_reporte` | bigint |  |  |
| `unidades_validadas` | bigint |  |  |

### `alze.v_cobertura_diaria` (vista)

| Columna | Tipo | | Nota |
|---|---|---|---|
| `fecha` | date |  |  |
| `unidades_reportaron` | bigint |  |  |
| `unidades_activas` | bigint |  |  |
| `pct_cobertura` | numeric |  |  |

### `alze.v_cobertura_validacion` (vista)

| Columna | Tipo | | Nota |
|---|---|---|---|
| `fecha` | date |  |  |
| `validados` | bigint |  |  |
| `provisionales` | bigint |  |  |
| `devueltos` | bigint |  |  |
| `pct_validado` | numeric |  |  |

### `alze.v_criterio_b1` (vista)

> La frontera B1/manchado la juzga el encargado. Una desviacion grande vs su historico indica criterio distinto, no produccion distinta

| Columna | Tipo | | Nota |
|---|---|---|---|
| `encargado_id` | text |  |  |
| `unidad_id` | text |  |  |
| `mes` | timestamp with time zone |  |  |
| `b1` | bigint |  |  |
| `manchado` | bigint |  |  |
| `pct_b1` | numeric |  |  |

### `alze.v_dia` (vista)

> Avance del dia: fotos que llegaron, cuantas faltan por leer, cuantas se cotejaron y si el dia ya se firmo

| Columna | Tipo | | Nota |
|---|---|---|---|
| `fecha` | date |  |  |
| `reportes` | bigint |  |  |
| `cotejados` | bigint |  |  |
| `validados` | bigint |  |  |
| `fotos` | bigint |  |  |
| `sin_leer` | bigint |  |  |
| `ilegibles` | bigint |  |  |
| `celdas_en_duda` | bigint |  |  |
| `cerrado_en` | timestamp with time zone |  |  |
| `cerrado_por` | text |  |  |
| `persona_id` | bigint |  |  |
| `cerrado` | boolean |  |  |

### `alze.v_firma` (vista)

> Doble rastro: quien capturo la validacion en el sistema y quien firma como responsable. firma_delegada = TRUE cuando no son la misma persona

| Columna | Tipo | | Nota |
|---|---|---|---|
| `validacion_control_id` | bigint |  |  |
| `reporte_id` | text |  |  |
| `unidad_id` | text |  |  |
| `fecha_reporte` | date |  |  |
| `resultado` | text |  |  |
| `validado_en` | timestamp with time zone |  |  |
| `campos_corregidos` | smallint |  |  |
| `observaciones` | text |  |  |
| `capturo_usuario` | text |  |  |
| `capturo_nombre` | text |  |  |
| `firma_persona` | text |  |  |
| `firma_tipo` | text |  |  |
| `responsable` | text |  |  |
| `firma_delegada` | boolean |  |  |

### `alze.v_parvada_dia` (vista)

| Columna | Tipo | | Nota |
|---|---|---|---|
| `fecha` | date |  |  |
| `parvada_id` | text |  |  |
| `unidad_id` | text |  |  |
| `caseta_id` | text |  |  |
| `etiqueta_reporte` | text |  |  |
| `raza` | text |  |  |
| `color_huevo` | text |  |  |
| `edad_semanas` | smallint |  |  |
| `edad_dia` | smallint |  |  |
| `ex_inicial` | integer |  |  |
| `mortalidad` | integer |  |  |
| `ex_final` | integer |  |  |
| `pct_mortalidad` | numeric(9,4) |  |  |
| `bueno_piezas` | integer |  |  |
| `b1_piezas` | integer |  |  |
| `extra_piezas` | integer |  |  |
| `primera_piezas` | integer |  |  |
| `segunda_piezas` | integer |  |  |
| `piezas_total` | integer |  |  |
| `pct_prod_calculado` | numeric(5,2) |  |  |
| `estado_dato` | alze.estado_dato |  |  |
| `estado_reporte` | text |  |  |
| `estandar_pct_postura` | numeric(5,2) |  |  |
| `pct_cumplimiento` | numeric |  |  |
| `semaforo` | text |  |  |

### `alze.v_parvada_dia_oficial` (vista)

| Columna | Tipo | | Nota |
|---|---|---|---|
| `fecha` | date |  |  |
| `parvada_id` | text |  |  |
| `unidad_id` | text |  |  |
| `caseta_id` | text |  |  |
| `etiqueta_reporte` | text |  |  |
| `raza` | text |  |  |
| `color_huevo` | text |  |  |
| `edad_semanas` | smallint |  |  |
| `edad_dia` | smallint |  |  |
| `ex_inicial` | integer |  |  |
| `mortalidad` | integer |  |  |
| `ex_final` | integer |  |  |
| `pct_mortalidad` | numeric(9,4) |  |  |
| `bueno_piezas` | integer |  |  |
| `b1_piezas` | integer |  |  |
| `extra_piezas` | integer |  |  |
| `primera_piezas` | integer |  |  |
| `segunda_piezas` | integer |  |  |
| `piezas_total` | integer |  |  |
| `pct_prod_calculado` | numeric(5,2) |  |  |
| `estado_dato` | alze.estado_dato |  |  |
| `estado_reporte` | text |  |  |
| `estandar_pct_postura` | numeric(5,2) |  |  |
| `pct_cumplimiento` | numeric |  |  |
| `semaforo` | text |  |  |

### `alze.v_parvada_vigente` (vista)

| Columna | Tipo | | Nota |
|---|---|---|---|
| `parvada_id` | text |  |  |
| `unidad_id` | text |  |  |
| `caseta_id` | text |  |  |
| `etiqueta_reporte` | text |  |  |
| `raza` | text |  |  |
| `color_huevo` | text |  |  |
| `fecha_ingreso` | date |  |  |
| `fecha_fin` | date |  |  |

### `alze.v_pendiente_validacion` (vista)

> Lo que Control de Produccion tiene en cola. Ordenado por errores abiertos: primero lo que mas riesgo tiene

| Columna | Tipo | | Nota |
|---|---|---|---|
| `reporte_id` | text |  |  |
| `unidad_id` | text |  |  |
| `fecha` | date |  |  |
| `estado` | text |  |  |
| `encargado_id` | text |  |  |
| `procesado_en` | timestamp with time zone |  |  |
| `enviado_validacion_en` | timestamp with time zone |  |  |
| `errores_abiertos` | bigint |  |  |
| `avisos_abiertos` | bigint |  |  |
| `dias_sin_validar` | integer |  |  |

### `alze.v_universo` (vista)

> Un renglon por parvada y dia, con todas las dimensiones y medidas. Es lo que alimenta las tablas dinamicas y lo que se descarga como universo de datos

| Columna | Tipo | | Nota |
|---|---|---|---|
| `fecha` | date |  |  |
| `semana_iso` | text |  |  |
| `mes` | text |  |  |
| `unidad_id` | text |  |  |
| `unidad` | text |  |  |
| `caseta_id` | text |  |  |
| `parvada` | text |  |  |
| `raza` | text |  |  |
| `color_huevo` | text |  |  |
| `edad_semanas` | smallint |  |  |
| `encargado` | text |  |  |
| `reporte_id` | text |  |  |
| `estado_reporte` | text |  |  |
| `estado_dato` | alze.estado_dato |  |  |
| `firmado` | boolean |  |  |
| `ex_inicial` | integer |  |  |
| `entradas` | integer |  |  |
| `mortalidad` | integer |  |  |
| `salidas` | integer |  |  |
| `ex_final` | integer |  |  |
| `pct_mortalidad` | numeric(9,4) |  |  |
| `bueno_piezas` | integer |  |  |
| `b1_piezas` | integer |  |  |
| `extra_piezas` | integer |  |  |
| `roto1_piezas` | integer |  |  |
| `roto2_piezas` | integer |  |  |
| `manchado_piezas` | integer |  |  |
| `fragil1_piezas` | integer |  |  |
| `fragil2_piezas` | integer |  |  |
| `yema_piezas` | integer |  |  |
| `primera_piezas` | integer |  |  |
| `segunda_piezas` | integer |  |  |
| `piezas_total` | integer |  |  |
| `sin_desglosar_piezas` | integer |  |  |
| `pct_prod_calculado` | numeric(5,2) |  |  |
| `estandar_pct_postura` | numeric(5,2) |  |  |
| `alimento_kg` | numeric(10,2) |  |  |

### `alze.caseta_silo` (tabla)

> Mapa muchos-a-uno con vigencia. PENDIENTE P-16: sin este mapa el tipo de alimento por caseta no es derivable donde hay mas de un silo

| Columna | Tipo | | Nota |
|---|---|---|---|
| `caseta_id` | text | obligatoria |  |
| `silo_id` | text | obligatoria |  |
| `vigente_desde` | date | obligatoria |  |
| `vigente_hasta` | date |  |  |

### `alze.cierre_dia` (tabla)

> La firma del dia completo, con doble rastro: el usuario que la captura y la persona que responde por el dato

| Columna | Tipo | | Nota |
|---|---|---|---|
| `fecha` | date | obligatoria |  |
| `cerrado_en` | timestamp with time zone | obligatoria |  |
| `usuario_id` | bigint |  |  |
| `usuario_txt` | text | obligatoria |  |
| `persona_id` | bigint |  |  |
| `reportes` | integer | obligatoria |  |
| `nota` | text |  |  |

### `alze.clasificacion_peso` (tabla)

> El peso por caja es proxy del peso del huevo y decide el cambio de fase de alimentacion. El B1 de campo entra aqui como peso 24

| Columna | Tipo | | Nota |
|---|---|---|---|
| `recepcion_id` | bigint | obligatoria |  |
| `calidad` | text | obligatoria | En SEGUNDA (roto, fragil, yema, manchado) NO importa el color: es un solo producto |
| `escalon_peso` | text | obligatoria |  |
| `cajas` | integer | obligatoria |  |
| `kg_por_caja` | numeric(5,2) |  |  |

### `alze.correccion` (tabla)

> Nada se sobrescribe. La version vieja se conserva y aqui queda el rastro de quien corrige que — es la senal para arreglar la captura en campo

| Columna | Tipo | | Nota |
|---|---|---|---|
| `correccion_id` | bigint | obligatoria |  |
| `tabla` | text | obligatoria |  |
| `llave` | text | obligatoria |  |
| `campo` | text | obligatoria |  |
| `valor_anterior` | text |  |  |
| `valor_nuevo` | text |  |  |
| `motivo` | text | obligatoria |  |
| `origen` | text | obligatoria |  |
| `corregido_por` | text | obligatoria |  |
| `corregido_en` | timestamp with time zone | obligatoria |  |

### `alze.dim_caseta` (tabla)

| Columna | Tipo | | Nota |
|---|---|---|---|
| `caseta_id` | text | obligatoria |  |
| `unidad_id` | text | obligatoria |  |
| `caseta` | text | obligatoria | Caseta FISICA, sin decimal. El decimal (1.1) es de la parvada, no de la caseta |
| `capacidad_aves` | integer | obligatoria | La capacidad pertenece a la caseta fisica. Dos parvadas 1 y 1.1 COMPARTEN esta capacidad |

### `alze.dim_encargado` (tabla)

> Necesario para vigilar el criterio subjetivo B1 vs manchado por persona

| Columna | Tipo | | Nota |
|---|---|---|---|
| `encargado_id` | text | obligatoria |  |
| `nombre` | text | obligatoria |  |
| `unidad_id` | text |  |  |
| `activo` | boolean | obligatoria |  |

### `alze.dim_envase` (tabla)

| Columna | Tipo | | Nota |
|---|---|---|---|
| `tipo_envase` | text | obligatoria |  |
| `nombre` | text | obligatoria |  |
| `rinde_cajas` | numeric(6,2) |  | Cuadre vs produccion: caja=1, paquete de cono=10, cinta=85 |
| `notas` | text |  |  |

### `alze.dim_raza` (tabla)

| Columna | Tipo | | Nota |
|---|---|---|---|
| `raza` | text | obligatoria |  |
| `nombre` | text | obligatoria |  |
| `color_huevo` | text | obligatoria | El color del huevo se DERIVA de aqui. Nunca se captura ni se almacena en los hechos |
| `sistema_guia` | text |  |  |
| `fuente_estandar` | text |  |  |
| `en_operacion` | boolean | obligatoria |  |
| `notas` | text |  |  |

### `alze.dim_silo` (tabla)

> El alimento pertenece al silo, no a la caseta ni a la seccion. Varias casetas comparten silo

| Columna | Tipo | | Nota |
|---|---|---|---|
| `silo_id` | text | obligatoria |  |
| `unidad_id` | text | obligatoria |  |
| `numero` | smallint | obligatoria |  |
| `capacidad_kg` | numeric(10,2) |  |  |

### `alze.dim_tipo_alimento` (tabla)

| Columna | Tipo | | Nota |
|---|---|---|---|
| `tipo_alimento` | text | obligatoria |  |
| `nombre` | text | obligatoria |  |
| `etapa` | text | obligatoria |  |
| `orden` | smallint | obligatoria |  |
| `alias_campo` | text |  | Como lo escribe el encargado en el papel: F1, F2, Fase 2, Booster. Separados por | |

### `alze.dim_unidad` (tabla)

> 13 unidades productivas: S01-S11 postura, CC y CA crianza/desarrollo

| Columna | Tipo | | Nota |
|---|---|---|---|
| `unidad_id` | text | obligatoria |  |
| `nombre` | text | obligatoria |  |
| `tipo` | text | obligatoria |  |
| `ubicacion` | text | obligatoria |  |
| `municipio` | text | obligatoria |  |
| `capacidad_aves` | integer | obligatoria |  |
| `activa` | boolean | obligatoria |  |

### `alze.estandar` (tabla)

> LLAVE (raza, semana). Llavear solo por semana es error de diseno: no admite las tres geneticas

| Columna | Tipo | | Nota |
|---|---|---|---|
| `raza` | text | obligatoria |  |
| `semana` | smallint | obligatoria |  |
| `pct_postura` | numeric(5,2) |  |  |
| `pct_postura_min` | numeric(5,2) |  |  |
| `pct_postura_max` | numeric(5,2) |  |  |
| `peso_huevo_g` | numeric(5,2) |  |  |
| `consumo_g_ave_dia` | numeric(5,1) |  |  |
| `conversion_kg_kg` | numeric(5,3) |  |  |
| `viabilidad_pct` | numeric(5,2) |  |  |
| `peso_corporal_g` | integer |  |  |
| `fuente` | text |  |  |

### `alze.fact_alimento_caseta` (tabla)

> Grano CASETA FISICA, no parvada: el alimento entra a la caseta. silo_id queda NULL hasta resolver P-16

| Columna | Tipo | | Nota |
|---|---|---|---|
| `fecha` | date | obligatoria |  |
| `caseta_id` | text | obligatoria |  |
| `version` | smallint | obligatoria |  |
| `vigente` | boolean | obligatoria |  |
| `estado` | alze.estado_dato |  |  |
| `reporte_id` | text | obligatoria |  |
| `silo_id` | text |  |  |
| `consumo_kg` | numeric(10,2) |  |  |

### `alze.fact_alimento_silo` (tabla)

| Columna | Tipo | | Nota |
|---|---|---|---|
| `fecha` | date | obligatoria |  |
| `silo_id` | text | obligatoria |  |
| `version` | smallint | obligatoria |  |
| `vigente` | boolean | obligatoria |  |
| `estado` | alze.estado_dato |  |  |
| `reporte_id` | text | obligatoria |  |
| `tipo_alimento` | text |  |  |
| `ex_inicial_kg` | numeric(10,2) |  |  |
| `entrada_kg` | numeric(10,2) |  |  |
| `consumo_kg` | numeric(10,2) |  |  |
| `ex_final_kg` | numeric(10,2) |  |  |
| `tinta` | text |  |  |

### `alze.fact_envases` (tabla)

> NUMERIC y no INTEGER: los envases se registran en fracciones (2 1/4)

| Columna | Tipo | | Nota |
|---|---|---|---|
| `fecha` | date | obligatoria |  |
| `unidad_id` | text | obligatoria |  |
| `tipo_envase` | text | obligatoria |  |
| `version` | smallint | obligatoria |  |
| `vigente` | boolean | obligatoria |  |
| `estado` | alze.estado_dato |  |  |
| `reporte_id` | text | obligatoria |  |
| `ex_inicial` | numeric(8,3) |  |  |
| `recibido` | numeric(8,3) |  |  |
| `consumo` | numeric(8,3) |  |  |
| `ex_final` | numeric(8,3) |  |  |

### `alze.fact_existencia` (tabla)

| Columna | Tipo | | Nota |
|---|---|---|---|
| `fecha` | date | obligatoria |  |
| `parvada_id` | text | obligatoria |  |
| `version` | smallint | obligatoria |  |
| `vigente` | boolean | obligatoria |  |
| `estado` | alze.estado_dato |  |  |
| `reporte_id` | text | obligatoria |  |
| `edad_semanas` | smallint |  | La edad viene como semana.dia (76.6 = semana 76 dia 6). Guardarla como FLOAT es un dato corrupto que se ve valido |
| `edad_dia` | smallint |  |  |
| `edad_dias_total` | integer |  |  |
| `ex_inicial` | integer |  |  |
| `entradas` | integer | obligatoria |  |
| `mortalidad` | integer |  |  |
| `salidas` | integer | obligatoria |  |
| `ex_final` | integer |  |  |
| `pct_mortalidad` | numeric(9,4) |  | NUMERIC(9,4): el 100% es un valor real posible y una transcripcion mala puede dar mas. Se guarda y V10 lo marca, en vez de tronar la carga |

### `alze.fact_produccion` (tabla)

> Todo en PIEZAS. La caja es de 360 EXCEPTO extra que es de 240 — guardar cajas invita a multiplicar todo por 360

| Columna | Tipo | | Nota |
|---|---|---|---|
| `fecha` | date | obligatoria |  |
| `parvada_id` | text | obligatoria |  |
| `version` | smallint | obligatoria |  |
| `vigente` | boolean | obligatoria |  |
| `estado` | alze.estado_dato |  |  |
| `reporte_id` | text | obligatoria |  |
| `bueno_piezas` | integer |  | Huevo bueno de primera. El color sale de la raza de la parvada, no de aqui |
| `b1_piezas` | integer |  | PRIMERA CALIDAD con imperfecciones leves. En bodega entra como peso 24. NUNCA sumar a segunda |
| `extra_piezas` | integer |  |  |
| `roto1_piezas` | integer |  |  |
| `roto2_piezas` | integer |  | Roto1 y Roto2 son GRADOS DE SEVERIDAD distintos, no turnos. Nunca sumarlos entre si |
| `manchado_piezas` | integer |  |  |
| `fragil1_piezas` | integer |  |  |
| `fragil2_piezas` | integer |  |  |
| `yema_piezas` | integer |  |  |
| `piezas_total` | integer |  |  |
| `pct_prod_declarado` | numeric(5,2) |  |  |
| `pct_prod_calculado` | numeric(5,2) |  |  |

### `alze.imagen` (tabla)

> Toda foto que entra, venga del grupo o cargada a mano. El archivo original nunca se modifica: es el respaldo de cualquier cifra que despues aparezca en un reporte

| Columna | Tipo | | Nota |
|---|---|---|---|
| `imagen_id` | bigint | obligatoria |  |
| `huella` | text | obligatoria | SHA-256 del archivo. Es lo que evita procesar dos veces la misma foto reenviada |
| `nombre_origen` | text | obligatoria |  |
| `ruta` | text | obligatoria |  |
| `bytes` | integer | obligatoria |  |
| `origen` | text | obligatoria |  |
| `remitente` | text |  |  |
| `grupo_jid` | text |  |  |
| `mensaje_id` | text |  |  |
| `recibida_en` | timestamp with time zone | obligatoria |  |
| `recibida_por` | text |  |  |
| `estado` | text | obligatoria | recibida = guardada, falta identificar seccion y fecha (eso lo hace B5) |
| `unidad_id` | text |  |  |
| `fecha_detectada` | date |  |  |
| `reporte_id` | text |  |  |
| `confianza` | numeric(5,2) |  |  |
| `nota` | text |  |  |
| `ancho` | integer |  |  |
| `alto` | integer |  |  |
| `nitidez` | numeric(8,2) |  | Desviacion estandar del realce de bordes. Una foto movida o desenfocada da un numero bajo. Se mide al recibirla, sin costo |

### `alze.incidencia` (tabla)

> Es lo que convierte un reporte en una decision. Sin esto la causa de una baja o una mejora nunca es demostrable

| Columna | Tipo | | Nota |
|---|---|---|---|
| `incidencia_id` | bigint | obligatoria |  |
| `fecha_inicio` | date | obligatoria |  |
| `fecha_fin` | date |  |  |
| `unidad_id` | text |  |  |
| `caseta_id` | text |  |  |
| `parvada_id` | text |  |  |
| `tipo` | text | obligatoria |  |
| `descripcion` | text | obligatoria |  |
| `severidad` | text |  |  |
| `fuente` | text |  |  |
| `registrado_en` | timestamp with time zone | obligatoria |  |

### `alze.interpretacion` (tabla)

> Una fila por cada vez que se mandó una foto al modelo. Guarda costo, tiempo y en qué celdas no coincidieron las dos lecturas

| Columna | Tipo | | Nota |
|---|---|---|---|
| `interpretacion_id` | bigint | obligatoria |  |
| `imagen_id` | bigint |  |  |
| `reporte_id` | text |  |  |
| `corrida_en` | timestamp with time zone | obligatoria |  |
| `modelo` | text |  |  |
| `lecturas` | smallint | obligatoria | 2 = doble lectura independiente. Donde las dos no coinciden el valor se deja en null y se marca: nunca se escoge la mas probable |
| `tokens_entrada` | integer | obligatoria |  |
| `tokens_salida` | integer | obligatoria |  |
| `costo_usd` | numeric(10,4) |  |  |
| `segundos` | numeric(8,2) |  |  |
| `discrepancias` | integer | obligatoria | Celdas en las que las dos lecturas difirieron. Es el indicador de que tan legible estaba la foto |
| `disparada_por` | text |  |  |
| `detalle` | jsonb |  |  |

### `alze.parvada` (tabla)

| Columna | Tipo | | Nota |
|---|---|---|---|
| `parvada_id` | text | obligatoria | Formato legible: S03-C1-20250401 (unidad-caseta-fecha_ingreso) |
| `caseta_id` | text | obligatoria |  |
| `etiqueta_reporte` | text | obligatoria | Como aparece en el papel: 1 o 1.1. Es la llave de resolucion desde el reporte |
| `raza` | text |  | NULL = sin_referencia. Nunca se asume la raza mayoritaria (regla D8) |
| `fecha_nacimiento` | date |  |  |
| `fecha_ingreso` | date |  | NULL permitido a proposito: P-01b abierto. Un null explicito vale mas que una fecha inventada |
| `aves_alojadas` | integer |  |  |
| `edad_ingreso_sem` | smallint |  |  |
| `fecha_salida` | date |  |  |
| `motivo_salida` | text |  |  |
| `estado` | text | obligatoria |  |
| `parvada_origen_id` | text |  | Si nacio de una division o fusion de casetas con decimal |
| `edad_ref` | text |  |  |
| `fecha_edad_ref` | date |  |  |
| `aves_existencia_ref` | integer |  |  |
| `origen` | text |  |  |
| `estado_dato` | text |  |  |
| `observaciones` | text |  |  |

### `alze.raw_alimento` (tabla)

| Columna | Tipo | | Nota |
|---|---|---|---|
| `reporte_id` | text | obligatoria |  |
| `fila` | smallint | obligatoria |  |
| `etiqueta_caseta` | text |  |  |
| `ex_inicial` | text |  |  |
| `entrada` | text |  |  |
| `consumo` | text |  |  |
| `ex_final` | text |  |  |
| `tipo_alimento` | text |  |  |
| `tinta` | text |  | Un renglon en rojo con balance propio y cero aves es un SILO, no una caseta. No es error |
| `es_silo` | text |  |  |

### `alze.raw_envases` (tabla)

> Se registran en fracciones: 2 1/4, 2 1/2, 1/3. Literal

| Columna | Tipo | | Nota |
|---|---|---|---|
| `reporte_id` | text | obligatoria |  |
| `fila` | smallint | obligatoria |  |
| `etiqueta_envase` | text |  |  |
| `ex_inicial` | text |  |  |
| `recibido` | text |  |  |
| `consumo` | text |  |  |
| `ex_final` | text |  |  |

### `alze.raw_existencia` (tabla)

| Columna | Tipo | | Nota |
|---|---|---|---|
| `reporte_id` | text | obligatoria |  |
| `fila` | smallint | obligatoria |  |
| `etiqueta_caseta` | text |  |  |
| `edad` | text |  | Literal "76.6". Es semana.dia, NO decimal. Se separa en la capa limpia |
| `ex_inicial` | text |  |  |
| `entradas` | text |  |  |
| `mortalidad` | text |  |  |
| `salidas` | text |  |  |
| `ex_final` | text |  |  |
| `pct_mor` | text |  |  |

### `alze.raw_produccion` (tabla)

> Literal. La notacion a+b se guarda como texto "3+67", sin normalizar

| Columna | Tipo | | Nota |
|---|---|---|---|
| `reporte_id` | text | obligatoria |  |
| `fila` | smallint | obligatoria |  |
| `etiqueta_caseta` | text |  |  |
| `blanco_cajas` | text |  |  |
| `blanco_restos` | text |  |  |
| `roto1_cajas` | text |  |  |
| `roto1_restos` | text |  |  |
| `roto2_cajas` | text |  |  |
| `roto2_restos` | text |  |  |
| `manchado_cajas` | text |  |  |
| `manchado_restos` | text |  |  |
| `fragil1_cajas` | text |  |  |
| `fragil1_restos` | text |  |  |
| `fragil2_cajas` | text |  |  |
| `fragil2_restos` | text |  |  |
| `yema_cajas` | text |  |  |
| `yema_restos` | text |  |  |
| `b1_cajas` | text |  |  |
| `b1_restos` | text |  |  |
| `extra_cajas` | text |  |  |
| `extra_restos` | text |  |  |
| `total_cajas` | text |  |  |
| `total_restos` | text |  |  |
| `pct_prod` | text |  |  |

### `alze.recepcion_bodega` (tabla)

> Bodega recibe POR SECCION. Es la trazabilidad granja -> bodega

| Columna | Tipo | | Nota |
|---|---|---|---|
| `recepcion_id` | bigint | obligatoria |  |
| `fecha` | date | obligatoria |  |
| `unidad_id` | text | obligatoria |  |
| `reporte_id` | text |  |  |
| `chofer` | text |  |  |
| `cajas_recibidas` | integer |  |  |
| `observaciones` | text |  |  |

### `alze.reporte` (tabla)

| Columna | Tipo | | Nota |
|---|---|---|---|
| `reporte_id` | text | obligatoria | Formato canonico: 26-08-05-S03 |
| `unidad_id` | text | obligatoria |  |
| `fecha` | date | obligatoria |  |
| `version` | smallint | obligatoria |  |
| `archivo_origen` | text | obligatoria |  |
| `archivo_canonico` | text |  |  |
| `encargado_id` | text |  |  |
| `supervisor` | text |  |  |
| `chofer` | text |  |  |
| `observaciones` | text |  |  |
| `n_casetas_leidas` | smallint |  |  |
| `estado` | text | obligatoria | Un reporte solo llega a validado con una fila en validacion_control con resultado = aprobado |
| `motivo_rechazo` | text |  |  |
| `procesado_en` | timestamp with time zone | obligatoria |  |
| `procesado_por` | text | obligatoria |  |
| `enviado_validacion_en` | timestamp with time zone |  |  |
| `encargado` | text |  | Quien firma el reporte en la granja, leido del encabezado del papel. Es la llave para saber de quien vienen las fotos ilegibles |
| `cotejado_en` | timestamp with time zone |  | Cuando una persona comparo la interpretacion contra la foto. NO es la firma: la firma es el cierre del dia |
| `cotejado_por` | text |  |  |
| `cotejo_nota` | text |  |  |

### `alze.validacion` (tabla)

| Columna | Tipo | | Nota |
|---|---|---|---|
| `validacion_id` | bigint | obligatoria |  |
| `reporte_id` | text | obligatoria |  |
| `regla` | text | obligatoria | V1..V12 segun el skill alze-reporte-diario |
| `nivel` | text | obligatoria |  |
| `entidad` | text |  |  |
| `mensaje` | text | obligatoria |  |
| `valor_esperado` | text |  |  |
| `valor_hallado` | text |  |  |
| `resuelta` | boolean | obligatoria |  |
| `resuelta_en` | timestamp with time zone |  |  |
| `resuelta_por` | text |  |  |
| `nota_resolucion` | text |  |  |

### `alze.validacion_control` (tabla)

> Sin una fila aqui, los datos del reporte son PROVISIONALES. No se reportan a direccion como reales

| Columna | Tipo | | Nota |
|---|---|---|---|
| `validacion_control_id` | bigint | obligatoria |  |
| `reporte_id` | text | obligatoria |  |
| `resultado` | text | obligatoria |  |
| `validado_por` | text | obligatoria | Respaldo textual. Conserva el nombre aunque la persona o el usuario se borren |
| `validado_en` | timestamp with time zone | obligatoria |  |
| `observaciones` | text |  |  |
| `campos_corregidos` | smallint | obligatoria |  |
| `usuario_id` | bigint |  | QUIEN LO CAPTURA. Usuario con sesion iniciada. Obligatorio: es el rastro tecnico |
| `persona_id` | bigint |  | QUIEN FIRMA como responsable. Por omision es la persona ligada al usuario que captura, pero puede ser otra del catalogo: quien opera el sistema no siempre es quien responde por el dato |


## Esquema `app`

16 tablas y 2 vistas.

### `app.v_matriz_permisos` (vista)

| Columna | Tipo | | Nota |
|---|---|---|---|
| `modulo` | text |  |  |
| `accion` | text |  |  |
| `permiso` | text |  |  |
| `descripcion` | text |  |  |
| `root` | boolean |  |  |
| `operador` | boolean |  |  |
| `consulta` | boolean |  |  |

### `app.v_usuario_permiso` (vista)

| Columna | Tipo | | Nota |
|---|---|---|---|
| `usuario_id` | bigint |  |  |
| `usuario` | text |  |  |
| `nombre` | text |  |  |
| `activo` | boolean |  |  |
| `unidad_id` | text |  |  |
| `rol_id` | text |  |  |
| `rol` | text |  |  |
| `permiso` | text |  |  |

### `app.alerta` (tabla)

> Que se vigila y con que umbral. Nacen apagadas: encender una alerta es decidir a quien se le va a interrumpir el dia

| Columna | Tipo | | Nota |
|---|---|---|---|
| `alerta_id` | text | obligatoria |  |
| `nombre` | text | obligatoria |  |
| `descripcion` | text | obligatoria |  |
| `activa` | boolean | obligatoria |  |
| `umbral` | text |  |  |
| `destino` | text |  |  |
| `orden` | smallint | obligatoria |  |

### `app.alerta_enviada` (tabla)

| Columna | Tipo | | Nota |
|---|---|---|---|
| `envio_id` | bigint | obligatoria |  |
| `alerta_id` | text | obligatoria |  |
| `huella` | text | obligatoria | Identifica la CONDICION, no el envio: mientras la huella no cambie, no se vuelve a mandar |
| `momento` | timestamp with time zone | obligatoria |  |
| `destino` | text |  |  |
| `mensaje` | text | obligatoria |  |
| `simulada` | boolean | obligatoria | true = se evaluo y se redacto, pero no se mando a nadie. Sirve para probar sin molestar |
| `entregada` | boolean | obligatoria |  |
| `respuesta` | text |  |  |

### `app.auditoria` (tabla)

> usuario_txt conserva el nombre aunque el usuario se borre: la auditoria no puede perder el actor

| Columna | Tipo | | Nota |
|---|---|---|---|
| `auditoria_id` | bigint | obligatoria |  |
| `momento` | timestamp with time zone | obligatoria |  |
| `usuario_id` | bigint |  |  |
| `usuario_txt` | text |  |  |
| `accion` | text | obligatoria |  |
| `entidad` | text | obligatoria |  |
| `llave` | text |  |  |
| `antes` | jsonb |  |  |
| `despues` | jsonb |  |  |
| `ip` | text |  |  |
| `nota` | text |  |  |

### `app.bitacora` (tabla)

> Lo que fallo, visto desde la aplicacion. Existe para no tener que entrar por SSH a leer el journal cuando algo se rompe

| Columna | Tipo | | Nota |
|---|---|---|---|
| `entrada_id` | bigint | obligatoria |  |
| `momento` | timestamp with time zone | obligatoria |  |
| `nivel` | text | obligatoria |  |
| `origen` | text | obligatoria |  |
| `mensaje` | text | obligatoria |  |
| `ruta` | text |  |  |
| `usuario_txt` | text |  |  |
| `ip` | text |  |  |
| `detalle` | text |  | La traza tecnica. Se guarda recortada: lo que importa es la primera linea y donde reviento |

### `app.configuracion` (tabla)

| Columna | Tipo | | Nota |
|---|---|---|---|
| `clave` | text | obligatoria |  |
| `grupo` | text | obligatoria |  |
| `etiqueta` | text | obligatoria |  |
| `descripcion` | text |  |  |
| `valor` | text |  |  |
| `valor_default` | text |  |  |
| `tipo` | text | obligatoria | secreto = se muestra enmascarado en la interfaz y no se registra su valor en auditoria |
| `opciones` | text |  |  |
| `nivel_edicion` | text | obligatoria |  |
| `requerido` | boolean | obligatoria |  |
| `orden` | smallint | obligatoria |  |
| `actualizado_en` | timestamp with time zone |  |  |
| `actualizado_por` | bigint |  |  |

### `app.importacion` (tabla)

| Columna | Tipo | | Nota |
|---|---|---|---|
| `importacion_id` | bigint | obligatoria |  |
| `tabla` | text | obligatoria |  |
| `archivo` | text | obligatoria |  |
| `filas_leidas` | integer | obligatoria |  |
| `filas_insertadas` | integer | obligatoria |  |
| `filas_actualizadas` | integer | obligatoria |  |
| `filas_rechazadas` | integer | obligatoria |  |
| `detalle_rechazos` | jsonb |  |  |
| `modo` | text | obligatoria | simulacion = se valida y se reporta sin escribir. Toda importacion debe poder probarse antes de aplicarse |
| `usuario_id` | bigint |  |  |
| `momento` | timestamp with time zone | obligatoria |  |
| `datos` | jsonb |  | Renglones de la simulacion, para poder aplicarlos sin volver a subir el archivo |

### `app.laboratorio` (tabla)

> Bitacora de los ensayos del laboratorio. "en_seco" quiere decir que el paso NO escribio en la base; "simulado" que la lectura vino de un cliente de demostracion y por tanto no se puede guardar

| Columna | Tipo | | Nota |
|---|---|---|---|
| `ensayo_id` | bigint | obligatoria |  |
| `imagen_id` | bigint |  |  |
| `paso` | text | obligatoria |  |
| `corrida_en` | timestamp with time zone | obligatoria |  |
| `usuario_txt` | text | obligatoria |  |
| `en_seco` | boolean | obligatoria |  |
| `simulado` | boolean | obligatoria | Una lectura simulada sirve para recorrer el flujo sin gastar, pero NUNCA se puede guardar: seria meter datos inventados en la base |
| `segundos` | numeric(8,2) |  |  |
| `costo_usd` | numeric(10,4) |  |  |
| `resumen` | text |  |  |
| `salida` | jsonb |  |  |

### `app.permiso` (tabla)

> Catalogo cerrado. Se agrega con migracion, nunca desde la interfaz: un permiso sin codigo que lo verifique es una mentira

| Columna | Tipo | | Nota |
|---|---|---|---|
| `permiso` | text | obligatoria |  |
| `modulo` | text | obligatoria |  |
| `accion` | text | obligatoria |  |
| `descripcion` | text | obligatoria |  |
| `sensible` | boolean | obligatoria |  |
| `orden` | smallint | obligatoria |  |

### `app.persona` (tabla)

> Personas que aparecen en el papel aunque nunca entren al sistema: encargado, supervisor, chofer. Un usuario puede ligarse a una persona, pero no toda persona es usuario

| Columna | Tipo | | Nota |
|---|---|---|---|
| `persona_id` | bigint | obligatoria |  |
| `nombre` | text | obligatoria |  |
| `tipo` | text | obligatoria |  |
| `unidad_id` | text |  |  |
| `telefono` | text |  |  |
| `notas` | text |  |  |
| `activa` | boolean | obligatoria |  |
| `creada_en` | timestamp with time zone | obligatoria |  |

### `app.regla_validacion` (tabla)

> El catalogo de validaciones deja de vivir en un skill y pasa a ser configuracion. Se pueden desactivar y ajustar sin tocar codigo

| Columna | Tipo | | Nota |
|---|---|---|---|
| `codigo` | text | obligatoria |  |
| `nombre` | text | obligatoria |  |
| `descripcion` | text | obligatoria |  |
| `formula` | text |  |  |
| `bloque` | text | obligatoria |  |
| `nivel` | text | obligatoria |  |
| `activa` | boolean | obligatoria |  |
| `parametros` | jsonb | obligatoria |  |
| `es_sistema` | boolean | obligatoria |  |
| `orden` | smallint | obligatoria |  |

### `app.rol` (tabla)

| Columna | Tipo | | Nota |
|---|---|---|---|
| `rol_id` | text | obligatoria |  |
| `nombre` | text | obligatoria |  |
| `descripcion` | text | obligatoria |  |
| `es_sistema` | boolean | obligatoria |  |
| `orden` | smallint | obligatoria |  |
| `creado_en` | timestamp with time zone | obligatoria |  |

### `app.rol_permiso` (tabla)

| Columna | Tipo | | Nota |
|---|---|---|---|
| `rol_id` | text | obligatoria |  |
| `permiso` | text | obligatoria |  |

### `app.sesion` (tabla)

> Se guarda el HASH del token, nunca el token. Un volcado de la base no permite suplantar a nadie

| Columna | Tipo | | Nota |
|---|---|---|---|
| `token_hash` | text | obligatoria |  |
| `usuario_id` | bigint | obligatoria |  |
| `creada_en` | timestamp with time zone | obligatoria |  |
| `expira_en` | timestamp with time zone | obligatoria |  |
| `ip` | text |  |  |
| `agente` | text |  |  |
| `revocada_en` | timestamp with time zone |  |  |

### `app.tarea` (tabla)

> El horario se configura desde la aplicacion, no en el sistema operativo: quien decide la hora es Control de Produccion, no quien tiene acceso root

| Columna | Tipo | | Nota |
|---|---|---|---|
| `tarea_id` | text | obligatoria |  |
| `nombre` | text | obligatoria |  |
| `descripcion` | text | obligatoria |  |
| `activa` | boolean | obligatoria |  |
| `modo` | text | obligatoria |  |
| `horas` | text |  | Lista de horas locales separadas por coma, por ejemplo 06:30,12:00,18:00. La zona horaria es la configurada en sistema.zona_horaria |
| `intervalo_min` | integer |  |  |
| `ultima_corrida` | timestamp with time zone |  |  |
| `ultimo_estado` | text |  |  |
| `proxima_corrida` | timestamp with time zone |  | Se recalcula sola cada vez que corre o que cambia el horario. Es informativa: la verdad la decide el planificador al despertar |
| `es_sistema` | boolean | obligatoria |  |
| `actualizado_por` | text |  |  |
| `actualizado_en` | timestamp with time zone |  |  |
| `orden` | smallint | obligatoria |  |

### `app.tarea_corrida` (tabla)

> Bitacora de cada corrida. Una corrida omitida tambien se registra: saber que NO corrio es tan importante como saber que corrio

| Columna | Tipo | | Nota |
|---|---|---|---|
| `corrida_id` | bigint | obligatoria |  |
| `tarea_id` | text | obligatoria |  |
| `inicio` | timestamp with time zone | obligatoria |  |
| `fin` | timestamp with time zone |  |  |
| `segundos` | numeric(9,2) |  |  |
| `estado` | text | obligatoria |  |
| `disparada_por` | text | obligatoria |  |
| `procesadas` | integer | obligatoria |  |
| `fallidas` | integer | obligatoria |  |
| `costo_usd` | numeric(10,4) |  |  |
| `mensaje` | text |  |  |
| `detalle` | jsonb |  |  |

### `app.usuario` (tabla)

| Columna | Tipo | | Nota |
|---|---|---|---|
| `usuario_id` | bigint | obligatoria |  |
| `usuario` | text | obligatoria |  |
| `nombre` | text | obligatoria |  |
| `correo` | text |  |  |
| `rol_id` | text | obligatoria |  |
| `clave_hash` | text | obligatoria |  |
| `debe_cambiar_clave` | boolean | obligatoria |  |
| `activo` | boolean | obligatoria |  |
| `unidad_id` | text |  | Ambito de datos. NULL = ve todas las unidades |
| `telefono` | text |  |  |
| `intentos_fallidos` | smallint | obligatoria |  |
| `bloqueado_hasta` | timestamp with time zone |  | Bloqueo temporal tras intentos fallidos. Defensa basica contra fuerza bruta |
| `ultimo_acceso` | timestamp with time zone |  |  |
| `creado_en` | timestamp with time zone | obligatoria |  |
| `creado_por` | bigint |  |  |
| `persona_id` | bigint |  |  |

