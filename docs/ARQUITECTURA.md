# Arquitectura y por qué de cada decisión

> Documento de mano. Lo que se genera solo desde el sistema vive junto a este:
> `ENDPOINTS.md`, `MODELO-DATOS.md`, `REGLAS.md`, `CONFIGURACION.md` y `PERMISOS.md`.

## El mapa

```
   Encargado                Servidor Windows            Máquina Ubuntu 10.0.0.9
   ─────────                ────────────────            ───────────────────────
   toma la foto  ──────►  WhatsApp / Evolution
   y la manda al             10.0.0.1:3800
   grupo                          │
                                  │ webhook (avisa, no guarda)
                                  ▼
                          IIS  ──────────────►  avicola.service : 8070
                          (publica los              │
                           subdominios)             ├── fotos en disco, solo lectura
                                                    ├── PostgreSQL: dbavicola
                                                    │     esquema alze  (negocio)
                                                    │     esquema app   (aplicación)
                                                    │
                                            avicola-tareas.service
                                              (horario, prioridad baja)
                                                    │
                                                    ├── lee las fotos con el modelo
                                                    └── revisa las alertas
                                                    
                                            avicola-respaldo.timer
                                              (02:30, verificado)

                                            odoo19.service : 8069
                                              vecino, no socio
```

## Las decisiones que sostienen todo

### La foto original nunca se modifica

Es el respaldo de cualquier cifra que después aparezca en un reporte. Se guarda con
permisos de solo lectura, con su huella SHA-256 para no procesar dos veces la misma, y
la copia con nombre canónico se **copia**, no se mueve.

WhatsApp cifra los medios y las ligas expiran: si se pierde el archivo, no hay forma de
recuperarlo. Por eso el receptor guarda primero y interpreta después, en pasos
separados: una falla del modelo no puede costar la foto.

### Tres capas, no una

`raw_*` guarda lo que dice el papel, literal. `fact_*` guarda los hechos ya convertidos
a números. Los indicadores no se guardan: se calculan al momento.

Así, cuando un número no cuadra, se corrige la **transcripción** —que es donde estuvo el
error— y todo lo de arriba se rehace solo. Y siempre se puede ir hacia atrás:
indicador → hecho → transcripción → foto.

### Nada es real hasta que se firma

Todo lo que produce la máquina nace `provisional`. Solo la firma de una persona lo
convierte en dato de la empresa. Ni el modelo ni la re-normalización pueden pisar algo
firmado, y hay pruebas de esa invariante.

### Cotejar y firmar son dos actos distintos

«Doy OK» dice «comparé esto contra la foto». La firma es el cierre del día completo.
Firmar foto por foto obligaría a decidir sin ver el día entero, que es justo cuando se
notan los faltantes: la sección que no reportó, el número que no cuadra con el de al lado.

### Lo que no se lee con certeza se queda vacío

Nunca se adivina. Con doble lectura, donde las dos pasadas no coinciden la celda queda
vacía y marcada con los dos valores leídos. Un hueco visible se corrige; un número
inventado se firma sin que nadie lo note.

### Las reglas viven en la base, no en el código

`app.regla_validacion` se puede apagar y ajustar sin tocar un archivo. Una regla que
solo existe en el código no se puede desactivar cuando estorba.

### El horario vive en la aplicación, no en cron

Quien decide a qué hora se leen las fotos es Control de Producción, no quien tiene
acceso de root. Un horario que solo se cambia por SSH es un horario que nadie cambia.

### El candado de costo

`modelo.solo_suscripcion` nace encendido. Mientras lo esté, el sistema **se niega a usar
una llave de API** aunque esté configurada: solo lee sobre la suscripción, que no genera
factura. Dos barreras: la elección de cliente lo respeta, y el cliente facturado no se
puede ni construir. Si la base no responde, el candado se queda puesto — ante la duda,
no se gasta.

## Convivencia con Odoo

Comparten máquina y nada más:

| | Odoo | Avícola |
|---|---|---|
| Usuario | `odoo` | `avicola` |
| Base | `dbodoo`, `dbplanta` | `dbavicola` |
| Puerto | 8069 | 8070 |
| Servicio | `odoo19` | `avicola`, `avicola-tareas` |
| Prioridad | normal | `Nice=15` en las tareas |

El rol `avicola` no tiene privilegios sobre las bases de Odoo — está probado. La tarea
que lee fotos corre con prioridad baja y E/S ociosa para no competir.

**Regla de operación:** no se usa `apt` en esa máquina. Si hace falta una herramienta,
se baja como binario dentro de `/opt/avicola`, como se hizo con Node 22. Un `apt-get`
puede disparar `needrestart` y reiniciar servicios ajenos.

## Qué se descartó y por qué

| Se consideró | Por qué no |
|---|---|
| Una VM nueva para el sistema | Victor pidió trabajar sobre la que ya existe. Se resolvió con aislamiento por usuario, base, puerto y servicio |
| Guardar las fotos en el servidor Windows | Quien recibe el webhook es la aplicación, en Ubuntu. Cruzar el archivo a Windows agregaría un punto de falla sin ganar nada |
| Interpretar la hoja completa en una sola llamada | Más barato, pero el modelo se concentra peor. Se leen bloques y se paga la diferencia |
| Confiar en el nivel de confianza que reporta el modelo | Un «0.87» que él mismo se pone no es una medición. Se mide con dos lecturas independientes |
| Corregir el giro de 180° de la foto | Se intentó con densidad de tinta y salía al revés. Sin señal confiable es mejor no tocarla |
| Repartir las piezas «sin desglosar» entre los tipos | Sería inventar. Se cuentan aparte y se ven |
| Una banda amarilla fija en el semáforo | La tolerancia la fija ALZE, no el código. Es configuración, y en 0 queda binario |
| Llave de API para leer las fotos | Genera factura. Se usa la suscripción, que ya está pagada |
| Playwright para las capturas | Habría necesitado paquetes del sistema. `wkhtmltoimage` ya estaba instalado |
