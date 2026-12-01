# Operación diaria

> Una hoja. Lo que hay que hacer cada mañana, en orden, y qué hacer si algo no está.

## Cada mañana, en cinco minutos

**1. Abre el sistema.** `avicola.uaalze.com`. Lo primero que ves es el tablero: cuántas
piezas se produjeron, cuántas unidades reportaron y cuántas están firmadas.

**2. Mira la cobertura.** En el tablero, «Reportaron» contra «Unidades activas».

- ¿Falta alguna? Habla con esa sección antes de que se acumule.
- **«Reportaron» y «Firmadas» son dos números distintos.** Que llegara el reporte no
  quiere decir que alguien lo haya revisado.

**3. Ve a Día a día** y abre el día de ayer.

- Si dice **«sin interpretar»**, las fotos llegaron pero el modelo no las ha leído.
  Ve a *Interpretación* y pulsa **«Interpretar las pendientes»**.
- Si dice **«por cotejar»**, ya hay tabla que revisar. Sigue al paso 4.

**4. Cotéjalas, una por una.** Pulsa «Cotejar el siguiente».

- Compara la grilla contra la foto: «Ver la foto» (o Alt+F) la abre en una ventana que se
  mueve y se agranda; «Otra ventana» la manda a otro monitor.
- Las celdas con un punto son las dudas: rojo, error o ilegible; ámbar, aviso. Pasa el mouse o
  párate en la celda y te dice qué pasa y qué hacer. «Ir a la siguiente duda» (Alt+D) las recorre.
- Corrige lo que esté mal escrito y guarda (Ctrl+Enter).
- **Si no lo puedes leer en la foto, déjalo vacío.** Un hueco se corrige después; un
  número inventado se firma sin que nadie lo note.
- Pulsa **«Doy OK»**. Te lleva sola a la siguiente.

**5. Cierra el día.** Cuando no quede ninguna pendiente aparece **«Cerrar el día y
firmar»**. Elige quién firma como responsable si no eres tú. Si tu usuario no está ligado a
ninguna persona del catálogo, el sistema te pide elegirla. Ahí los datos dejan de ser
provisionales.

---

## Si algo no está

| Lo que ves | Qué hacer |
|---|---|
| **No llegó ninguna foto** | Mira *Imágenes*: dice cuándo fue el último aviso de WhatsApp. Si lleva horas mudo, avisa a sistemas — puede estar caído el receptor y **las fotos de esas horas se pierden** |
| **Tienes la foto pero no entró por el grupo** | Súbela en *Imágenes* → **Cargar a mano** (perfil Operador). Entra por el mismo camino que las del grupo: se guarda intacta, se mide y queda pendiente de interpretar |
| **Una foto no se puede leer** | En *Imágenes*, botón **«No se lee»**. Queda contada en *Calidad de foto* con quién la mandó, y pídele que la repita |
| **El modelo dejó muchas celdas vacías** | Normal si la foto salió movida o de lado. Cotéjala a mano y revisa *Calidad de foto* para ver si esa sección repite el problema |
| **Un número no cuadra con el papel** | Corrígelo en la captura. Todo lo demás —el tablero, el reporte, el Excel— se rehace solo |
| **El sistema marca un error raro** | Ve a *Bitácora*. Ahí está qué falló, dónde y cuándo, sin tener que llamar a nadie |
| **Ya firmaste y estaba mal** | No se puede deshacer una firma desde la interfaz, a propósito. Habla con sistemas: queda registrado quién firmó y cuándo |

---

## Una vez por semana

- **Calidad de foto**: mira la tabla por encargado. Si alguien aparece arriba varias
  semanas seguidas, el problema no es la foto de ese día — es cómo está fotografiando.
  Enséñale la pantalla.
- **Tareas**: revisa que la bitácora no tenga corridas en rojo.
- **Bitácora**: si hay errores acumulados, avisa.

## Las alertas por WhatsApp (desde el 28-nov-2026)

Viven en **Administración → Alertas**. Cada una tiene su hora («a partir de las»), sus días, sus
destinatarios (uno o varios, separados por coma; vacío = el general de Configuración), su umbral y
su texto con marcadores. Nacen **apagadas y en modo simulación**.

1. **Ver cómo saldría** antes de encenderla: en la tarjeta de la alerta, pon una fecha y pulsa
   «Ver cómo saldría». Redacta el mensaje con los datos de ese día; no guarda ni manda nada.
2. **Encenderla**: ¿Encendida? = Sí, Guardar. Mientras *Configuración → Alertas → Sólo simular*
   esté encendido, lo que se dispare se guarda abajo («simulada») y **no se manda a nadie**.
3. **Mandar de verdad**: apagar *Sólo simular*, poner el destinatario general o el propio de cada
   alerta, y encender la tarea **Revisar alertas** en Tareas programadas (pasa cada hora; cada alerta
   se evalúa a partir de su hora, los días que diga, y no se repite mientras la condición no cambie).
4. **Horario de no molestar**: Configuración → Alertas. Lo que se dispare en esa franja se guarda y no se manda.

Las que traen la información: *Resumen del día anterior* (piezas, % de postura y mortalidad por
sección, y quién no mandó hoja), *Sección sin hoja a cierta hora*, *Postura abajo de lo normal*,
*Caída de producción contra la semana pasada*, *Gasto de lectura arriba del tope* y *Hojas sin cotejar*.

## Cuando llegue el Excel de Control de Producción

El Excel es la segunda captura del mismo papel y, mientras no se firmen los días, es la cifra real.
Se carea y se corrige con los guiones del proyecto (`_AGENT\herramientas\carear_excel.py` y
`carga/corregir_desde_excel_f12.py`, con reversa). Lo corregido se ve en **Calidad de foto → Lo que
se ha corregido**; lo que más se corrige es lo que hay que escribir en **Configuración → Interpretación
→ Pistas** para que el lector lo tome en cuenta.

## Una vez al mes

- **Exportar** el mes de cada sección y guardarlo donde se archiva.
- Comprobar en *Bitácora* que cada noche aparece **«Respaldo verificado: restaura y cuadra»**. Si alguna dice **«Respaldo incompleto»**, la base sí se respaldó pero las fotos no: avisa a sistemas. El respaldo no aparece en *Tareas*: lo corre el servidor, no la aplicación.

---

## Lo que el sistema nunca hace solo

- **No firma.** Ni aunque todas las revisiones salgan bien.
- **No rellena huecos.** Prefiere enseñarte una celda vacía.
- **No reparte a ojo** las piezas que el papel declara pero no desglosa.
- **No borra ni modifica la foto original.** Nunca.

## A quién llamar

| Para qué | Quién |
|---|---|
| Un dato mal capturado | Se corrige en la propia pantalla de captura |
| El sistema no abre, o algo da error | Sistemas — y antes, mira *Bitácora* |
| Una sección no manda fotos | El supervisor de esa sección |
| Cambiar un umbral, un horario o una alerta | Configuración, con perfil de operador |
