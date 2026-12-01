# Inventario de evidencias del artículo

## Corte y trazabilidad

El corte del 30 de noviembre de 2026 contiene 68 diseños registrados y finalizados en la revisión `f6bba9deae2b36911f796329687e200912bf3325`. La primera repetición contiene 48 combinaciones balanceadas. La segunda contiene 20 combinaciones. La interrupción siguiente queda fuera del denominador.

- [Manifiesto de pertenencia](../data/corte_68.json) con los hashes de los estados seleccionados.
- [Hashes de 408 archivos](sha256_archivos.json) correspondientes a seis evidencias por ejecución.
- [Protocolo público](../data/protocolo_publico.json) con revisión, hashes y parámetros.
- [Datos consolidados](../data/resultados_consolidados.csv) con una fila por diseño.
- [Exclusiones](exclusiones.csv) y [sus hashes](sha256_exclusiones.json).
- [Copias de evidencias seleccionadas](../supplementary/evidencias/runs/benchmark-definitivo/) cotejadas byte a byte con los archivos originales.

La fuente de pertenencia es `runs/benchmark-definitivo/repeticion-*/<puesto>/estado.json`, con `state=recorded`. Para cada puesto se contrasta el resumen del estado con el CSV y con el JSON de diseño. Las copias de `evidencia/` se cotejan contra `original_evidence` en `runs/fase1-mediciones/` cuando esa ubicación está disponible. La coincidencia de contenido evita contar ambas copias. El conjunto incorpora los fallos finalizados.

## Correspondencia de afirmaciones

| Contribución o resultado | Evidencia y comprobación |
| --- | --- |
| Extracción de atributos, DF, entidades y relaciones | [agents.py](../../src/modelador/agents.py), contratos y funciones de agentes |
| Single, Multi, tipos y validaciones por etapas | [pipeline.py](../../src/modelador/pipeline.py), `_design_single`, `_design_multi`, `_retry_stage` |
| Cubierta, síntesis, claves, proyección, chase | [core.py](../../src/modelador/core.py), contrastado con [pruebas del chase](../../tests/test_lossless_join.py) y [límites](../../tests/test_core_limits.py) |
| Identificadores, FK, claves alternativas, índices y ciclos | [sql.py](../../src/modelador/sql.py), [ADR 006](../../docs/architecture/adr/006-ddl-relacional.md), [regresiones DDL](../../tests/test_relational_ddl.py) |
| Ejecución y reversión del DDL | [postgres.py](../../src/modelador/adapters/postgres.py), campos `postgres` de cada diseño |
| Definición de éxito y cotejo literal de DF | [evaluation.py](../../src/modelador/evaluation.py), `score`, y [pruebas de éxito](../../tests/test_experimental_success.py) |
| Diferencia entre perfiles DeepSeek | [ollama.py](../../src/modelador/adapters/ollama.py), `ask`, endpoint y prefijo raw, más opciones efectivas en las trazas |
| Límites de salida y detección de degeneración | [ollama_structure.py](../../src/modelador/adapters/ollama_structure.py), [ollama_budget.py](../../src/modelador/adapters/ollama_budget.py), [ADR 008](../../docs/architecture/adr/008-limites-de-generacion-ollama.md) |
| Identidad del código, prompts y casos | [provenance.py](../../src/modelador/provenance.py), protocolo y 68 archivos provenance |
| Casos y DF esperadas | [reference.json](../../experiments/cases/reference.json), copia en el suplemento |
| Preparación cold/warm y recursos | [measure_ollama.py](../../scripts/measure_ollama.py), `prepare_model`, `sample`, y experiment/resources de cada puesto |
| Orden, pausa y comprobaciones | [orquestador archivado](../../runs/configuracion-experimental/ejecutar_matriz_3fn.py), `plan`, `preflight`, `verify_evidence` |
| Hardware y software registrados | [entorno.txt](../../runs/configuracion-experimental/entorno.txt), metadatos de residencia y recursos. La versión del servidor PostgreSQL no consta |
| Fallo de preparación Qwen 9B | [incidencia](../../runs/benchmark-incidencias/02-qwen9b-20261129_233224/estado.json), `setup_error` en su experiment.json. Ningún diseño completado |
| Interrupción manual | [estado incompleto](../../runs/benchmark-definitivo/repeticion-2/21-deepseek-raw-citas_clinica-multi-warm/estado.json), `KeyboardInterrupt` |
| Trazas de fallos de la matriz | [tabla de fallos](../tables/fallos.csv) y rutas originales por fila |
| Éxitos 32/48 y 11/20 | [resumen estadístico](../data/resumen_estadistico.json) y [tabla](../tables/exito.tex), reconstruidos por scripts |
| Cotejo de respuestas rechazadas | [semántica adicional](../data/semantica_adicional.csv), calculada desde `trace.output`, sin alterar métricas originales |
| Persistencia e interfaz | [db.py](../../src/modelador/webapp/db.py), [jobs.py](../../src/modelador/webapp/jobs.py), [main.py](../../src/modelador/webapp/main.py), [ADR 005](../../docs/architecture/adr/005-persistencia-diseno-web.md) |
| Controles web y despliegue | [auth.py](../../src/modelador/webapp/auth.py), [isolation.py](../../src/modelador/webapp/isolation.py), [Dockerfile](../../Dockerfile), [render.yaml](../../render.yaml), [ADR 007](../../docs/architecture/adr/007-seguridad-despliegue.md) |

El [mapa de archivos y símbolos](mapa_codigo.json) identifica los módulos, pruebas, scripts y documentos inspeccionados con sus hashes. La comprobación formal adicional carga únicamente la copia de `core.py` y audita los 43 artefactos completados. No conecta a PostgreSQL ni ejecuta inferencias.

## Series históricas y antecedentes

Se consultaron [README](../../README.md), [plan](../../PLAN_DESARROLLO.md), [protocolo Ollama](../../docs/experiments/ollama.md), [estabilización](../../docs/estabilizacion.md) y [arquitectura](../../docs/architecture/README.md). El código actual resuelve imprecisiones de documentos antiguos, por ejemplo la validación usa psycopg y el codificador propone tipos.

[avance.tex](../../docs/article/avance.tex) y [avance.pdf](../../docs/article/avance.pdf) documentan un piloto anterior con qwen3:4b y proporcionan autoría y afiliación. Se conservaron como antecedentes. La plantilla de [docs/research/templates](../../docs/research/templates/) contiene IEEEtran de conferencia. Se reutiliza la clase original sin cambiar márgenes.

Los registros de [fase2-core](../../runs/fase2-core/) miden operaciones del núcleo sobre datos sintéticos y otro hash. Se utilizan para entender límites, con exclusión de la campaña de modelos. Las mediciones históricas de [fase1-mediciones](../../runs/fase1-mediciones/) se incorporan únicamente a través de referencias explícitas de la matriz definitiva. `runs/fase4-render/` no contiene evidencia experimental utilizable en el entorno inspeccionado. Las pruebas funcionales web y OpenRouter descritas en el plan quedan fuera de los 68 diseños.

Los commits de estabilización `ab09f09`, `0fe2a50` y `cba002e` anteceden al merge `11f116e`. La revisión experimental `f6bba9d` incorpora compatibilidad de Render. Los 68 JSON apuntan a esa revisión. El script externo vigente queda archivado en configuración experimental, por lo que se pudo inspeccionar esa copia sin depender del archivo del directorio personal.

## Hallazgos de calidad

- Los 408 hashes de evidencia coinciden. Los 68 identificadores y combinaciones por repetición son únicos.
- Cada una de las 48 celdas principales está presente. La segunda repetición aporta 16 diseños de pedidos y cuatro de citas Multi-cold.
- Se conservaron 5466 muestras. CPU tiene 5444 valores numéricos y 22 ausencias, todas en la primera lectura. RAM, GPU y VRAM tienen 5466 valores cada una.
- Dos primeras lecturas de CPU registran 100 % tras 0,001 s. El máximo original permanece en el consolidado. La tabla principal y el gráfico de recursos usan CPU desde la segunda lectura en todas las ejecuciones.
- El máximo intervalo de muestreo es 1,002 s. El monitor cubre el proceso y la validación DDL, con duración distinta del cronómetro del diseño.
- Los errores sin código conservan el campo vacío. La categoría `missing_attributes_and_dependencies` es un rótulo analítico adicional respaldado por la auditoría.
- En los rechazos, `inferred_3nf`, precisión y cobertura pueden faltar en las métricas originales. Los campos `local_*` y el archivo de semántica adicional hacen explícito el cálculo disponible.
- Las 43 ejecuciones integrales pasan también el chase local y de referencia. Esa comprobación observada no redefine la fórmula histórica de éxito integral.
