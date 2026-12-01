# Diccionario de datos

Cada fila de [resultados_consolidados.csv](resultados_consolidados.csv) representa un diseño registrado. Los bool se serializan como `True` y `False`. Un campo vacío representa un valor ausente o indeterminado, nunca un cero imputado. La columna `status`, la disponibilidad de auditoría y los estados de agentes permiten distinguir sus motivos.

| Campos | Interpretación |
| --- | --- |
| `run_id`, `repetition`, `configuration`, `model`, `profile`, `case`, `mode`, `load_state` | Identidad del experimento. `standard` corresponde al perfil vacío original. `load_state` representa residencia cold/warm |
| `seconds` | Tiempo del diseño en segundos, previo a validación PostgreSQL |
| `load_seconds`, `prompt_eval_seconds`, `generation_seconds` | Suma de tiempos reportados entre llamadas, en segundos |
| `first_chunk_seconds`, `first_response_seconds` | Primera llamada. Primer fragmento de cualquier canal y primer fragmento de respuesta final, respectivamente. La segunda medida falta si solo hubo razonamiento |
| `input_tokens`, `output_tokens`, `thinking_chars`, `response_chars` | Sumas reportadas entre llamadas. Los tokens de salida incluyen razonamiento |
| `generation_success`, `structural_success`, `ddl_success`, `integral_success` | Campos originales de `score`. Se describen en el artículo |
| `schema_success`, `success` | Campos históricos del evaluador, relativos a la referencia. Conservados sin redefinición |
| `agents_completed`, `coder_status`, `agents_json` | Finalización y estado de roles. Single usa `not_applicable` para el codificador |
| `fd_precision`, `fd_recall` | Cotejo literal, dependientes unitarios y determinantes ordenados. Ausentes en resultados rechazados antes de `score` completo |
| `inferred_3nf`, `gold_3nf`, `lossless_join` | Métricas originales local/referencia/chase. `valid_3nf` también exige PK candidata |
| `local_audit_available`, `local_3nf`, `local_lossless`, `local_preservation` | Auditoría disponible en artefacto o traza rechazada. Preservación se calcula como lista de DF no preservadas vacía |
| `local_missing_attributes`, `local_unpreserved` | Listas JSON originales, vacías si la propiedad está satisfecha |
| `reference_preservation`, `reference_lossless` | Derivados de la auditoría de referencia almacenada, cuando existe |
| `postgres_status` | `passed` o `not_run` en este corte. `not_run` no significa DDL ejecutado y rechazado |
| `cpu_percent_*`, `gpu_percent_*` | Media y máximo de porcentajes globales registrados, rango 0–100. CPU agregado del sistema, no suma hasta 1600 % |
| `ram_used_mib_*`, `vram_used_mib_*` | Media y máximo en MiB. Las tablas convierten MiB/1024 a GiB |
| `cpu_after_first_*` | Media, máximo y n después de excluir la primera lectura de cada ejecución. Se evita usar como pico estable un intervalo inicial de 0–1 ms |
| `*_n`, `resource_samples` | Observaciones numéricas válidas por variable y filas del monitor |
| `resource_duration`, `resource_max_gap_seconds` | Cobertura temporal entre primera y última muestra, y máximo intervalo consecutivo |
| `ram_total_mib`, `vram_total_mib` | Memoria total visible por el sistema y la GPU |
| `error_code`, `error`, `failure_category`, `done_reasons` | Código y mensaje originales, categoría adicional y motivos por llamada. `none` en categoría expresa ausencia de fallo integral |
| `git_commit`, `code_sha256`, `prompts_sha256`, `cases_sha256`, `model_digest` | Identidad reproducible de los artefactos |
| `options_json`, `limits_json`, `ollama_version`, `evidence` | Configuración efectiva, versión y ruta del JSON fuente |

[semantica_adicional.csv](semantica_adicional.csv) conserva los prefijos `posthoc_*`. Usa las DF y tablas de la respuesta Single rechazada para un cotejo adicional. No sustituye campos del benchmark. Para DeepSeek estándar, `available=False` y las métricas semánticas permanecen vacías.

[intentos.csv](intentos.csv) conserva los tiempos y contadores por llamada. Los sumatorios por diseño pueden superar el límite individual de 1536 tokens cuando intervienen varios agentes.

Las estadísticas usan desviación estándar muestral con divisor n−1. Para n=1, desviación e IQR quedan vacíos. Los cuartiles usan interpolación inclusiva de `statistics.quantiles`. Las medias de recursos agregadas por modelo dan igual peso a cada diseño. Los datos por muestra conservados permiten reconstruir otras ponderaciones.
