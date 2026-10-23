# Permisos por rol

> Generado desde `app.permiso` y `app.rol_permiso`.

| Permiso | root | operador | consulta | Qué autoriza |
|---|---|---|---|---|
| `alertas.editar` | sí | sí | — | Encender, apagar y ajustar alertas |
| `alertas.ver` | sí | sí | sí | Ver las alertas y lo que se ha mandado |
| `auditoria.ver` | sí | sí | sí | Ver la bitacora de cambios |
| `catalogos.editar` | sí | sí | — | Crear y modificar catalogos |
| `catalogos.importar` | sí | sí | — | Importar catalogos desde archivo |
| `catalogos.ver` | sí | sí | sí | Ver unidades, casetas, razas, alimentos, envases |
| `config.editar` | sí | sí | — | Cambiar configuracion de nivel operador |
| `config.editar_root` (sensible) | sí | — | — | Cambiar llaves de API y parametros criticos |
| `config.ver` | sí | sí | sí | Ver la configuracion del sistema |
| `estandares.editar` | sí | sí | — | Editar curvas de estandar |
| `estandares.importar` | sí | sí | — | Importar curvas desde archivo |
| `estandares.ver` | sí | sí | sí | Ver las curvas de estandar por genetica |
| `parvadas.editar` | sí | sí | — | Editar el censo de parvadas |
| `parvadas.ver` | sí | sí | sí | Ver el censo de parvadas |
| `reportes.cargar` | sí | sí | — | Subir fotos de reportes a mano |
| `reportes.corregir` | sí | sí | — | Corregir celdas de una captura |
| `reportes.transcribir` | sí | sí | — | Ejecutar la transcripcion automatica |
| `reportes.validar` (sensible) | sí | sí | — | FIRMAR la validacion: convierte el dato en real |
| `reportes.ver` | sí | sí | sí | Ver reportes y su captura |
| `roles.administrar` (sensible) | sí | — | — | Crear roles y cambiar la matriz de permisos |
| `roles.ver` | sí | sí | sí | Ver roles y permisos |
| `sistema.bitacora` | sí | sí | — | Ver la bitacora de errores de la aplicacion |
| `sistema.ejecutar` (sensible) | sí | sí | — | Disparar procesos manualmente y ver el estado |
| `sistema.laboratorio` (sensible) | sí | — | — | Correr la interpretacion paso a paso y ver las salidas crudas del modelo |
| `tablero.ver` | sí | sí | sí | Ver el tablero de indicadores |
| `usuarios.administrar` (sensible) | sí | sí | — | Crear, editar y desactivar usuarios |
| `usuarios.ver` | sí | sí | sí | Ver usuarios |
| `validaciones.editar` | sí | sí | — | Activar, desactivar y ajustar reglas |
| `validaciones.ver` | sí | sí | sí | Ver las reglas de validacion |
