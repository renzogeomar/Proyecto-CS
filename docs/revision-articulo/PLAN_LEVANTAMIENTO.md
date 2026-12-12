# Plan técnico para levantar la revisión mayor

## Decisión de arquitectura experimental

La revisión se resolverá mediante un **protocolo V2 independiente** y una edición nueva del artículo. La aplicación publicada conserva su flujo actual durante la campaña. El corte V1 de 68 ejecuciones sigue anclado a `f6bba9deae2b36911f796329687e200912bf3325`, con sus hashes, denominadores y definiciones. La [matriz de observaciones](MATRIZ_OBSERVACIONES.md) define la aceptación por código y el [protocolo V2](PROTOCOLO_EXPERIMENTAL_V2.md) establece las unidades de análisis. Las pruebas experimentales V2 usarán un directorio nuevo y manifiestos que nunca apunten a salidas V1 como destino de escritura.

La campaña inicial propuesta comprende 288 diseños de calidad sobre doce casos externos, cuatro configuraciones, dos arquitecturas y tres semillas. Se agregan 144 mediciones de rendimiento sobre tres casos preseleccionados y hasta 72 condiciones de sensibilidad DeepSeek. Estas cantidades describen un máximo planificado, sujeto a un piloto de recursos anterior al registro definitivo. Los 68 diseños históricos siguen siendo un bloque descriptivo separado. Bajo los tres casos originales, las 48 duraciones de diseño de la primera repetición sumaron aproximadamente 1,05 horas. Los requisitos externos y presupuestos mayores pueden cambiar sustancialmente ese tiempo. [Consolidado histórico](../../paper/data/resultados_consolidados.csv).

## Fase 0. Congelar V1 y preparar aislamiento

**Trabajo de Codex.** Registrar commit, 68 ID y SHA-256 de las 408 piezas del manifiesto. Crear un directorio o worktree de investigación V2 y scripts con rutas de salida nuevas. Añadir una prueba de solo lectura que detecte cambios en el manifiesto, sus archivos y las cifras históricas. Registrar versión de evaluador para que V1 y V2 no compartan columnas ambiguas.

**Archivos de referencia.** [`corte_68.json`](../../paper/data/corte_68.json), [`sha256_archivos.json`](../../paper/evidencias/sha256_archivos.json), [`consolidar_resultados.py`](../../paper/scripts/consolidar_resultados.py), [`benchmark_provenance`](../../src/modelador/provenance.py), [`ejecutar_matriz_3fn.py`](../../runs/configuracion-experimental/ejecutar_matriz_3fn.py). El orquestador antiguo exige el commit V1 y no es la base ejecutable directa de V2.

**Aceptación.** El verificador V1 confirma 68 registros, 48 de R1, 20 de R2, 43 éxitos históricos y 408 hashes. La prueba V2 falla ante una ruta de salida que coincida con V1 o ante una alteración de sus archivos. El investigador guarda una copia del ZIP original y su SHA-256.

## Fase 1. Cerrar fuentes, casos y anotaciones

**Trabajo de Codex.** Fijar el commit público de RSchema y ambos hashes JSONL. Implementar un importador de lectura que una por ID los 381 pares con DDL, aplique filtros técnicos, produzca orden determinista estratificado y registre exclusiones. Crear un catálogo reversible de nombres originales y `snake_case`, con comprobación de duplicados, claves y extremos FK. Preparar formularios de anotación ciega y un informe de acuerdo.

**Archivos previstos.** Nuevos `scripts/revision_v2/importar_rschema.py`, `experiments/revision_v2/casos_manifest.json` y pruebas de importación. [`reference.json`](../../experiments/cases/reference.json) permanece como evidencia histórica. El módulo de inferencia seguirá recibiendo únicamente los requisitos originales del caso.

**Acción del investigador y especialistas.** Confirmar las condiciones de licencia o solicitar permiso antes de redistribuir textos/anotaciones. Dos especialistas revisan doce casos y suplentes en orden predefinido, adjudican DF, PK, FK, reglas de inserción y ambigüedades antes de generar cualquier respuesta. El investigador aprueba el manifiesto fechado.

**Aceptación.** Doce ID externos y sus hashes quedan congelados. Cada transformación de nombre es reversible. La selección y cualquier sustitución se explican sin consultar resultados de modelos. Las DF externas tienen evidencia textual y revisión independiente. Si faltan anotaciones o permiso de redistribución, el informe indica el subconjunto evaluable y el anexo público contiene solo identificadores y resultados propios. [Viabilidad de RSchema](VIABILIDAD_RSCHEMA.md).

## Fase 2. Construir métricas y líneas base sin inferencia

**Trabajo de Codex.** Añadir un evaluador V2 separado que use [`closure`](../../src/modelador/core.py) para implicación bidireccional, mantenga el cotejo literal de [`score`](../../src/modelador/evaluation.py) y puntúe FK por extremos completos. Versionar las definiciones, denominadores, ausentes y alineación de nombres. Crear una línea base de síntesis desde DF expertas y una segunda rama que sintetice desde las DF ya inferidas en salidas recuperables. Preparar el contrato experimental que compare tablas LLM y síntesis sobre las mismas DF.

**Archivos previstos.** Nuevos `src/modelador/evaluation_v2.py` o módulos de análisis bajo `scripts/revision_v2/`, pruebas específicas de clausura, FK, alineación y baseline. Reutilizar [`synthesize_3nf`](../../src/modelador/core.py), [`audit_model`](../../src/modelador/core.py) y [`compile_ddl`](../../src/modelador/sql.py). Modificar [`pipeline.py`](../../src/modelador/pipeline.py) y [`agents.py`](../../src/modelador/agents.py) solo en el harness experimental si el contrato de tablas lo requiere. Mantener las rutas web existentes fuera del experimento.

**Pruebas.** Cubiertas de DF equivalentes con distinto texto, implicación unilateral, atributos fuera del universo, FK compuestas, FK faltantes y sobrantes, caso sin FK, nombres de tabla distintos y datos de referencia ausentes. Verificar que el caso Qwen 9B de pedidos se clasifique según clausuras reales. Ejecutar la suite existente y comprobar que ningún cambio V2 altera la puntuación V1 ni el comportamiento web por sus entradas normales.

**Aceptación.** El informe ofrece simultáneamente métricas literales y lógicas, con estado no evaluable cuando faltan referencias. La baseline registra tanto propiedades formales como limitaciones semánticas. Las ramas de ablación comparten exactamente atributos y DF de entrada, identificados por hash. Los 68 JSON originales conservan su contenido y sus métricas históricas.

## Fase 3. Instrumentar laboratorio aislado

**Trabajo de Codex.** Crear un orquestador V2 con plan preinscrito, control de orden, semillas, temperatura, contexto, presupuesto, límites y política de reintento. Guardar intentos completos y fallos. Extender el monitor de [`measure_ollama.py`](../../scripts/measure_ollama.py) mediante proceso hijo o monitor V2 separado, con árbol de PID, RSS/CPU, memoria GPU por PID y datos globales. Crear un ejecutor de inserciones SQL que reutilice la validación de DDL, se conecte solo a una base de laboratorio y revierta cada caso. Los scripts no usarán `DATABASE_URL` de producción.

**Pruebas.** Simular interrupciones, reanudación, repetición de ID, desajuste de hash, OOM, GPU sin métricas por PID, PID reciclado, muestras faltantes, FK cíclicas y fallos de inserción. Las pruebas SQL comprobarán aceptación y rechazo esperados, aislamiento y limpieza. La validación de seguridad rechazará destinos de producción y SQL libre que no proceda de los casos aprobados.

**Aceptación.** Cada diseño queda asociado a una única celda del plan. Un reinicio no borra ni duplica evidencias. El monitor distingue medidas por PID de medidas globales y declara cobertura. El ejecutor solo utiliza PostgreSQL de laboratorio con transacción reversible. La suite anterior continúa aprobada.

## Fase 4. Piloto de viabilidad y congelación del protocolo

**Trabajo de Codex.** Preparar comprobaciones read-only de versiones, digests, espacio, memoria, servidor PostgreSQL, tokenización del requisito más largo y opciones efectivas. Ejecutar únicamente cuando el investigador inicie la campaña una prueba piloto pequeña y secuencial, identificada fuera del conjunto principal, para validar JSON, memoria, latencia, medición por PID y presupuesto DeepSeek.

**Acción del investigador.** Reservar el equipo sin otras inferencias, confirmar temperatura, semillas, permisos sobre RSchema y base de laboratorio. Aprobar una enmienda fechada si `num_ctx=8192`/`num_predict=4096` no cubre los doce casos o si `num_ctx=16384`/`num_predict=8192` excede la memoria. La enmienda fija un presupuesto común y los límites antes del primer resultado puntuable.

**Aceptación.** Todos los perfiles tienen condiciones y digests registrados. La viabilidad o inviabilidad del par 1536/8192 se documenta con muestras de RAM/VRAM, tokens y motivos de parada. Los pilotos permanecen excluidos de los denominadores principales.

## Fase 5. Campaña de calidad y controles causales

**Acción del investigador.** Ejecutar secuencialmente la matriz congelada de doce casos, cuatro configuraciones, dos modos y tres semillas. Registrar todos los resultados, incluidos JSON inválidos, rechazos formales y errores SQL. Mantener la precarga uniforme y las mismas condiciones por bloque. Los especialistas revisan muestras ciegas de alineación y controversias semánticas.

**Trabajo de Codex.** Supervisar el manifiesto y la integridad, calcular métricas por caso y semilla, elaborar tablas de contingencia y contrastes emparejados. Ejecutar la baseline y ablación con insumos fijados. Documentar toda desviación y no reemplazar casos según el éxito observado.

**Aceptación.** El manifiesto contiene 288 puestos clasificados como completados, fallidos o interrumpidos. El denominador distingue diseños puntuables, faltantes y exclusiones preinscritas. Se reportan por separado tablas, atributos, PK, FK, DF literal/lógica, 3FN, preservación, chase, DDL y datos SQL. Cualquier campaña incompleta se declara como tal.

## Fase 6. Rendimiento y sensibilidad

**Acción del investigador.** Ejecutar el bloque cold/warm sobre tres casos preseleccionados y la sensibilidad DeepSeek de 1536/8192 con una sola inferencia activa. Conservar las mediciones y las condiciones del equipo. Si una configuración no cabe, registrar la falla y aplicar solo la regla de enmienda ya aprobada.

**Trabajo de Codex.** Comparar latencias emparejadas dentro de la misma tarea, separar éxitos de fallos, calcular memoria/CPU por proceso y global, comprobar `done_reason`, contenido final y presupuesto consumido. No atribuir a DeepSeek una incapacidad de diseño a partir del 0/17 con 1536 tokens.

**Aceptación.** Todas las parejas cold/warm comparten caso, configuración, modo y bloque. La calidad no duplica esas parejas. Las tablas de DeepSeek distinguen efecto aislado del presupuesto de cualquier cambio simultáneo de contexto. La utilización de GPU por proceso solo aparece con fuente real.

## Fase 7. Análisis, manuscrito y revisión especializada

**Trabajo de Codex.** Generar un corte V2 nuevo y reproducible, tablas y figuras desde datos, matriz de afirmación–evidencia y una edición nueva de LaTeX. Revisar resumen, introducción, metodología, resultados, discusión y amenazas de validez. Aplicar A4, un solo resumen, `Fig. n.`, definiciones tempranas y revisión de citas. Mantener una sección histórica claramente rotulada para V1. Compilar y examinar cada página, referencias y tablas. Registrar la versión de evaluación de cada figura.

**Archivos previstos.** [`main.tex`](../../paper/main.tex), secciones de [`paper/sections/`](../../paper/sections/), [`references.bib`](../../paper/references.bib), [`verificacion_referencias.csv`](../../paper/evidencias/verificacion_referencias.csv), scripts de [`paper/scripts/`](../../paper/scripts/) en una edición V2 independiente. La edición V1 permanece disponible con su PDF y ZIP.

**Acción del investigador y especialistas.** Confirmar autoría, correo, idioma del único resumen y requisitos concretos de formato del curso o evento. Revisar la verdad de referencia, la interpretación de equivalencia, FK y datos SQL, las conclusiones y la declaración de asistencia con IA. Resolver si TOAD se incorpora como experimento registrado o se retira del texto.

**Aceptación.** El PDF informa el tamaño efectivo de muestra, los límites de cada bloque y las métricas V2 sin sobrescribir V1. `pdfinfo` confirma A4, la inspección visual muestra `Fig. n.`, hay un solo resumen y todas las citas tienen función verificable. El artículo responde explícitamente a B-C1, B-M1 a B-M6, B-m1, B-m2, A1 a A3 y a las observaciones bibliográficas/formales. Dos especialistas y la autoría firman la revisión científica de las referencias externas y de las afirmaciones principales.

## Decisiones humanas que condicionan la campaña

| Decisión | Persona | Momento límite |
|---|---|---|
| Licencia o permiso de redistribución de RSchema. | Investigador y titulares de datos. | Antes de publicar anexos con textos o referencias originales. |
| Doce casos, catálogo de nombres y DF anotadas. | Dos especialistas e investigador. | Antes de inferir en la matriz V2. |
| Presupuesto común y viabilidad de 16k de contexto. | Investigador, con piloto instrumentado. | Antes del primer puesto puntuable. |
| Comparación externa con SchemaAgent o diseños expertos. | Investigador y especialistas. | Antes de redactar la reivindicación comparativa. |
| Autoría y formato final. | Autores y docente/editor. | Antes de entregar la edición revisada. |

Los bloqueos actuales son la ausencia de DF explícitas en RSchema, la licencia de redistribución no publicada en el árbol inspeccionado, la necesidad de evaluación experta y la viabilidad aún sin comprobar del presupuesto alto de DeepSeek. La ejecución de SchemaAgent requiere resolver sus dependencias y un servicio externo. Esos límites no impiden preparar el evaluador, los instrumentos y las pruebas automatizadas de V2.
