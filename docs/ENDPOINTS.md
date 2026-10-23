# Catálogo de rutas y permisos

> Generado leyendo la aplicación, no escrito a mano.

**72 rutas.** 57 exigen un permiso; 15 no.

| Ruta | Métodos | Permiso | Qué hace |
|---|---|---|---|
| `/` | GET | — | El inicio es el tablero, sea quien sea el usuario. Lo primero que se ve al |
| `/alertas` | GET | `alertas.ver` |  |
| `/alertas/revisar` | POST | `alertas.editar` | Evalúa ahora. Respeta el modo simulación: si está encendido, redacta pero |
| `/alertas/{alerta_id}` | POST | `alertas.editar` |  |
| `/auditoria` | GET | `auditoria.ver` |  |
| `/bitacora` | GET | `sistema.bitacora` |  |
| `/bitacora/limpiar` | POST | `config.editar_root` |  |
| `/bitacora/prueba` | POST | `config.editar_root` | Escribe una entrada para comprobar que la bitácora funciona de verdad. |
| `/calidad` | GET | `reportes.ver` |  |
| `/calidad/medir` | POST | `sistema.ejecutar` | Mide las fotos que entraron antes de que existiera esta medición. |
| `/cambiar-clave` | GET | — |  |
| `/cambiar-clave` | POST | — |  |
| `/catalogos` | GET | `catalogos.ver` |  |
| `/catalogos/{clave}` | GET | — |  |
| `/catalogos/{clave}` | POST | — |  |
| `/catalogos/{clave}/importar` | GET | — |  |
| `/catalogos/{clave}/importar` | POST | — |  |
| `/configuracion` | GET | `config.ver` |  |
| `/configuracion` | POST | `config.ver` |  |
| `/configuracion/restaurar/{clave}` | POST | `config.ver` | Volver al valor de fábrica. Se hace poniendo `valor` en NULL, no copiando |
| `/dia` | GET | `reportes.ver` |  |
| `/dia/{fecha}` | GET | `reportes.ver` |  |
| `/dia/{fecha}/cerrar` | POST | `reportes.validar` | La firma del día completo. Doble rastro: el usuario que la captura y la |
| `/dia/{fecha}/ok/{reporte_id}` | POST | `reportes.corregir` | «Doy OK»: la interpretación ya se comparó contra la foto. No es la firma. |
| `/dia/{fecha}/reabrir/{reporte_id}` | POST | `reportes.corregir` |  |
| `/entrar` | GET | — |  |
| `/entrar` | POST | — |  |
| `/exportar` | GET | `reportes.ver` |  |
| `/exportar/produccion.xlsx` | GET | `reportes.ver` |  |
| `/guia` | GET | `reportes.ver` |  |
| `/guia/regenerar` | POST | `sistema.ejecutar` | Vuelve a tomar todas las capturas contra el sitio de ahora. |
| `/imagen/{reporte_id}` | GET | `reportes.ver` |  |
| `/imagenes` | GET | `reportes.ver` |  |
| `/imagenes/cargar` | POST | `reportes.cargar` | Respaldo manual: si el receptor estuvo caído, las fotos entran por aquí. |
| `/imagenes/{imagen_id}/archivo` | GET | `reportes.ver` |  |
| `/imagenes/{imagen_id}/descartar` | POST | `reportes.corregir` |  |
| `/imagenes/{imagen_id}/ilegible` | POST | `reportes.corregir` | Marcar a mano lo que la máquina no alcanza a ver. Es un juicio de una |
| `/imagenes/{imagen_id}/interpretar` | POST | `sistema.ejecutar` | Una sola foto, en el momento. Sirve para probar antes de soltar el lote. |
| `/interpretacion` | GET | `reportes.ver` |  |
| `/interpretacion/ejecutar` | POST | `sistema.ejecutar` | Atajo desde la pantalla de interpretación. Pasa por la misma tarea. |
| `/laboratorio` | GET | `sistema.laboratorio` |  |
| `/laboratorio/simular-llegada` | POST | `sistema.laboratorio` | Mete una foto por el MISMO camino que usa el webhook, sin depender de |
| `/laboratorio/{imagen_id}` | GET | `sistema.laboratorio` |  |
| `/laboratorio/{imagen_id}/deshacer` | POST | `sistema.laboratorio` | Borra lo que el ensayo escribió y deja la foto lista para repetir. Un |
| `/laboratorio/{imagen_id}/guardar` | POST | `sistema.laboratorio` | Paso 3: el primero que SÍ escribe. Se pide aparte, a propósito. |
| `/laboratorio/{imagen_id}/leer` | POST | `sistema.laboratorio` | Paso 2: llama al modelo y ENSEÑA lo que devolvió, sin guardar nada en la |
| `/laboratorio/{imagen_id}/normalizar` | POST | `sistema.laboratorio` |  |
| `/laboratorio/{imagen_id}/preparar` | POST | `sistema.laboratorio` | Paso 1: no llama al modelo, no cuesta nada, no escribe nada. |
| `/manual` | GET | — |  |
| `/openapi.json` | GET | — |  |
| `/panel` | GET | — |  |
| `/personas` | GET | `usuarios.ver` |  |
| `/personas` | POST | `usuarios.administrar` |  |
| `/reporte/dia/{fecha}` | GET | `reportes.ver` |  |
| `/reportes` | GET | `reportes.ver` |  |
| `/roles` | GET | `roles.ver` |  |
| `/roles` | POST | `roles.administrar` |  |
| `/salir` | POST | — |  |
| `/salud` | GET | — |  |
| `/tablero` | GET | `tablero.ver` |  |
| `/tablero/pivote` | GET | `tablero.ver` |  |
| `/tablero/pivote.xlsx` | GET | `tablero.ver` |  |
| `/tareas` | GET | `config.ver` |  |
| `/tareas/{tarea_id}` | POST | `config.editar` |  |
| `/tareas/{tarea_id}/ejecutar` | POST | `sistema.ejecutar` |  |
| `/usuarios` | GET | `usuarios.ver` |  |
| `/usuarios` | POST | `usuarios.administrar` |  |
| `/validacion` | GET | `reportes.ver` |  |
| `/validacion/{reporte_id}` | GET | `reportes.ver` |  |
| `/validacion/{reporte_id}/celdas` | POST | `reportes.corregir` |  |
| `/validacion/{reporte_id}/dictamen` | POST | `reportes.validar` |  |
| `/webhook/evolution` | POST | — | Endpoint que llama Evolution. No usa sesión: se protege con un token |

## Rutas sin permiso declarado

El acceso, la salud, los archivos estáticos y el webhook — que se protege con token en vez de sesión.

- `/`
- `/cambiar-clave`
- `/cambiar-clave`
- `/catalogos/{clave}`
- `/catalogos/{clave}`
- `/catalogos/{clave}/importar`
- `/catalogos/{clave}/importar`
- `/entrar`
- `/entrar`
- `/manual`
- `/openapi.json`
- `/panel`
- `/salir`
- `/salud`
- `/webhook/evolution`
