# Material complementario

## Figuras

El artículo selecciona arquitectura, mapa de éxito y latencias cold/warm. El conjunto completo se genera con `scripts/generar_figuras.py` a partir del consolidado, del código inspeccionado y de un esquema realmente generado.

| Archivo en figures | Contenido y procedencia |
| --- | --- |
| `arquitectura` | Single y Multi. Fuente conceptual en pipeline, agents, core y sql |
| `validacion_formal` | Síntesis, proyección, preservación y chase |
| `protocolo` | Orden, residencia, monitor y corte experimental |
| `exito_configuracion` | Éxito integral por configuración en R1, con denominadores |
| `single_multi` | Comparación de arquitecturas en R1 |
| `mapa_casos` | Cada celda agrega cold y warm de una configuración, caso y modo |
| `latencias_carga` | Observaciones individuales, con éxito/fallo y residencia |
| `distribucion_tiempos` | Distribuciones de R1, con fallos identificados por cruces |
| `recursos` | Medias y picos globales por ejecución. CPU desde la segunda muestra |
| `fallos` | Categorías de los 16 fallos de R1 |
| `carga_tokens` | Tiempo de carga y tokens de salida por diseño de R1 |
| `er_matricula` | Tablas y FK del diseño real de Qwen 4B, matrícula, Multi-cold de R1 |

Los PDF y SVG son vectoriales y los PNG se exportan a 300 DPI. Las categorías de éxito, fracciones, marcadores y tramas permiten interpretar las figuras también en escala de grises. Los colores de cold/warm se acompañan de posiciones horizontales diferentes.

El ER representa las referencias compiladas del artefacto. [er_fuente.json](er_fuente.json) identifica el diseño y sus tablas. [ejemplo_matricula.sql](ejemplo_matricula.sql) conserva su DDL. La flecha se dirige desde la tabla que contiene la FK hacia la referenciada. No se agregaron cardinalidades ausentes de la evidencia.

## Evidencias incluidas

[evidencias](evidencias/) contiene 408 archivos seleccionados, las evidencias mínimas de exclusión, el protocolo público, los casos y una copia exacta de `core.py`. La selección contiene exclusivamente estados, metadatos, resúmenes, recursos y diseños de la campaña. Los hashes permiten cotejarla contra el repositorio original.

La copia de `core.py` permite repetir la auditoría sin instalar el sistema completo. Los demás módulos de la implementación se consultan en el repositorio y el commit identificados en el artículo. El paquete permite reconstruir el análisis y las figuras desde las evidencias conservadas.

## Resultados adicionales

Las tablas por modelo, modo, caso, carga y combinación se encuentran en `tables/`, separadas en principal, complementario y consolidado. `pares_cold_warm_single_multi.csv` identifica ambas ejecuciones y su diferencia temporal. `repetibilidad.csv` conserva las 20 parejas entre repeticiones. `fallos.csv` enlaza cada rechazo con su causa y JSON original.

Las tablas incluyen denominadores de métricas disponibles. Los promedios de precision y cobertura originales se calculan sobre resultados que alcanzaron esa etapa del evaluador. `data/semantica_adicional.csv` añade el cotejo explícito de las respuestas completas rechazadas. Su condición adicional evita cambiar las métricas históricas.
