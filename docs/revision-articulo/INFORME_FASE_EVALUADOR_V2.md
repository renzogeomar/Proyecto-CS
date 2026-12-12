# Informe de la fase de evaluador V2

**Corte analizado:** 68 ejecuciones de V1 asociadas a `f6bba9deae2b36911f796329687e200912bf3325`. **Evaluador:** `2.0.0`. Los resultados completos, con fecha UTC y SHA-256, están en `runs/revision-v2/reanalisis-v1/`. Ninguna inferencia nueva se ejecutó. El HEAD de `revision-articulo-v2` es distinto del commit histórico.

## Archivos de implementación

- [`evaluation_v2.py`](../../src/modelador/evaluation_v2.py): métricas literales y lógicas de DF, extremos FK, recuperación de trazas Single rechazadas, síntesis y contrato con insumos congelados.
- [`reanalyze.py`](../../scripts/revision_v2/reanalyze.py): verificación íntegra del manifiesto V1 y reanálisis de los 68 ID explícitos. Rechaza salidas fuera de `runs/revision-v2/`.
- [`test_evaluation_v2.py`](../../tests/test_evaluation_v2.py) y [`test_reanalysis_v2.py`](../../tests/test_reanalysis_v2.py): casos algebraicos, FK compuestas, ausentes, ruta segura e integridad real.
- Esta guía, [`EJECUTAR_REANALISIS_V2.md`](EJECUTAR_REANALISIS_V2.md) y el registro de progreso de la matriz.

## Integridad y unidades de análisis

Se verificaron el objeto Git del commit histórico, **68 ID únicos**, **68 estados**, **408 hashes SHA-256** y los 68 enlaces del consolidado a evidencias congeladas. R1 contiene 48 ejecuciones y 32 éxitos integrales V1; R2 contiene 20 y 11. La cifra histórica es **43/68** y no se reemplaza por una métrica nueva.

R1 aporta **24 celdas** de calidad, seis por configuración; cold y warm son dos mediciones de una misma celda. Las 24 parejas coinciden en estado, éxito integral, análisis y tablas disponibles. Los éxitos por configuración son Qwen 4B **6/6**, Qwen 9B **5/6**, DeepSeek estándar **0/6** y DeepSeek raw-prefill **5/6**: total **16/24**. Las 20 mediciones R2 coinciden con el puesto R1 correspondiente en esos campos. Son tres casos de aplicación, no 24 dominios independientes; no procede inferencia estadística de significancia a partir de estas celdas.

## Dependencias funcionales

Hay **51** propuestas con DF recuperables, incluidas respuestas Single rechazadas que permanecen etiquetadas como tales; **17** ejecuciones carecen de JSON final recuperable. Entre las 51 teorías evaluables, **47** son lógicamente equivalentes a la referencia y **4** no. Las tasas literales V1 se conservan en columnas separadas. El evaluador V2 descompone dependientes múltiples en reglas unitarias, elimina duplicados y omite trivialidades por la política de `parse_fds`; utiliza clausura para ambas direcciones. Si referencia o predicción faltan, el estado no se convierte en cero. Si ambos conjuntos son explícitamente vacíos, equivalencia verdadera y cobertura 1; la precisión literal mantiene el valor 0 de V1 y la precisión por implicación es no aplicable. La precisión por implicación depende de las reglas concretas publicadas; la equivalencia lógica no depende de la cubierta.

**Qwen 9B, pedidos_tienda, Single:** la traza rechazada infirió `customer_id → customer_name`, `{customer_id, order_id} → order_date`, `{order_id, product_id} → quantity`, `product_id → product_name` y `product_id → unit_price`. La referencia contiene además `order_id → customer_id` y `order_id → order_date`. En la traza, `order_id⁺ = {order_id}`; bajo la referencia, `order_id⁺ = {order_id, customer_id, customer_name, order_date}`. La precisión literal es **0,8**, la cobertura literal **2/3**, la precisión por implicación **1** y la cobertura por implicación **2/3**. **No hay equivalencia lógica.** La traza se puntúa para diagnóstico, sin redefinir el rechazo original como éxito.

## FK y línea base

Las 43 salidas aceptadas y compiladas contienen FK evaluables; las **43/43** coinciden estructuralmente con las expectativas históricas tras alinear tablas por PK única y respetar el orden de columnas de cada FK. Las FK analizadas en el DDL coinciden con la lista derivada en esos 43 casos. En las otras 25 ejecuciones no existe predicción FK final; las seis propuestas Single con FK recuperables solo en traza no se promovieron a diseño aceptado. La referencia V1 describe extremos por PK (`source_key`, `target_key`) y no aporta una ontología de nombres. Si en futuros casos dos tablas comparten la misma PK o la correspondencia no es única, el evaluador marca adjudicación pendiente. El resultado no prueba todas las cardinalidades del negocio ni equivale a validación experta de los nombres.

La baseline oráculo sintetizó, desde las DF de referencia, **4 tablas y 3 FK** para matrícula, **4 tablas y 3 FK** para pedidos, y **5 tablas y 4 FK** para citas. Las tres auditorías registran cobertura completa, clave candidata, 3FN, preservación y chase de unión sin pérdida. No se compiló DDL de la baseline porque no hay tipos anotados y verificados en la referencia; se dejó explícito `not_compiled_no_verified_types`. La baseline recibe las DF correctas como entrada y no interpreta lenguaje natural.

## Comparación retrospectiva

Se inspeccionaron **32** ejecuciones Single: **24** parejas recuperables y **8** no evaluables. En la auditoría relativa a las DF ya inferidas, las tablas originales cumplen 3FN en **20/24**; la síntesis determinista en **24/24**. Las cuatro correcciones locales corresponden a Qwen 9B en pedidos, cold y warm de R1 y R2. Sus DF siguen siendo incorrectas frente a la referencia: la síntesis corrige la construcción de tablas bajo esos insumos, pero no recupera la regla ausente `order_id → customer_id`. Cada pareja registra SHA-256 de atributos y DF. Este reanálisis no aísla causalmente todas las diferencias de una ablación prospectiva; el contrato futuro de prueba entrega exactamente las mismas entradas congeladas a ambas ramas y no consulta la referencia durante la construcción.

## Pruebas y límites

El 5 de diciembre de 2026 (hora de Lima), las diez pruebas específicas terminaron con **10 aprobadas**. La suite excluyendo únicamente `test_web_security.py` terminó con **122 aprobadas, 25 omitidas y 135 subpruebas aprobadas**. De las 25 omisiones, 11 corresponden a `test_webapp_postgres.py` porque no se activó su base de laboratorio. La suite completa se detuvo al iniciar `TestClient` en `WebSecurityTests.test_container_entry_reads_port_and_timeout` y se interrumpió; no se declara aprobada. Una reproducción aislada agotó 10 segundos antes de entrar al cuerpo de esa prueba. `faulthandler` situó el hilo principal esperando en `starlette.testclient.TestClient.__enter__` y el portal AnyIO en `select`. Se trata de un bloqueo del arranque del cliente de pruebas en este entorno; su causa raíz aún requiere investigación. `ruff check src scripts tests` y `git diff --check` terminaron sin errores. El comando `ruff check .` detectó **84 problemas preexistentes** en scripts históricos de `paper/scripts/`; esos scripts forman parte del corte preservado y no se modificaron.

Quedan pendientes las anotaciones y la licencia de RSchema, la revisión por especialistas de extremos FK y DF externas, y la ablación prospectiva. Las pruebas SQL con inserciones y el monitor por PID pertenecen a la fase siguiente. No se definió aún un éxito integral V2 para RSchema.

Para compartir, empaquetar este informe, la guía, la matriz, los nuevos scripts y pruebas, y las tablas CSV/JSON/Markdown de `runs/revision-v2/reanalisis-v1/` tras una revisión de contenido. Excluir `.env`, claves, credenciales, volcados de bases de datos, trazas privadas y cualquier evidencia V1 que no tenga permiso de distribución.
