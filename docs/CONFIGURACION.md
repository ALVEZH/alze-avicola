# Parámetros de configuración

> Generado desde `app.configuracion`.

Todo lo que se puede cambiar sin tocar código. Los secretos no se muestran completos ni aquí ni en pantalla.

## Alertas

| Clave | Por omisión | Quién puede | Qué es |
|---|---|---|---|
| `alertas.destino` | — | operador | Numero o grupo de WhatsApp al que salen las alertas, en el formato de Evolution (por ejemplo 5215512345678@s.whatsapp.net o el jid del grupo). Vacio = no se manda nada |
| `alertas.solo_simular` | true | operador | Encendido, las alertas se evaluan y se redactan pero NO se envian. Sirve para ver que saldria antes de molestar a nadie. Nace encendido |
| `alertas.silencio_desde` | 21:00 | operador | Hora a partir de la cual no se manda nada. Una alerta a las 3 de la manana no se atiende: molesta |
| `alertas.silencio_hasta` | 06:00 | operador | Hora a partir de la cual se puede volver a mandar |
| `alertas.pie` | — Plataforma Avícola ALZE · aviso automático | operador | Texto que cierra todo mensaje de alerta. Vacío = sin firma (F15) |

## Calidad de foto

| Clave | Por omisión | Quién puede | Qué es |
|---|---|---|---|
| `calidad.megapixeles_min` | 1.5 | operador | Debajo de esto la foto casi nunca deja leer los números chicos del bloque derecho. No se rechaza: se marca |
| `calidad.nitidez_min` | 8 | operador | Medida del realce de bordes. Una foto movida o desenfocada da un número bajo. No se rechaza: se marca |
| `calidad.dudas_max` | 10 | operador | Si al leerla las dos pasadas no coincidieron en más celdas que esto, la foto se cuenta como mala |

## Captura

| Clave | Por omisión | Quién puede | Qué es |
|---|---|---|---|
| `captura.hora_proceso` | 00:00 | operador | Hora a la que corre la transcripcion automatica |
| `captura.zona_horaria` | America/Mexico_City | operador | Zona horaria de la operacion |
| `captura.hora_cierre_dia` | 17:00 | operador | Hora en que cierra la produccion en campo |
| `captura.autoaprobar_perfectos` | false | root | Si TODAS las validaciones dan ok, marcar como validado sin intervencion |
| `flujo.exigir_cotejo` | true | root | Si está encendido, el día no se puede firmar mientras quede una foto sin cotejar. Apagarlo permite firmar a medias, que es justo lo que hace que se cuelen errores |
| `captura.dias_retencion_imagen` | 0 | operador | 0 = conservar siempre |

## General

| Clave | Por omisión | Quién puede | Qué es |
|---|---|---|---|
| `empresa.nombre` | Union Agropecuaria ALZE SA de CV | operador | None |
| `seguridad.minutos_sesion` | 480 | root | Minutos de inactividad antes de cerrar sesion |
| `seguridad.intentos_max` | 5 | root | None |

## Indicadores

| Clave | Por omisión | Quién puede | Qué es |
|---|---|---|---|
| `tablero.banda_amarilla_pct` | 5 | operador | Cuántos puntos por debajo del estándar todavía se consideran amarillo en vez de rojo. Es una convención de ALZE, no una regla de la genética: si se pone en 0, el semáforo queda binario (cumple o no cumple) |
| `tablero.dias_envase` | 7 | operador | Con cuántos días de consumo reciente se estima cuánto dura la existencia de envases |
| `tablero.alerta_mortalidad_pct` | 0.15 | operador | Por encima de esto la parvada se marca en el tablero. No detiene nada: avisa |
| `tablero.semanas_referencia` | 4 | operador | Cuando no hay estándar de raza cargado, el % de postura de cada sección en el Reporte se compara contra la misma sección en estas semanas anteriores. 0 apaga la comparación (F15) |
| `semaforo.margen_amarillo` | 5 | operador | Puntos por debajo del estandar antes de marcar rojo |
| `semaforo.tolerancia_valor_unico` | 2 | operador | Bovans publica un valor por semana, no un rango. Puntos de tolerancia |
| `alerta.mortalidad_diaria_pct` | 0.15 | operador | Porcentaje diario que dispara aviso |
| `alerta.hora_sin_reporte` | 21:30 | operador | Si una unidad no reporto a esta hora, se avisa |

## Interpretación

| Clave | Por omisión | Quién puede | Qué es |
|---|---|---|---|
| `modelo.solo_suscripcion` | true | root | Encendido, el sistema se niega a usar una llave de API aunque esté configurada: solo lee sobre la suscripción, que no genera factura nueva. Apagarlo permite el cobro por uso y queda registrado en la auditoría |
| `captura.lote_max` | 20 | operador | Cuantas fotos procesa cada vez que corre la tarea. Un tope evita que un error se coma el presupuesto de un jalón |
| `captura.costo_aviso_usd` | 5 | operador | Si el gasto del día pasa de aquí, la pantalla lo marca. No detiene nada: solo avisa |
| `captura.doble_lectura` | true | operador | Interpretar cada foto dos veces y comparar. Mas exacto, cuesta el doble |
| `modelo.nombre` | claude-opus-5 | root | Modelo que interpreta las fotos |
| `modelo.api_key` | (secreto) | root | Llave de Anthropic. Vacia = usar la suscripcion |
| `modelo.esfuerzo` | high | root | Mas esfuerzo = mas exactitud y mas costo |
| `modelo.max_tokens` | 32000 | root | Tope de fichas por respuesta, contando las de pensar. Si una hoja difícil se corta a media respuesta, se sube (F14) |
| `modelo.precio_entrada_usd_m` | 4 | root | USD por millón de fichas de entrada. Con él se calcula el costo de cada hoja leída por la API (F14) |
| `modelo.precio_salida_usd_m` | 20 | root | USD por millón de fichas de salida (F14) |
| `captura.aves_desvio_pct` | 25 | operador | Las aves de cada caseta se carean con la última existencia de su parvada; si la mayoría se aleja más de este %, la hoja no es de esa sección y se aparta. 0 apaga la revisión (F14: la hoja «S01» del 21-nov-2026 era de S04) |
| `lectura.pistas` | (texto) | operador | Lo que se agrega a las instrucciones del lector: los errores que Control de Producción ve repetirse al carear contra su Excel (F12; ampliado el 28-nov con los dígitos que se confunden en RESTOS). La evidencia para editarlo está en Calidad de foto → «Lo que se ha corregido» |

## Reglas de negocio

| Clave | Por omisión | Quién puede | Qué es |
|---|---|---|---|
| `huevo.piezas_por_caja` | 360 | root | Piezas que contiene una caja normal |
| `huevo.piezas_por_caja_extra` | 240 | root | La caja de huevo extra NO es de 360. Confirmado contra S04 y S11 |
| `huevo.cajas_por_cono` | 10 | operador | Para el cuadre de envases |
| `huevo.cajas_por_cinta` | 85 | operador | Para el cuadre de envases |

## Sistema

| Clave | Por omisión | Quién puede | Qué es |
|---|---|---|---|
| `sistema.zona_horaria` | America/Mexico_City | root | Las horas de las tareas se interpretan en esta zona. El servidor corre en UTC, así que sin esto un horario de las 07:00 correría a la 1 de la mañana |
| `tareas.latido_seg` | 60 | root | Cada cuánto despierta el planificador a ver si toca correr algo. No es la frecuencia de las tareas: es la resolución del reloj |
| `bitacora.dias` | 60 | root | Las entradas más viejas se borran solas. Guardar todo para siempre no ayuda a nadie y llena el disco |

## WhatsApp

| Clave | Por omisión | Quién puede | Qué es |
|---|---|---|---|
| `evolution.url` | http://10.0.0.1:3800 | root | Direccion base de la instancia de Evolution |
| `evolution.instancia` | ALZE BOT | root | Instancia de Evolution vinculada al numero bot |
| `evolution.api_key` | (secreto) | root | Llave global de Evolution. Solo root la puede cambiar |
| `evolution.grupo_nombre` | — | operador | Grupo de WhatsApp del que se toman las fotos de reporte |
| `evolution.grupo_jid` | — | operador | JID del grupo, termina en @g.us. Se puede detectar automaticamente |
| `evolution.solo_grupo` | true | operador | Descartar imagenes que no vengan del grupo configurado |
| `evolution.webhook_token` | (secreto) | root | Clave que Evolution debe mandar en el encabezado x-alze-token. Sin ella solo se aceptan avisos de la red interna |
| `evolution.ultimo_contacto` | — | root | Se actualiza solo cada vez que Evolution manda algo. No se edita a mano |
| `evolution.horas_sin_recibir` | 24 | operador | Si el receptor pasa este tiempo sin noticias, el inicio lo marca |
