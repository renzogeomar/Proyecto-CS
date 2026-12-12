# Configuración experimental por estudio

Los digests identifican artefactos de Ollama. Las fichas de los fabricantes describen la familia de origen.

| Modelo local | Cuantización | Digest SHA-256 |
|---|---|---|
| qwen3.5:4b | Q4_K_M | d8b0f5e9760cd1682034f292d7ef72ec46f432149be0df7574bf2d6e92e38c04 |
| qwen3.5:9b | Q4_K_M | 56671c2ab9385f9cfcb404638e32cd62d88e3501d44822208363c010179a3c90 |
| deepseek-r1:8b | Q4_K_M | 6995872bfe4c521a67b32da386cd21d5c6e819b6e0d62f79f64ec83be99f5763 |
| llama3.1:8b-instruct-q4_K_M | Q4_K_M | 46e0c10c039e019119339687c3c1757cc81b9da49709a3b3924863ba87ca666e |
| gemma3:4b-it-q4_K_M | Q4_K_M | 68ceab7e468a31c988b44d5a4984a0e21f58c4f7158c6ce29c1804babac38df7 |
| ministral-3:3b-instruct-2512-q4_K_M | Q4_K_M | f04aa1c738f64e13c625b82ae92504fc0260fa6723b509ed1ece0fa188179b1d |

| Bloque de pares | Modelo | Contexto / salida por llamada / semilla / temperatura |
|---|---|---|
| campana-presupuesto-1536 | llama3.1:8b-instruct-q4_K_M | 4096 / 1536 / 42 / 0.0 |
| campana-presupuesto-3072 | llama3.1:8b-instruct-q4_K_M | 4096 / 3072 / 42 / 0.0 |
| campana-rschema-muestra | qwen3.5:4b | 4096 / 1536 / 42 / 0.0 |
| campana-rschema-muestra | qwen3.5:9b | 4096 / 1536 / 42 / 0.0 |
| campana-rschema-muestra | gemma3:4b-it-q4_K_M | 4096 / 1536 / 42 / 0.0 |
| campana-rschema-muestra | llama3.1:8b-instruct-q4_K_M | 4096 / 1536 / 42 / 0.0 |
| campana-rschema-muestra | ministral-3:3b-instruct-2512-q4_K_M | 4096 / 1536 / 42 / 0.0 |
| campana-semillas | qwen3.5:4b | 4096 / 1536 / 11 / 0.3 · 4096 / 1536 / 23 / 0.3 |
| campana-semillas | qwen3.5:9b | 4096 / 1536 / 11 / 0.3 · 4096 / 1536 / 23 / 0.3 |
| campana-semillas | gemma3:4b-it-q4_K_M | 4096 / 1536 / 11 / 0.3 · 4096 / 1536 / 23 / 0.3 |
| campana-semillas | llama3.1:8b-instruct-q4_K_M | 4096 / 1536 / 11 / 0.3 · 4096 / 1536 / 23 / 0.3 |
| campana-semillas | ministral-3:3b-instruct-2512-q4_K_M | 4096 / 1536 / 11 / 0.3 · 4096 / 1536 / 23 / 0.3 |
| preflight | qwen3.5:4b | 4096 / 1536 / 42 / 0.0 |
| preliminar-gpu-libre-20261206 | qwen3.5:4b | 4096 / 1536 / 42 / 0.0 |
| preliminar-gpu-libre-20261206 | qwen3.5:9b | 4096 / 1536 / 42 / 0.0 |
| preliminar-tres-modelos | gemma3:4b-it-q4_K_M | 4096 / 1536 / 42 / 0.0 |
| preliminar-tres-modelos | llama3.1:8b-instruct-q4_K_M | 4096 / 1536 / 42 / 0.0 |
| preliminar-tres-modelos | ministral-3:3b-instruct-2512-q4_K_M | 4096 / 1536 / 42 / 0.0 |

Los bloques de pares utilizaron Ollama 0.40.22. Las filas se extrajeron de run.ollama_options y se cotejaron los digests de preparation. La unidad de presupuesto es la llamada.

| Otros estudios | Modelos y versiones | Semilla, temperatura y presupuestos |
|---|---|---|
| Histórico A | Qwen 4B, Qwen 9B y DeepSeek 8B estándar/raw del catálogo. Ollama 0.40.17, revisión f6bba9d | 42, 0, contexto 4096, salida 1536, 300 s por llamada; hasta 900 s y 24 576 tokens por diseño. |
| Síntesis con DF fijas | Misma propuesta Single que el piloto de cinco modelos | Transformación determinista retrospectiva, sin tokens adicionales. |
| Piloto DeepSeek Single de 1800 s | DeepSeek 8B del catálogo, Ollama 0.40.17, matrícula, inicio cold | 42, 0,2, top_p 0,9, contexto 16 384, salida 1536 u 8192, think=false, cero reintentos JSON. Presupuesto total 3072 o 16 384. |
| Complementario DeepSeek Multi | Mismos pesos y Ollama 0.40.17 | 42, 0,2, top_p 0,9, contexto 16 384, salida 8192 por llamada, 1800 s y think=false. |
| SchemaAgent, reintento | Qwen 4B del catálogo, Ollama 0.40.22, upstream 5eda099 | Protocolo del manifiesto: 42, 0, salida 1536, 300 s por llamada, 1200 s por diseño. Contexto efectivo sin verificar en los dos JSON. |
| PostgreSQL | Motor 18.7 en validaciones locales con fixtures | Se reutilizaron DDL archivados. La ejecución SQL carece de parámetros de muestreo del modelo. |
| Campaña externa corregida | Qwen 4B, Qwen 9B y DeepSeek estándar | En los ID secundarios aparecen las semillas 11, 42 y 73 de Qwen y 11 de DeepSeek. La ausencia de los registros completos impide verificar por puesto la configuración efectiva y los digests. |
