# Respuesta de trabajo a la revisión del artículo

El lote preliminar de esta edición compara cinco modelos locales: Qwen 3.5 4B, Qwen 3.5 9B, Gemma 3 4B Instruct, Llama 3.1 8B Instruct y Ministral 3 3B Instruct. El protocolo combina tres casos y dos modos. Se programa una ejecución de calidad y un par cold/warm por cada combinación de modelo, caso y modo. En total son 90 ejecuciones y 30 combinaciones para el análisis de calidad.

| Observación | Cambios y evidencia disponible | Estado |
| --- | --- | --- |
| A1. Enfoque y aporte | El resumen y la introducción presentan el problema de preservar las reglas del negocio en las tablas. El contraste con Text2Schema sitúa la auditoría determinista y la ejecución local. | Aplicado al borrador. Queda pendiente la comparación empírica descrita en B-M6. |
| A2. Redacción y criterios | El método explica qué resuelve cada etapa y define generación, estructura, ejecución del DDL y éxito integral. | Aplicado al borrador. |
| A3. Comparación con TOAD | El contraste empírico propuesto es con SchemaAgent. | Aplicado al borrador. |
| B-C1. Unidad de análisis | La calidad se cuenta por caso, modelo y modo. Cold/warm mide latencia. Piloto completo con 30 pruebas de calidad y 30 pares cold/warm. | 60/60 ejecutadas con semillas 11 y 23 a temperatura 0,3. |
| B-M1. Casos externos y reglas implícitas | RSchema contiene 518 requisitos únicos y 381 DDL con identificadores coincidentes. El importador conserva las diferencias entre dependencias explícitas, deducibles y ambiguas. | Importación verificada. La evaluación utiliza seis requisitos originales en inglés. El recuento de la muestra aparece al final. |
| B-M2. Presupuesto de salida | Los cinco modelos se prueban con 1536 tokens de salida por agente en el piloto. La causa de terminación, el razonamiento y la respuesta final se registran por separado. Llama 3.1 8B alcanzó el tope en cuatro ejecuciones Single. En pedidos y citas comparamos 1536 con 3072 tokens con el mismo contexto, semilla y modo. En citas, el límite mayor permitió completar el JSON. El validador detectó atributos que excedían el universo declarado. | Cuatro ejecuciones registradas. |
| B-M3. Síntesis y extracción | La síntesis desde las DF de referencia cumple 3FN, preservación y unión sin pérdida en los tres casos originales. Al fijar los atributos y las DF de las 12 propuestas estructuradas de Single, la síntesis pasó la auditoría interna en 12 y el diseño directo en 6. | Línea base y contraste con DF fijas ejecutados en el piloto. |
| B-M4. Equivalencia de DF | El evaluador calcula precisión y cobertura literales y comprueba ambas direcciones de implicación por cierres. | Métrica probada e incorporada al cuadro de DF y FK. |
| B-M5. Claves foráneas | El evaluador compara los extremos y los pares de columnas de las claves foráneas. La variante experimental admite columnas de origen y destino con distintos nombres. | Métrica probada. El artículo incluye los denominadores y las medias de precisión y cobertura de FK. |
| B-M6. Posicionamiento | La adaptación de SchemaAgent conserva la orquestación original y dirige las consultas a Ollama local. | Comparación programada en los mismos seis casos y con Qwen 3.5 4B. |
| B-m1. Recursos | El monitor mide CPU, memoria residente y VRAM por PID. Las lecturas ausentes quedan identificadas. | Medición registrada en el piloto. |
| B-m2. Restricciones con datos | PostgreSQL 18.7 pasó 27 comprobaciones sobre matrícula, pedidos y citas, incluido un control de clave alternativa. | Verificado en los tres casos originales. Falta ampliar la cobertura a RSchema. |
| Formato IEEE | A4, un resumen en español, leyendas «Fig.» y bloques de autoría en dos columnas. | Aplicado al borrador. |
| Pertinencia de citas | Se retiraron las citas decorativas señaladas. Armstrong, Maier, Fill y colaboradores, y *Foundations of Databases* respaldan afirmaciones específicas. | Bibliografía revisada. |

La suite completa pasó 149 pruebas y 148 subpruebas, con cero omisiones. Los diseños fallidos se conservan con su traza. El piloto cerró con las 90 ejecuciones programadas. PostgreSQL ejecutó 68 DDL y el criterio integral se cumplió en 16 de las 30 pruebas de calidad.


## Latencia cold/warm

De los 30 pares medidos, 16 cumplieron el criterio integral en ambas condiciones. En los 16, partir con el modelo residente redujo la latencia de diseño. La reducción mediana fue de 4,70 s y el rango observado fue de 1,44 a 17,77 s. Estos recuentos corresponden a pares en tres casos con una semilla fija. La mediana warm menos cold para la carga reportada por Ollama fue de −4,67 s. Para la generación de tokens fue de +0,07 s.

## Primera etapa de la campaña ampliada

El piloto promedió 66,52 s de diseño por intento. A ese ritmo, 374 040 intentos de la matriz teórica equivalen a alrededor de 288 días continuos de diseño en una GPU. Es una extrapolación del piloto y excluye la preparación y el tiempo de las verificaciones.

La etapa iniciada consta de 124 ejecuciones programadas. Cuatro comparan el presupuesto de salida de Llama en Single, 60 cruzan los cinco modelos y los dos modos con dos semillas en los tres casos originales, y 60 cruzan los cinco modelos y los dos modos en seis casos de RSchema. La muestra externa se fijó con semilla 42 entre requisitos con DDL publicado, hasta 25 atributos y hasta 2200 caracteres. Incluye tres casos con DF proyectadas desde claves y tres cuya referencia relacional no permite puntuar el conjunto completo de DF. En los tres primeros, la síntesis de referencia cumplió 3FN y unión sin pérdida. Para los últimos se informará la evaluación relacional y de claves cuando sean comparables. La comparación exploratoria con SchemaAgent usa los mismos seis requisitos en inglés, Qwen 3.5 4B y las firmas de tablas y FK. El alcance evaluado se limita a la muestra en inglés.

<!-- resultados-campana-revision -->
## Avance registrado

- Semillas 11 y 23. 60/60 ejecuciones registradas, con 30 éxitos integrales. El resultado integral cambió entre las dos semillas en 2 de 30 pares.
- Muestra de RSchema. 60/60 registros, con 31 DDL ejecutados. El criterio integral se pudo aplicar a 30 intentos. Lo cumplieron 0.
- SchemaAgent con Qwen 3.5 4B. 6/6 registros, con 0 esquemas que se pudieron puntuar. La comparación de tablas y FK se incluye en el artículo.
