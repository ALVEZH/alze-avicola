# Reglas de validación

> Generado desde `app.regla_validacion`.

Las reglas **no están escritas en el código**: viven en la base y se pueden apagar o ajustar sin tocar un archivo. Una regla que solo existe en el código no se puede desactivar cuando estorba.

| Código | Nombre | Nivel | Bloque | Activa | Qué revisa |
|---|---|---|---|---|---|
| `V4` | Balance de cada silo | error | alimento | sí | ex_inicial + entrada - consumo = ex_final, por silo |
| `V5` | Consumo de casetas vs suma de silos | warn | alimento | sí | La suma del consumo de casetas iguala la de TODOS los silos |
| `V6` | Cuadre de envases | warn | envases | sí | ex_inicial + recibido - consumo = ex_final |
| `V1` | Balance de aves por caseta | error | existencia | sí | ex_inicial + entradas - mortalidad - salidas = ex_final |
| `V10` | Mortalidad sin division por cero | error | existencia | sí | Si ex_inicial = 0 el % de mortalidad es null, nunca cero |
| `V11` | Existencia final no negativa | error | existencia | sí | ex_final nunca puede ser negativa |
| `V7` | Arrastre entre dias | error | existencia | sí | La existencia final del dia N es la inicial del dia N+1 |
| `V8` | Avance de la edad | error | existencia | sí | La edad avanza exactamente los dias transcurridos. Dia va de 0 a 6 |
| `V8b` | Fecha de nacimiento consistente | warn | existencia | sí | La fecha de nacimiento derivada es igual desde cualquier reporte |
| `V9` | Aves dentro de la capacidad | warn | existencia | sí | La suma de parvadas de una caseta no supera su capacidad fisica |
| `R5` | Las dos lecturas no coincidieron | warn | general | sí | Con doble lectura activada, la celda se leyó distinto en cada pasada. El valor se deja vacío para que una persona lo capture viendo la foto |
| `V12` | Parvada resoluble | error | general | sí | Cada renglon debe resolver a una parvada del censo; sin ella no hay raza ni estandar |
| `V2` | Suma de casetas igual al TOTAL | error | general | sí | La suma de las casetas debe reproducir el renglon TOTAL del papel |
| `R4` | Alineacion del bloque derecho | warn | produccion | sí | YEMA, B1, EXTRA y TOTAL suelen venir corridos un renglon. Se realinea por aritmetica, nunca por posicion |
| `V3` | % de postura declarado vs calculado | warn | produccion | sí | El % escrito a mano debe reproducir las piezas leidas |
