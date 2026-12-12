# Plan estadístico V2 previo a la campaña

**Estado:** candidato no ejecutado, sujeto a aprobación específica del protocolo. Se fijan denominadores antes de ver respuestas externas. El corte V1 (68 ejecuciones, commit `f6bba9deae2b36911f796329687e200912bf3325`) y los pilotos no se combinan con la campaña externa.

## Unidad y denominadores

Hay 144 puestos planificados (6 casos × 4 perfiles × 2 modos × 3 semillas), 24 por caso, 36 por perfil, 72 por modo y 48 por semilla. Una semilla repite una combinación técnica; no crea un nuevo dominio. El análisis primario por perfil/modo usa 18 puestos sobre seis casos; se muestra también cada caso y sus tres semillas, sin asumir independencia entre semillas del mismo caso.

| Resultado | Numerador | Denominador principal | Informe complementario |
|---|---|---|---|
| Cobertura de ejecución | Puestos con inferencia iniciada | 144 planificados | Incidencias previas y puestos no iniciados. |
| Generación final | Puestos con respuesta final parseable y esquema válido | Puestos con inferencia iniciada | También sobre 144 planificados. |
| Aceptación formal | Diseños aceptados por el pipeline | Puestos con inferencia iniciada | Rechazos, salida vacía, JSON inválido y timeout separados. |
| Extracción de DF | Propuestas con DF recuperables, incluidas parciales | Puestos con inferencia iniciada | Estado final aceptado/rechazado/cancelado por separado. |
| Métricas semánticas | Puestos con alineación completa y referencia congelada | Puestos con propuesta pertinente | Reportar N pendiente, no evaluable y N puntuado; no imputar cero. |
| PostgreSQL DDL | DDL ejecutados con éxito | Diseños con DDL disponible y prueba intentada | Intentos de DDL y diseños aceptados por separado. |
| Restricciones con datos | Diseños con conjunto de operaciones válido/inválido aprobado | Diseños con fixtures específicos ejecutados | Operaciones SQL y DDL distintos no son diseños independientes. |

Los timeouts cuentan entre puestos con inferencia iniciada y no entre generaciones finales exitosas. Cancelación manual, cancelación automática del monitor, error de infraestructura y fallo anterior a inferencia se muestran como categorías separadas. Una cancelación del monitor no se atribuye al modelo. Propuestas rechazadas o parciales pueden puntuar extracción, nunca éxito integral. La tasa integral exige explícitamente todos los criterios fijados y se calcula sobre puestos con inferencia iniciada; se presenta además sobre los 144 planificados para mostrar disponibilidad del sistema. Un intento repetido por incidente conserva su vínculo y no amplía el denominador de 144; no se elige el mejor intento.

## Métricas por diseño

Se informan coincidencia literal, estado de alineación, precisión y cobertura de identidades semánticas, DF literales y por implicación, PK/FK por entidad, atributos adicionales respaldados/no respaldados/pendientes, tablas y alternativas sujetas a revisión. Auditar 3FN, preservación y unión sin pérdida respecto de DF inferidas y de referencia por separado. Compilación SQL, ejecución PostgreSQL y operaciones con datos son indicadores independientes. Para una alineación no resuelta se informa `NA` con motivo y el tamaño del denominador evaluable; no se la convierte en 0 ni 1.

La alineación se realiza con artefactos ocultando, en lo posible, modelo, modo, semilla, tiempo y aceptación. El investigador registra versión, citas textuales, decisiones y hashes. Puede mapear varias apariciones físicas a una identidad semántica; un atributo adicional con cita del requisito se contabiliza en precisión ajustada por requisitos, separada de precisión frente a RSchema. Se reporta el contraste entre esas dos referencias, sin llamar experta a la anotación propia.

## Resúmenes y contrastes

Publicar conteos y proporciones por caso, perfil y modo; mediana, media, desviación estándar, mínimo, máximo y rango de duración para los diseños medidos, indicando censura por timeout y cancelación. RAM, VRAM, CPU, GPU y RSS se presentan con unidad y fuente global/PID, cobertura temporal, errores y sobrecarga del monitor. Las comparaciones Single/Multi se emparejan por caso, perfil y semilla; reportar diferencias por par y no tratar las 72 parejas como 72 dominios independientes. Con seis casos, los intervalos se presentan como descriptivos y con incertidumbre por caso; evitar afirmaciones generales de superioridad por una sola repetición. Comparar estándar/raw-prefill del mismo modelo como perfiles distintos. No mezclar cold/warm con la calidad principal.

Se mostrarán todas las celdas planificadas, incluso sin inferencia, y el flujo de exclusiones con motivo y SHA del registro. Las tablas del artículo distinguirán resultados históricos, piloto, campaña externa, baseline oráculo y bloques adicionales. Cualquier métrica o regla introducida después de observar salidas se rotulará exploratoria y no reescribirá el análisis primario.
