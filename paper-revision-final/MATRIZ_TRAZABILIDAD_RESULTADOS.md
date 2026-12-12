# Trazabilidad de resultados

| Estudio | Fuente en el repositorio o respaldo | Cálculo y alcance |
|---|---|---|
| A. Archivo histórico | paper/data/corte_68.json, paper/data/resultados_consolidados.csv, docs/fase09/evidencias/reanalisis-v1 | Reanálisis offline mediante reanalyze.py. 408 hashes, 68 intentos, 48+20 mediciones, 24 combinaciones R1, 16 aceptadas. Equivalencia 47/51 puntuables. |
| B. Cinco modelos | Entrega de pares, dos carpetas preliminares y campana-semillas | Manifiesto por índice, 90 ensayos preliminares, 30 de calidad y 30 parejas térmicas. 14/30 integrales. Semillas adicionales 30/60. La mediana térmica de −6,98 s corresponde a los 13 pares con dos aprobaciones. |
| C. Síntesis | Trazas Single de calidad de ambos preliminares | scripts/auditar.py vuelve a ejecutar el auditor de ablation.py con los atributos y DF de cada propuesta. 15 puestos, 12 comparables, 6 directas y 12 sintetizadas aprobadas. La línea base de referencia se archiva en baseline_referencia.json. |
| D. RSchema | campana-rschema-muestra, LIMPIEZA-20261212.md, resumen-limpio.json | Corte de 20 con 15 DDL frente al corte final de 60 con 31 DDL, 29 auditorías locales y 0/30 integrales elegibles. Los puestos 21–23 contienen reemplazos. |
| E. DeepSeek | docs/fase09/evidencias/piloto-analisis-1800-v4/puestos.csv | Entrega original entrega-piloto-1800.zip. Salidas estándar de 1536 y 5218 tokens, rechazo por PK de courses en el segundo caso. Dos salidas raw de 598 tokens, ambas aceptadas. Multi estándar v2/v3 cancelado y v4 aceptado con 12 873 tokens en tres llamadas. |
| F. SchemaAgent | baseline-corte-20261210/campana.json, campana-schemaagent-reintento | Seis declarados en corte agregado. Dos JSON de reintento y cinco directorios de trazas, sobre dos casos. Los datos no permiten reconstruir seis resultados individuales. |
| G. PostgreSQL | RESULTADOS_CONSOLIDADOS.json, D_postgresql_archivado; paper/evidencias/pruebas_postgres_revision.json | Se conservan los fixtures iniciales y corregidos. 113 operaciones aprobadas en tres series posteriores. El ejercicio de pares se reporta aparte. |
| H. V2 suspendida | evidencia_secundaria_terminal_v2.zip en custodia privada | Se verificaron seis entradas del manifiesto. Tres copias de adjuntos de terminal y dos transcripciones de incidencias se cotejaron por ID. En orden aceptado/rechazado/cancelado: Qwen 4B 3/3/0, Qwen 9B 1/4/1 y DeepSeek estándar 0/0/1. El diagnóstico anterior a la corrección del monitor es una ejecución separada. Siguen faltando archivos individuales del ejecutor. |

La proyección indicadores.json enlaza cada puesto de pares con su archivo mediante SHA-256. Los ID de caso permiten emparejar sin redistribuir requisitos, anotaciones o respuestas.

La matriz histórica emplea la semilla global 42 de `paper/supplementary/evidencias/runs/benchmark-definitivo/protocolo.json`. El selector histórico de `scripts/analyze_benchmark.py` exige esas opciones a todas las repeticiones y fija tres como objetivo.

En los cuatro JSON de `campana-presupuesto-{1536,3072}/runs`, PostgreSQL figura como `not_run`. En ambos bloques el registro 1 (pedidos) indica `inconsistent_primary_key`. En citas, el registro 2 indica `ollama_output_limit` a 1536 y `ollama_timeout` a 3072. En RSchema, los registros 1 y 13 tienen DDL aprobado, 3FN válida y cero atributos o dependencias omitidos, con `lossless_join=false`. Los otros 29 DDL aprobados también superaron la auditoría local.

En preliminar-tres-modelos, los JSON 27 y 33 corresponden a los límites de salida de Llama Single en frío (pedidos y citas). En pedidos, los JSON 25 (calidad) y 26 (precarga) registran PK incompatible. Los intentos de calidad de los dos bloques de presupuesto se identifican por separado arriba. Las diferencias de Llama Multi entre precarga y frío son 101,043 − 100,241 s en citas y 160,668 − 92,585 s en pedidos.
