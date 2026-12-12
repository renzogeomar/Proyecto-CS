# Cierre del piloto complementario V2 — fase 06

**Corte:** 9 de diciembre de 2026. Se leyeron los archivos originales `runs/revision-v2/piloto-complementario-real-local-v1/` a `v4/`, que comparten SHA-256 de plan `c720a7451631a2728d4e5ac315b12ad35cd22fa5fd8558bcd3d8a654ee9fa4c2`. El reanálisis derivado, sin inferencias, está en `runs/revision-v2/piloto-complementario-analisis-v2/`. Los originales no se modificaron. La muestra consiste en **seis condiciones, ocho registros de ejecución y dos incidencias previas de Qwen 9B sin inferencia**.

| Condición | Carpeta seleccionada | Diseño s | Tokens salida | Estado final |
|---|---|---:|---:|---|
| Qwen 4B Single | v1 | 21.610 | 792 | aceptado |
| Qwen 4B Multi | v1 | 34.630 | 1157 | aceptado |
| Qwen 9B Single | v2 | 68.881 | 689 | aceptado |
| Qwen 9B Multi | v2 | 108.479 | 1026 | aceptado |
| DeepSeek estándar Multi | v4 | 1367.678 | 12873 | aceptado |
| DeepSeek raw-prefill Multi | v2 | 96.868 | 956 | aceptado |

La selección para la **estimación de duración** toma el primer registro aceptado con DDL compilado por condición fija, nunca el más rápido. No produce una tasa de éxito generalizable: es un único caso de matrícula, con una semilla. Los seis seleccionados tienen equivalencia lógica de DF, precisión/cobertura de FK derivadas 1.0, atributos completos y auditoría 3FN, preservación y unión sin pérdida aprobadas. `pk.status=reference_absent`: la referencia de este piloto no contenía una lista independiente de PK esperadas. Los seis DDL se compilaron; **ninguno de estos seis se ha ejecutado en PostgreSQL**.

## Tres registros de DeepSeek estándar Multi

| Registro | Diseño s | Clasificación correcta | Evidencia |
|---|---:|---|---|
| v2 | 1257.325 | cancelación manual | Analyst y dictionary terminaron; coder fue interrumpido. Las cinco DF del analyst son recuperables: precisión y cobertura literal y por implicación 1.0, equivalencia verdadera. No existe diseño final aceptado. |
| v3 | 1.560 | cancelación automática por `sustained_swap_pressure` | Tres ciclos del monitor, cero tokens. El mensaje genérico histórico de cancelación por usuario no identifica el origen. |
| v4 | 1367.678 de diseño; 1388.914 total | aceptado | Analyst 566.637 s/5297 tokens, dictionary 600.715 s/5458, coder 200.325 s/2118; los tres `done_reason=stop`. |

La recuperación del analyst en v2 puntúa **extracción**, no calidad del diseño final, aceptación formal ni ejecución SQL. El clasificador derivado registra cancelación manual, automática, timeout y ausencia de predicción por separado. Las ejecuciones futuras guardarán `cancellation_origin` y `cancellation_reason`; los JSON históricos permanecen intactos.

El equipo fue reiniciado antes de v4 y la memoria inicial era distinta. Un único par de intentos no permite atribuirle causalidad al reinicio. En v4 el contexto efectivo fue 16384, el monitor registró 2165 ciclos sin errores y RAM disponible mínima 8481.78125 MiB; swap máximo 0 MiB. El CSV tiene 4330 **filas por PID**, equivalentes a 2165 **instantes de muestreo**. Picos: RAM global usada 6670.855 MiB, VRAM global 4755 MiB, utilización GPU global 84 %, RSS máximo de una fila PID 5143.703 MiB y memoria GPU de una fila PID 4702 MiB. No son medidas exclusivas del modelo salvo las columnas por PID. El intervalo muestreado fue 1367.260 s (99.97 % del tiempo de diseño), con brecha máxima 0.680 s. Mediana del costo de una muestra: 130.247 ms; suma 284.241 s (20.78 % del tiempo de diseño). Esta suma mide trabajo de monitoreo y **no cuantifica** su efecto causal en la latencia de inferencia. Debe calibrarse antes de afirmar comparaciones finas de rendimiento.

## Integridad, SQL y estimación

La comprobación V1 conserva 68 ID y 408 hashes. Evidencia local previa aportada por el investigador: suite 161 aprobadas/25 omitidas/144 subpruebas, PostgreSQL 18.7, SQL histórico 22/22 y DeepSeek raw Single 16/16. Los seis DDL aceptados se extrajeron en `runs/revision-v2/piloto-complementario-ddl-v1/`: cinco SHA distintos. Qwen 9B Multi y DeepSeek raw-prefill Multi comparten el mismo SQL, SHA `1a0d2b9b71c6cde44998b5eb35a64ddecbd3c6154b7b01f0bbfcc294b592268f`. Las FK compiladas coinciden con las derivadas. Hay 75 operaciones sintéticas preparadas, sin resultado PostgreSQL nuevo. Ver [guía SQL](GUIA_VALIDACION_SQL_COMPLEMENTARIA_V2.md).

La extrapolación descriptiva de un caso por perfil y modo, multiplicado por 18 diseños futuros, da **12.1730 h de diseño** y **0.5745 h de preparación**, total **12.7476 h**. Incluye dos puestos DeepSeek Single históricos en frío; el estándar Single 8192 fue rechazado formalmente. `runs/revision-v2/estimacion-fase06-v1.json` separa escenarios 1×, 1.5× y 2×, precargas, SQL y ablación hipotéticos, rendimiento y sensibilidad. El máximo presupuestado de los 144 diseños es 72 h de diseño (`144 × 1800 s`), sin precargas, SQL, pausas ni otros bloques. Ninguna cifra estima con precisión la dificultad de los seis casos externos o Multi en ellos.

El piloto complementario no entra en los denominadores de calidad. La campaña histórica incompleta y su corte V1 se conservan como series distintas; el cambio de protocolo debe justificarse explícitamente ante el revisor. No se ejecutó nueva inferencia, PostgreSQL, ablación ni campaña en esta fase.
