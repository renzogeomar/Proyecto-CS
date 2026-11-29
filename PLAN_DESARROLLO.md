# Plan de desarrollo: Modelador 3FN como página web (demo para el profesor)

> **Actualización acordada, 2026-11-24:** se usará OpenRouter con un modelo
> explícito `:free` para la página y Ollama local para comparar `qwen3.5:4b`,
> `qwen3.5:9b` y `deepseek-r1:8b`. El contexto local inicial será 8192 tokens,
> configurable. Las referencias posteriores a OpenAI y a precios de pago
> describen el plan original y quedan reemplazadas por esta decisión. La
> disponibilidad y compatibilidad del modelo remoto deben verificarse antes
> de la demo. El control local por SQLite es provisional: para Render se debe
> migrar a PostgreSQL persistente y mantener reservas atómicas entre procesos.

## Evidencia de la integración de OpenRouter

**2026-11-25, hora de Lima.** `inclusionai/ling-3.2-flash:free` devolvió HTTP
429 en ambos modos. Posteriormente, `baidu/ernie-5.5-flash-preview:free`
falló en `single` (9,586 s) y en el analista de `multi` (9,977 s) con el
error genérico de JSON. Las trazas originales se conservan en
`runs/fase1-openrouter-postgres/`. Se usaron 2000 tokens de salida y
`modelador_app_dev` con la migración 002. La consulta de la base confirmó
dos diseños reservados, dos intentos HTTP y cero registros de uso. El
cliente anterior leía y registraba el uso después de interpretar
`message.content`. Los JSON de esos primeros intentos carecen de
contenido, motivo de cierre y tokens.

**Prueba real aprobada con `245d7d7`.** La repetición con
`MAX_OUTPUT_TOKENS=2000` registró `content_empty`,
`finish_reason=length` y `native_finish_reason=length` en `single` y
en el analista de `multi`. El proveedor reportó 2000 tokens de salida
en ambas llamadas, con el presupuesto consumido por el razonamiento
antes de emitir el JSON final. Las trazas instrumentadas son
[`single` con 2000](runs/fase1-openrouter-postgres/design_single_20261125_220423.json)
y [`multi` con 2000](runs/fase1-openrouter-postgres/design_multi_20261125_220456.json).

Con `MAX_OUTPUT_TOKENS=4096`, el mismo ejemplo terminó con DDL validado
en PostgreSQL en ambos modos. El codificador de `multi` terminó en `ok`.

| Modo y etapa | Tiempo del diseño | Entrada | Salida | Razonamiento |
| --- | ---: | ---: | ---: | ---: |
| `single` | 14,533 s | 270 | 3354 | 2601 |
| `multi`, analista | 21,839 s en total | 225 | 1435 | 963 |
| `multi`, diccionario | | 421 | 749 | 591 |
| `multi`, codificador | | 485 | 328 | 92 |

Evidencias de éxito: [`single` con 4096](runs/fase1-openrouter-postgres/design_single_20261125_220751.json)
y [`multi` con 4096](runs/fase1-openrouter-postgres/design_multi_20261125_220859.json).
`modelador_app_dev` contiene siete filas con siete IDs de generación
distintos, incluidos los dos fallos instrumentados por longitud. Los
tokens de razonamiento son un desglose de la generación reportado por
el proveedor. Los resultados corresponden a un caso y una variante
gratuita en una ventana de prueba. La disponibilidad, la latencia y el
presupuesto necesario pueden cambiar. Se recomienda 4096 para esta
variante y se conserva 2000 como configuración del ensayo fallido.

El catálogo público confirma precio de entrada y salida cero y un
endpoint con salida estructurada para esa variante de Baidu. También
declara razonamiento obligatorio con esfuerzo `high`. Los tokens de
razonamiento cuentan dentro del presupuesto de salida.
[Endpoint de Baidu](https://openrouter.ai/api/v1/models/baidu/ernie-5.5-flash-preview:free/endpoints) · [Catálogo con capacidades](https://openrouter.ai/api/v1/models?supported_parameters=structured_outputs) · [Tokens de razonamiento](https://openrouter.ai/docs/guides/best-practices/reasoning-tokens)

Las reservas atómicas de PostgreSQL de `a1722e9` siguen activas. La
migración 003 añade el identificador de generación y los tokens totales y
de razonamiento. El uso disponible se guarda antes de validar el
contenido, incluso si el contenido falla, con una fila por generación
cuando hay identificador. Se incorpora validación local del esquema
enviado, un sondeo de un intento HTTP y trazas por intento con
`Retry-After` cuando el servicio lo envía. Los pasos reproducibles están
en [README.md](README.md).

La migración 003 se aplicó en `modelador_app_dev` y se comprobaron los
contadores originales. Pasaron 56 pruebas y 22 subpruebas con HTTP
simulado y PostgreSQL local. La suite incluyó Ollama y una comprobación
concurrente de deduplicación ante respuestas truncadas.
Una regresión real con `qwen3.5:4b` local terminó en 43,208 s y su DDL
pasó PostgreSQL. El JSON se conserva en `runs/fase1-regresion-openrouter/`.

**Pendiente.** Repetir las mediciones para estimar la variabilidad y
validar de extremo a extremo desde la web desplegada.

> Documento de trabajo para el agente de desarrollo. Léelo completo antes de tocar código.
> Plazo disponible: algo más de una semana. El plan está dimensionado a **9 días de trabajo** con un día de colchón.

## 0. Contexto y objetivo

**Qué es el proyecto.** `modelador` convierte requisitos de negocio escritos en lenguaje natural en un esquema relacional en 3FN: tablas, diccionario de datos y DDL para PostgreSQL. Un LLM propone atributos y dependencias funcionales (DF); un núcleo determinista (`core.py`) sintetiza, audita y genera el DDL. Hay dos modos: multiagente (`analyst` → `dictionary` → `coder`) y agente único (línea base experimental).

**Objetivo de esta etapa.** Una **página web desplegada en Render**, con acceso protegido por contraseña, que use un **modelo de OpenRouter `:free`** con **cuotas de uso**, guarde los diseños en una **PostgreSQL en la nube** y valide el DDL en una base **aislada y con permisos mínimos**. Solo la verá el profesor, pero debe funcionar de forma fiable durante la demostración.

**Fuera de alcance** (no lo hagas): registro abierto de usuarios, pagos, múltiples roles, SSE/WebSockets, microservicios, frontend con framework JS y paso de compilación, soporte de otros motores SQL, BCNF.

### Estado inicial del código antes de las fases 1–4

| Archivo | Qué hace | Observación relevante |
|---|---|---|
| `src/modelador/core.py` | DF, cierre, cobertura canónica, claves candidatas, proyección, síntesis 3FN, `audit_model` | Es la parte más sólida. Solo biblioteca estándar. La proyección exacta puede ser exponencial. Se mantienen 14 atributos por tabla y 30 por caso de síntesis. |
| `src/modelador/agents.py` | Prompts, esquemas JSON, validación de respuestas | Los esquemas ya usan `additionalProperties: false` y todas las claves en `required` |
| `src/modelador/pipeline.py` | `design()`, reintentos con retroalimentación, respaldo del `coder` | **Acoplado a Ollama:** `_agent` y `design()` hacen `isinstance(client, Ollama)` para pasar el esquema y el progreso |
| `src/modelador/sql.py` | `render_ddl` | Las claves foráneas se deducen con una heurística (la PK de otra tabla está contenida en las columnas de esta). No genera UNIQUE, CHECK ni índices. No protege contra palabras reservadas |
| `src/modelador/adapters/ollama.py` | Cliente con subproceso y plazo | Solo para desarrollo local en esta etapa |
| `src/modelador/adapters/postgres.py` | `validate_postgres` con `psql` | Ejecuta el DDL en una transacción con `ROLLBACK` en un esquema temporal |
| `src/modelador/web.py` | Servidor `http.server` con HTML embebido en un string | Se **reemplaza**. Los trabajos viven en memoria |
| `src/modelador/evaluation.py` | Benchmark y métricas | 3 casos sintéticos en `experiments/cases/reference.json` |
| `tests/` | 16 pruebas | Pasan con `PYTHONPATH=src`; **fallan sin instalar el paquete** |

Ejecutar las pruebas hoy: `PYTHONPATH=src python3 -m unittest discover -s tests`.

## 1. Reglas de trabajo para el agente

1. Trabaja en una rama por fase (`fase-0-base`, `fase-1-...`) y haz commits pequeños con mensaje en español o inglés, pero consistente.
2. Después de cada tarea, ejecuta las pruebas. No avances con la suite en rojo.
3. **Nunca** subas secretos al repositorio: claves de API, cadenas de conexión, contraseñas. Comprueba que `.env` esté en `.gitignore` antes del primer commit que lo toque. Entrega `.env.example` con valores falsos.
4. Mantén `core.py` sin dependencias externas. Es el núcleo que se defiende en el artículo.
5. Cada decisión de diseño no trivial va en un ADR corto en `docs/architecture/adr/` (formato de `001-organizacion-modular.md`).
6. Si una tarea marcada **[USUARIO]** bloquea tu avance, deja el resto hecho, escribe en el informe final qué falta y continúa con la siguiente tarea.
7. Prioridades: **P0** = imprescindible para la demo; **P1** = debería entrar; **P2** = solo si sobra tiempo. Si vas retrasado, recorta de abajo hacia arriba.
8. No inventes nombres de modelos ni precios de OpenAI. Todo eso va en variables de entorno que rellena el usuario.

## 2. Decisiones ya tomadas

| Tema | Decisión |
|---|---|
| LLM | OpenRouter `:free` en Render detrás de `LLMClient`. Ollama se conserva para el entorno local |
| Salida estructurada | `response_format` con JSON Schema estricto, reutilizando los esquemas de `agents.py` |
| Backend | FastAPI + Uvicorn |
| Frontend | Plantillas Jinja2 + HTMX o JavaScript simple. **Sin** React ni compilación. Un solo despliegue |
| Diagrama ER | Vista ER en la interfaz y exportación Mermaid local |
| Base de datos | PostgreSQL en la nube con dos bases separadas (ver sección 6) |
| Migraciones | Archivos `.sql` numerados y un ejecutor mínimo. Sin Alembic |
| Acceso | Una contraseña compartida y una cookie de sesión firmada |
| Despliegue | Render, Web Service desde `Dockerfile`, con despliegues posteriores manuales |

## 3. Tareas que solo puede hacer el usuario  [USUARIO]

1. Autorizar el envío de la rama al repositorio conectado con Render.
2. Crear la instancia PostgreSQL y las dos bases lógicas dedicadas,
   configurar los roles y conservar sus credenciales.
3. Elegir en el catálogo de OpenRouter una variante explícita `:free`
   compatible con salida estructurada, y guardar la clave en Render.
4. Configurar el Blueprint, los secretos y el origen público. Realizar
   la prueba real de acceso, diseño, cuotas y reinicio.
   [Comandos y pasos en Render](docs/despliegue-render.md).

## 4. Calendario

| Día | Fase | Contenido | Prioridad |
|---|---|---|---|
| 1 | 0 | Cimientos del repositorio, interfaz `LLMClient` | P0 |
| 2 | 0–1 | Cliente OpenAI, control de gasto, pruebas | P0 |
| 3 | 2 | Mejoras del modelo relacional (palabras reservadas, FKs, restricciones, nombres) | P0 / P1 |
| 4 | 2 | Diagrama ER y exportaciones | P1 |
| 5 | 3 | Backend FastAPI y persistencia | P0 |
| 6 | 3 | Frontend, edición de DF y regeneración sin LLM | P0 / P1 |
| 7 | 4 | Autenticación, Docker, rol de validación, despliegue en Render | P0 |
| 8 | 5 | Benchmark ampliado con la API y evidencia para el artículo | P1 |
| 9 | 6 | Guion de la demo, README, pruebas finales | P0 |
| 10 | — | Colchón | — |

---

## Fase 0. Cimientos (Día 1)  [P0]

### 0.1 Que las pruebas corran sin instalar el paquete
- Añade a `pyproject.toml` una sección de pytest con `pythonpath = ["src"]` y `testpaths = ["tests"]`, o equivalente.
- Mantén compatibilidad con `python -m unittest discover -s tests`.
- **Criterio de aceptación:** en un clon limpio, `pytest` y `python -m unittest discover -s tests` pasan las 16 pruebas actuales.

### 0.2 Dependencias opcionales
En `pyproject.toml`, `dependencies = []` se mantiene vacío para el núcleo y se añaden extras:
- `[web]`: `fastapi`, `uvicorn[standard]`, `jinja2`, `python-multipart`, `itsdangerous`, `psycopg[binary]`, `httpx` (o el SDK oficial de `openai`).
- `[dev]`: `pytest`, `ruff`.
- Crea `requirements.txt` generado desde el extra `[web]` para el Docker.
- **Criterio:** `pip install -e .[web,dev]` funciona y `modelador --help` sigue funcionando sin los extras web.

### 0.3 Calidad mínima
- Configura `ruff` (reglas por defecto más `I`). No reformatees todo el repositorio de golpe: aplica solo en archivos nuevos o tocados.
- Añade `.github/workflows/ci.yml`: instala `[dev]`, ejecuta `ruff check` y `pytest`.
- Revisa `.gitignore`: debe cubrir `.env`, `.venv/`, `runs/`, `__pycache__/`.

### 0.4 Interfaz `LLMClient`  (refactor clave)
Hoy `pipeline._agent` y `design()` hacen `isinstance(client, Ollama)`. Elimínalo.
- Crea `src/modelador/adapters/base.py` con un protocolo o clase base:
  ```python
  class LLMClient(Protocol):
      model: str
      progress: Callable[[dict], None] | None
      def ask(self, system: str, user: str, schema: dict | None = None) -> tuple[dict, dict]:
          """Devuelve (respuesta_json, uso). `uso` incluye input_tokens y output_tokens."""
  ```
- Haz que `Ollama` cumpla el protocolo y que `pipeline.py` pase siempre `schema=` y emita eventos de progreso para cualquier cliente.
- Los clientes simulados de `tests/` (que hoy implementan `ask(system, prompt)`) deben seguir funcionando: acepta `schema` como argumento opcional o adapta las pruebas.
- Excepción común: `LLMError`. `OllamaError` pasa a heredar de ella, y `design()` captura `LLMError`.
- **Criterio:** el pipeline no importa nada de Ollama salvo en `cli.py` y el adaptador; las 16 pruebas siguen verdes.

---

## Fase 1. Cliente OpenAI y control de gasto (Día 2)  [P0]

### 1.1 `adapters/openai_client.py`
- Implementa `LLMClient` llamando a la API de OpenAI con salida estructurada (JSON Schema, modo estricto).
- **Compatibilidad del esquema:** el modo estricto exige `additionalProperties: false` y todas las propiedades en `required`. Los esquemas de `agents.py` ya cumplen esto. Verifícalo con una prueba que recorra todos los esquemas. `dictionary_schema` y `coder_schema` generan propiedades dinámicas por atributo: confirma que sus nombres son válidos para la API.
- Parámetros leídos de variables de entorno: `OPENAI_API_KEY`, `OPENAI_MODEL`, `OPENAI_BASE_URL` (opcional), `LLM_TIMEOUT_SECONDS` (por defecto 60).
- `temperature` bajo y `max_output_tokens` desde `MAX_OUTPUT_TOKENS`. Si el modelo elegido no admite `temperature`, omítelo sin fallar.
- Reintenta solo errores transitorios (429 y 5xx) con retroceso exponencial, **máximo 2 reintentos**, y cuéntalos para el control de gasto.
- Devuelve `usage` con `input_tokens` y `output_tokens` reales de la respuesta.
- Nunca registres la clave ni los encabezados en logs o trazas.
- **Criterio:** prueba unitaria con `httpx.MockTransport` (o equivalente) que simule una respuesta válida, un 429 y un 500. No se hacen llamadas reales en las pruebas.

### 1.2 Control de gasto propio  `BudgetGuard`  (obligatorio)
Archivo: `src/modelador/budget.py`. Es independiente del límite del panel de OpenAI.

**Configuración (variables de entorno, con valores conservadores por defecto):**

| Variable | Significado |
|---|---|
| `DAILY_BUDGET_USD` | Tope diario en dólares |
| `TOTAL_BUDGET_USD` | Tope acumulado de toda la demo |
| `MAX_CALLS_PER_RUN` | Máximo de llamadas al LLM por diseño (el modo multi puede hacer hasta ~9 con reintentos) |
| `MAX_RUNS_PER_DAY` | Máximo de diseños por día |
| `MAX_REQUIREMENTS_CHARS` | Longitud máxima del texto de requisitos (por ejemplo 6000) |
| `MAX_OUTPUT_TOKENS` | Tope de tokens de salida por llamada |
| `PRICE_INPUT_PER_MTOK`, `PRICE_OUTPUT_PER_MTOK` | Precios por millón de tokens, **rellenados por el usuario** |

**Comportamiento:**
1. **Antes** de cada llamada: estima el peor caso (tokens de entrada aproximados por longitud del texto + `MAX_OUTPUT_TOKENS`) y rechaza si superaría el tope diario o el total. Lanza `BudgetExceeded` con un mensaje claro en español.
2. **Después** de cada llamada: registra el uso real en la tabla `usage_ledger` (sección 6.3).
3. Rechaza si ya se hicieron `MAX_CALLS_PER_RUN` llamadas en ese diseño o `MAX_RUNS_PER_DAY` diseños ese día.
4. `BudgetGuard` envuelve al cliente (patrón decorador), de modo que el pipeline no sabe que existe.
5. Si faltan los precios, la aplicación **no arranca el modo OpenAI** y lo dice en el log. Nunca asumas un precio por defecto.
6. La interfaz muestra el gasto acumulado y el restante, para que el profesor y tú lo vean.

**Criterios de aceptación (pruebas):**
- Con tope diario de 0.01 USD y un cliente simulado que reporta mucho uso, la segunda llamada falla con `BudgetExceeded`.
- Un diseño que supera `MAX_CALLS_PER_RUN` termina con `status = "error"` y un motivo legible, sin quedar colgado.
- El gasto sobrevive a un reinicio del servidor (está en la base, no en memoria).
- Dos diseños simultáneos no pueden sobrepasar el tope por una condición de carrera (usa una transacción o un bloqueo de fila al reservar presupuesto).

### 1.3 Selección del cliente
En `cli.py` y en la aplicación web: `LLM_PROVIDER=openai|ollama` (por defecto `ollama` en local y `openai` en producción).

---

## Fase 2. Modelo relacional más fiable (Días 3–4)

### 2.1 Palabras reservadas e identificadores [P0]

Implementado. El compilador valida y entrecomilla identificadores y restringe
los tipos a `ALLOWED_TYPES`. Los cuatro DDL históricos con `CREATE TABLE order`
conservan el error original. La recompilación de los mismos artefactos se
prueba en PostgreSQL con `"order"`. El ADR recoge la decisión y las pruebas
también cubren `user` y `group`.
[ADR 006](docs/architecture/adr/006-ddl-relacional.md).

### 2.2 Claves foráneas con fundamento [P0]

Implementado. Cada FK registra `fk_origin` y requiere la clave primaria
completa del destino y una PK de origen distinta. Los ciclos y las
cardinalidades declaradas por el analista sin respaldo en las FK aparecen en
`ddl_warnings`. Las cardinalidades se expresan como una lista en el esquema
estricto del analista y se usa una lista vacía cuando faltan en los requisitos.
La síntesis de los tres casos produce las FK registradas en
`expected_foreign_keys`.

### 2.3 Restricciones en el DDL [P1]

Implementado. Se generan restricciones `UNIQUE` con `NOT NULL` para claves
candidatas alternativas e índices para las FK que carecen de un prefijo de
índice de clave. La política de borrado es `ON DELETE RESTRICT`. La suite
local ejecuta el DDL en una transacción que revierte los cambios y CI
configura PostgreSQL para ejecutar esas pruebas en cada revisión.

### 2.4 Nombres de tabla y auditoría de cobertura [P1]

Implementado. La síntesis asigna primero los nombres de coincidencia exacta
y luego usa el mayor solapamiento con desempate determinista. Si necesita
conservar el nombre de respaldo, resuelve colisiones y marca
`auto_named: true` para la interfaz. La validación comprueba atributos y
dependencias que el modelo declaró. En las dos trazas single de DeepSeek
raw-prefill, `customer_name` y su dependencia sí estaban declarados por el
modelo, pero faltaban en las tablas. La regeneración en modo single rechaza
ese caso y conserva la respuesta y la auditoría en la traza. Las omisiones
fuera del universo declarado se pueden comparar con la referencia solo en
el benchmark.

### 2.5 Diagrama ER y exportaciones [P1]

Implementado. `src/modelador/export.py` produce Mermaid `erDiagram`, CSV y
Markdown para el diccionario, SQL y JSON. FastAPI añade la descarga
`/designs/{id}/export/er?version=1` con extensión `.mmd`. La prueba de
matrícula comprueba la sintaxis de las entidades, columnas, PK, FK y
relaciones emitidas. Las versiones guardadas siguen disponibles.

### 2.6 Primera repetición y criterios de éxito

Se verificaron 36 corridas estándar y 12 de DeepSeek raw-prefill, agrupadas
en dos matrices. Ambas usaron contexto 4096, temperatura 0, semilla 42,
`think=false`, `num_predict=1536` y 300 s por consulta. Se excluyeron las
corridas preliminares, incluida una cancelada fuera de los intervalos de las
matrices, y `qwen3:4b`. Cada celda seleccionada tiene una ejecución y
muestras válidas de CPU y RAM del sistema, VRAM y utilización de GPU.

| Modelo y perfil | Generación | Estructura declarada | DDL en PostgreSQL | Éxito integral |
|---|---:|---:|---:|---:|
| Qwen 3.5 4B estándar | 12/12 | 12/12 | 12/12 | 12/12 |
| Qwen 3.5 9B estándar | 12/12 | 10/12 | 10/12 | 8/12 |
| DeepSeek R1 8B estándar | 0/12 | 0/12 | 0/12 | 0/12 |
| DeepSeek R1 8B raw-prefill | 12/12 | 10/12 | 10/12 | 8/12 |

- En DeepSeek estándar las 12 consultas agotaron `num_predict` con
  `done_reason=length` y dejaron cero caracteres de respuesta. Ninguna
  registró un timeout.
- En `pedidos_tienda` multi, Qwen 9B y DeepSeek raw-prefill generaron una
  tabla `order` sin comillas en frío y en caliente. PostgreSQL rechazó el
  DDL de los cuatro artefactos.
- En `pedidos_tienda` single, Qwen 9B conserva `success=True` en ambos JSON.
  Su precisión fue 0.8, su cobertura 0.667 y `inferred_3nf=false`. DeepSeek
  raw-prefill aprobó PostgreSQL en ambos diseños single y omitió
  `customer_name` de las tablas, por lo que no preservó
  `customer_id → customer_name`.

El nuevo `integral_success` exige `schema_success`, precisión y cobertura
de DF iguales a 1, `inferred_3nf=true` y `postgres_status=passed`. Es una
columna adicional. Las evidencias históricas y sus campos `success`
permanecen disponibles. Para cada matriz histórica faltan dos repeticiones
por celda. Una corrida posterior a estas correcciones pertenece a una
serie nueva. El benchmark guarda el commit y las huellas SHA-256 del
código, los prompts y el archivo de casos para distinguirlas.
[Comandos del informe](docs/experiments/ollama.md#generar-tablas-y-figuras).

### 2.7 Regresión de claves primarias en FastAPI

La versión 1 del diseño de restaurante
`f813ed37-ffa3-4fdf-b984-f7046523f536` se recuperó de PostgreSQL.
La prueba real usó Ollama `qwen3.5:4b` en modo single y tardó 59,295 s.
PostgreSQL aceptó el DDL. La auditoría conservó `valid_3nf=false` con cero
atributos faltantes y cero dependencias declaradas sin preservar.
[Exportación local de la versión original](runs/evidencias-fastapi/restaurante_f813ed37-ffa3-4fdf-b984-f7046523f536_v1.json).

El agente propuso `PRIMARY KEY (orden_id)` y declaró
`orden_id → {estado_orden, orden_hora_creacion}`. El cierre de `orden_id`
en `ordenes` contiene esos dos atributos y el propio identificador.
Quedan fuera `comensal_id`, `mesa_id`, `mesero_id` y `platillo_id`.
La única clave candidata calculada contiene estos cuatro atributos
junto con `orden_id`. Las dos dependencias de `orden_id` violan 3FN
en esa tabla porque su determinante es una parte propia de la clave
y sus dependientes no pertenecen a una clave candidata. El DDL
histórico tomó la PK propuesta del agente y PostgreSQL pudo crear
esa restricción de unicidad.

En diseños nuevos, el compilador comprueba que toda PK esté en la
auditoría como candidata de su tabla. Rechaza superclaves no mínimas
y atributos que no determinan la tabla. El modo single conserva la
respuesta y el cierre de la PK en la traza si la salida se rechaza.
La síntesis multiagente deriva claves de las dependencias declaradas.
Las pruebas reproducen el caso con un cliente simulado y ejecutan
el DDL histórico en la base de pruebas. La suite pasó 88 pruebas y 54
subpruebas con PostgreSQL local.
[Regresión independiente](tests/test_restaurant_regression.py).

FastAPI presenta tres estados independientes. **Generación completada**
indica que el modelo produjo una respuesta evaluable. **DDL válido**
requiere ejecución en la base de validación. **Normalización aprobada**
requiere que el resultado supere la auditoría de los atributos y
dependencias declarados. La página presenta los supuestos del agente,
advierte cuando faltan cardinalidades explícitas y ofrece **Aclarar
requisitos** antes de enviar el texto. El usuario puede seguir
generando directamente.

#### Lectura del informe estándar existente

`runs/informe-estandar-repeticion1` incluye las 36 corridas válidas.
La incidencia es una preparación preliminar warm de DeepSeek raw-prefill
para `pedidos_tienda` single. Solo quedó `experiment.json`, donde Ollama
confirmó que liberó el modelo de memoria. Carece de `resources.csv` y `summary.csv`. El
registro no identifica por qué se detuvo, y la corrida queda fuera de
la matriz estándar.

En orden Qwen 4B, Qwen 9B y DeepSeek estándar, la columna `success` del
analizador entrega **12, 10 y 0**, y `integral_success` entrega
**12, 8 y 0**. El `success` original de los JSON se presenta como
`historical_success` y entrega **12, 12 y 0**. La diferencia entre 10
y 8 en Qwen 9B corresponde a los dos diseños single de
`pedidos_tienda` con dependencias inexactas y `inferred_3nf=false`.
[Definiciones y comandos](docs/experiments/ollama.md#generar-tablas-y-figuras).

### 2.8 Restaurante detallado y recuperación de JSON de Ollama [P0]

El diseño single `2cfe9561-ebbe-4b68-aa6f-3f36bc4357f2` con
`qwen3.5:4b` terminó en error después de 61,119 s y quedó guardado
con su traza y sin versión. La ejecución configuró contexto 4096,
`num_predict=1536`, semilla 42, temperatura 0, `think=false`
y un plazo de 240 s por consulta.
[Exportación local de la ejecución](runs/evidencias-fastapi/restaurante_2cfe9561-ebbe-4b68-aa6f-3f36bc4357f2_fallo.json).

Ollama registró `done_reason=length`, 574 tokens de entrada,
1536 de salida y cero caracteres de razonamiento. La carga tomó
14,225 s, el primer fragmento llegó a los 14,829 s y la generación
duró 46,279 s. El fragmento tiene 4766 caracteres y termina después
de la coma que sigue a `"name": "mesero_telefono"` dentro del
diccionario. La posición del error es el fin del fragmento
(línea 196, columna 33). La evidencia confirma truncamiento por
`num_predict`. Los 2110 tokens reportados quedan por debajo de los
4096 configurados y el servidor no informó un error de contexto.

En diseños nuevos, el adaptador distingue JSON malformado,
JSON incompleto, presupuesto de salida agotado, contexto
reportado como agotado, longitud sin causa identificada,
respuesta vacía e incumplimiento de JSON Schema. Conserva
fragmentos, posición del parser y telemetría por intento.
La aplicación puede pedir una generación nueva y compacta una
vez por rol. Conserva el esquema y aplica después las validaciones
relacionales. El benchmark ejecuta su intento original sin esta
recuperación. La prueba del restaurante reproduce la salida
guardada con un proceso simulado. La suite pasó 98 pruebas y
74 subpruebas con PostgreSQL local.
[Regresión de Ollama](tests/test_ollama_recovery.py).

La prueba real posterior `3901f9e6-9fdd-461b-9eed-1fa107cd82c9`
usó **modo multi** con `num_ctx=8192` y `num_predict=4096`.
El analista produjo tres objetos con `done_reason=stop`, 37, 39 y 39
atributos, y 1791, 1752 y 1752 tokens de salida. El auditor
determinista rechazó los tres en la síntesis por superar el límite
del caso. No llegaron al diccionario, codificador ni PostgreSQL.
[Traza de la prueba multi](runs/prueba-restaurante/restaurante_ampliado.json).

### 2.9 Límites del núcleo y dominios complejos [P0]

Los límites se conservan. `MAX_CASE_ATTRIBUTES=30` se aplica en
`synthesize_3nf` y `MAX_TABLE_ATTRIBUTES=14` en la proyección y
auditoría exactas. Las ejecuciones nuevas devuelven el código
`case_attribute_limit` o `table_attribute_limit` con el tamaño
observado y el máximo. El pipeline conserva el análisis y termina
al primer rechazo de este tipo. Los errores de generación tienen
sus códigos y conservan la recuperación configurable existente
fuera del benchmark. Las cuotas del proveedor se aplican a
cada llamada.

La auditoría reutiliza una base proyectada equivalente por tabla
y el cierre usa un índice de reglas. La búsqueda exacta de claves
y la proyección todavía pueden ser exponenciales. Las pruebas
comparan cierres, cobertura, claves y 3FN con un oráculo exhaustivo
y prueban los bordes de 14 y 30 atributos. Se conservan los resultados
históricos y se guardan las pruebas nuevas por revisión de código.

La integración modular automática queda pendiente de verificar
la teoría global, las referencias entre módulos y la unión sin
pérdida de las descomposiciones. Mientras tanto, los casos fuera
de límite deben acotarse o aclararse. La regresión de restaurante
acotado verifica PK, FK, 3FN de las tablas, preservación de DF y
ejecución del DDL en PostgreSQL. La prueba identifica por separado
la ausencia de una relación que contenga una clave del universo.
La suite pasó 113 pruebas y 100 subpruebas con PostgreSQL local.

[Complejidad, arquitectura y comandos manuales](docs/architecture/limites-y-modulos.md).

### 2.10 Verificación formal de unión sin pérdida

La síntesis de cobertura canónica añade una relación clave cuando
ninguna relación contiene una clave candidata del universo. La auditoría
comprueba el resultado con un chase acotado de DF y registra evidencia
positiva, pérdida o verificación pendiente. La presencia de clave queda
como dato independiente. El restaurante acotado tiene pérdida como
descomposición de una relación universal bajo sus DF declaradas, aunque
tenga 3FN por tabla y preserve las dependencias. La interfaz muestra
ambas comprobaciones. La integración modular permanece pendiente.
[Verificación, alcance y regresiones](docs/architecture/interfaz-web.md#resultados-y-versiones).

---

## Fase 3. Backend y persistencia (Días 5–6)

**Persistencia local aprobada.** El usuario verificó personalmente que
los diseños siguen disponibles al reiniciar FastAPI. Con
`DATABASE_URL`, `modelador serve`
arranca FastAPI y aplica las migraciones 001–003. Los diseños tienen un
ID estable y guardan estado, requisitos, traza y opciones del proveedor.
Los diseños completos guardan la versión 1, su artefacto y el resultado
de validación de PostgreSQL en la misma transacción. La aplicación
recupera los trabajos interrumpidos y admite cancelación entre consultas.

En una prueba local con `qwen3.5:4b`, el diseño
`3dc42084-2f5b-4b4f-b261-797be7446a97` terminó en 41,165 s. Su DDL pasó
en la base de validación y el mismo ID devolvió la versión 1 tras
reiniciar FastAPI. El libro de OpenRouter conservó sus siete filas. La
suite pasó 59 pruebas y 22 subpruebas con PostgreSQL local.
[Evidencia de la verificación](runs/fase3-fastapi-8hjfwmmk/verificacion.json)

La API permite editar dependencias y guardar otra versión sin llamar al
LLM, consultar el historial y exportar DDL, diccionario y JSON por
versión. La escritura rechaza una edición cuya versión base quedó
desactualizada. Las pruebas de integración usan PostgreSQL local y un
cliente simulado.

La página permite editar DF, elegir una versión, consultar los cambios
por versión, copiar DDL y descargar Mermaid ER. Con OpenRouter, muestra
la cuota diaria UTC restante y los tokens acumulados en PostgreSQL.
El ER está integrado en la página. La autenticación y la validación
desde Render siguen pendientes.

### 3.1 Estructura
Crea el paquete `src/modelador/webapp/`:

```
webapp/
  main.py          # FastAPI app, rutas, plantillas
  auth.py          # contraseña compartida + cookie de sesión
  db.py            # conexión y consultas (psycopg)
  jobs.py          # ejecutor de trabajos con cancelación
  templates/       # Jinja2
  static/
migrations/
  001_init.sql
  002_usage_ledger.sql
```

`modelador serve` debe seguir funcionando (apunta a la nueva aplicación). Elimina `web.py` al final de la fase, no antes.

### 3.2 Esquema de la base de la aplicación (`migrations/001_init.sql`)
```sql
CREATE TABLE designs (
    id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    requirements  TEXT NOT NULL,
    mode          TEXT NOT NULL CHECK (mode IN ('multi','single')),
    status        TEXT NOT NULL CHECK (status IN ('queued','running','ok','error','cancelled')),
    model         TEXT,
    seconds       NUMERIC,
    error         TEXT,
    trace         JSONB
);
CREATE TABLE design_versions (
    id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    design_id     UUID NOT NULL REFERENCES designs(id) ON DELETE CASCADE,
    version       INTEGER NOT NULL,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    source        TEXT NOT NULL CHECK (source IN ('llm','manual_edit')),
    artifact      JSONB NOT NULL,
    postgres_validation JSONB,
    UNIQUE (design_id, version)
);
```
(`gen_random_uuid()` está disponible de serie en PostgreSQL 13 o superior; si no, usa `uuid4()` desde Python.)

### 3.3 Migraciones
Un ejecutor de ~40 líneas: crea la tabla `schema_migrations`, aplica en orden los `.sql` que falten, cada uno en su transacción. Se ejecuta al arrancar la aplicación.

### 3.4 Ejecución de trabajos  (`jobs.py`)  [P0]
- `ThreadPoolExecutor` con **pocos hilos (2)**. El diseño tarda decenas de segundos y no debe correr dentro de la petición.
- **Cancelación real:** una bandera por trabajo que el pipeline consulta entre agentes (pasa un `threading.Event` o un callback `should_cancel`). Hoy solo hay `KeyboardInterrupt`, que no sirve en la web.
- Los eventos de progreso se guardan en memoria con el id del trabajo y se leen por sondeo cada 1–2 s (ya funciona así; no pases a SSE).
- Al arrancar, marca como `error` («reiniciado») cualquier diseño que haya quedado en `running` o `queued`.
- El resultado final se persiste en `designs` y `design_versions` (versión 1, `source = 'llm'`).

### 3.5 Rutas
| Ruta | Función |
|---|---|
| `GET /login`, `POST /login`, `POST /logout` | Acceso con contraseña |
| `GET /` | Lista de diseños y formulario de nuevo diseño |
| `POST /designs` | Crea y lanza un diseño (valida longitud y modo) |
| `GET /designs/{id}` | Página del diseño: progreso, tablas, diccionario, DDL, ER, auditoría |
| `GET /api/designs/{id}/status` | Estado y eventos (para el sondeo) |
| `POST /designs/{id}/cancel` | Cancela |
| `POST /designs/{id}/versions` | Nueva versión por edición manual (3.7) |
| `GET /designs/{id}/export/{ddl,dictionary.csv,dictionary.md,json,er}` | Exportaciones |
| `GET /admin/usage` | Gasto acumulado y restante |
| `GET /healthz` | Para Render (sin autenticación, sin tocar la base de datos de validación) |

### 3.6 Frontend de demostración

La página integra la selección de perfiles autorizados, el modo y los
límites efectivos. FastAPI autoriza cada par proveedor-modelo y entrega
los indicadores de consumo de PostgreSQL con renovación UTC. La página
diferencia ocho estados, muestra el ER, relaciones, PK, FK y DF, y conserva
las descargas por versión. Se verificó el flujo en Chromium en escritorio
y móvil con proveedores simulados. La suite pasó 123 pruebas y 114
subpruebas con PostgreSQL local. Ruff pasó.
[Procedimiento manual y checklist](docs/architecture/interfaz-web.md#validación-manual-del-prompt-4).

### 3.7 Edición de DF y regeneración **sin LLM**  [P1, valor alto]
Es lo que convierte el prototipo en una herramienta: si el LLM se equivoca en una DF, el usuario la corrige.
- La página muestra las DF inferidas como filas editables (determinante → dependiente): añadir, borrar, modificar.
- `POST /designs/{id}/versions` recibe la lista de DF, reutiliza los atributos y el diccionario de la última versión, vuelve a ejecutar de forma determinista `parse_fds` → `synthesize_3nf` → `audit_model` → `compile_ddl` → validación en PostgreSQL, y guarda una nueva versión con `source = 'manual_edit'`. Si aparecen atributos nuevos sin definición, asígnales `TEXT` y `nullable = true`, y avísalo.
- No llama al LLM, así que **no consume presupuesto**.
- Muestra un resumen de cambios respecto a la versión anterior (tablas añadidas, eliminadas y modificadas).
- **Criterio:** en el caso de matrícula, borrar la DF `professor_id → professor_name` produce una versión nueva coherente y el DDL valida.

### 3.8 Pruebas de la fase
- Pruebas de rutas con `TestClient` de FastAPI y un LLM simulado.
- Prueba de persistencia: crear un diseño, reiniciar la aplicación (nueva instancia), recuperarlo.
- Prueba de cancelación y de presupuesto agotado desde la API.

---

## Fase 4. Seguridad, Docker y despliegue en Render (Día 7)  [P0]

**Estado al 2026-11-26.** Implementación y comprobaciones locales completadas
para autenticación, PostgreSQL aislado y arranque de producción. Imagen y
Blueprint preparados. La ejecución de Docker y la prueba pública de extremo
a extremo siguen pendientes.

### 4.1 Acceso y trazabilidad

- Contraseña compartida en `APP_PASSWORD`, comparación constante, sesión
  firmada con `SESSION_SECRET`, caducidad de 12 h y cookies `HttpOnly`,
  `Secure` y `SameSite=Lax` en producción. La autenticación bloquea también
  el historial, las versiones, las descargas y el panel administrativo.
- Origen HTTPS configurado, formulario con CSRF firmado, token de sesión
  para operaciones de escritura y límite de cinco fallos de login por
  conexión en diez minutos. `/healthz` publica solo el estado de servicio.
- Se conserva el diagnóstico completo en PostgreSQL. Las respuestas y
  exportaciones de producción muestran solo los campos de traza previstos.
  Los encabezados restringen contenido externo, caché y marcos.
- Chromium verificó el acceso, las operaciones autenticadas, las descargas
  y el cierre de sesión con proveedores simulados.
  [Modelo de amenazas y limitaciones](docs/seguridad.md).
- La suite local con PostgreSQL obtuvo 137 pruebas y 134 subpruebas
  aprobadas. Ruff pasó.

### 4.2 Aislamiento y recuperación

- Dos bases lógicas dedicadas con roles de aplicación y validación. El
  arranque comprueba identidad, privilegios y ausencia de conexión cruzada.
  En validación, `psycopg` comprueba el lote completo con una lista de
  sentencias permitidas y lo ejecuta en un esquema temporal con
  `ROLLBACK`. Hay límites de tamaño, sentencias, ejecución y bloqueos.
- Pruebas con PostgreSQL comprobaron el aprovisionamiento repetido, el
  rechazo de DDL fuera de la lista, el acceso cruzado denegado en ambos
  sentidos, la reversión de objetos y las migraciones repetidas.
- Persisten diseños, identificadores, versiones, auditorías, trazas, cuotas
  y tokens en PostgreSQL. Los trabajos interrumpidos quedan marcados con
  `server_interrupted` y requieren una nueva solicitud expresa. La
  persistencia web local también había sido verificada por el usuario.
- El adaptador de OpenRouter mantiene sus reservas atómicas, rechazo de
  modelos no autorizados, validación de JSON estricto, tratamiento de 429
  y deduplicación de uso. Se comprobaron con HTTP simulado y PostgreSQL.
  La prueba real previa de OpenRouter permanece documentada en fase 1.

### 4.3 Imagen y Render

- `Dockerfile` usa Python 3.12 y dependencias fijadas. Arranca con un
  usuario sin privilegios, toma el puerto de `PORT` y publica
  `/healthz`. `.dockerignore` restringe los archivos que entran al
  contexto. Se verificó la resolución de los paquetes para Python 3.12 y
  el arranque, la salud y el apagado por SIGTERM del punto de entrada
  fuera del contenedor. El usuario de la sesión carecía de acceso al
  socket del daemon de Docker.
- `render.yaml` prepara un Web Service Docker Free con despliegue manual,
  secretos en el panel y un perfil OpenRouter `:free`. La base Free debe
  aprovisionarse por separado. Admite dos bases lógicas en una instancia;
  el plan vence a los 30 días y carece de copias gestionadas.
  [Planes gratuitos de Render](https://render.com/docs/free) ·
  [Bases adicionales](https://render.com/docs/postgresql-creating-connecting).
- **Aceptación pendiente.** Construir y ejecutar la imagen, aplicar el
  Blueprint en Render, hacer un diseño real autorizado y comprobar el
  mismo UUID, saldo, tokens y descargas después de reiniciar el servicio.
  [Guía y pasos de verificación](docs/despliegue-render.md).

---

## Fase 5. Evidencia para el artículo (Día 8)  [P1]

### Estabilización previa a la demostración y a la serie definitiva

**Validada personalmente por el usuario.** El diseño de estudiantes y
cursos `bc955443-2172-4312-8f09-e122119becd2` se generó en la interfaz
con `qwen3.5:4b`, modo `single`, contexto 8192 y salida 4096. Tomó
30,55 s y aprobaron los ocho indicadores de la interfaz: generación,
JSON, estructura y PK, 3FN, cobertura de atributos, preservación de
dependencias, unión sin pérdida y PostgreSQL. El usuario verificó que el
ER, el diccionario y el DDL coincidían con los requisitos.

**Incidente del restaurante.** `0430f976-6ad1-422c-8582-663d5eaba6c9`,
modo `multi`, terminó en 251,949 s tras dos intentos del analista.
Ambos reportaron `done_reason=length`, 4096 tokens de salida y cero
caracteres de razonamiento. La suma reportada con la entrada fue 4485
y 4528 tokens, respectivamente, con contexto 8192. El análisis de los
fragmentos cuenta solo cadenas completas del arreglo `attributes`.

| Intento | Elementos | Distintos | Repeticiones adicionales |
| --- | ---: | ---: | ---: |
| Primero | 495 | 8 | 487 |
| Segundo | 336 | 325 | 11 |

El primer intento vuelve sobre los mismos ocho nombres. El segundo
expande el arreglo con campos ajenos al dominio y variantes repetidas
del mismo nombre. El JSON se cortó dentro de una cadena en ambos casos.
[Evidencia original](runs/fase3-interfaz/restaurante_repeticion_error.json).

El analista envía un mensaje de sistema y los requisitos mediante
`/api/chat` con `stream=true`, `think=false` y un objeto JSON Schema en
`format`. La versión de las mediciones anteriores tenía cuatro
campos conceptuales. `ae34c6e` añadió `relationships` y pidió indicar
solo cardinalidades respaldadas. El esquema seguía permitiendo arreglos
sin límite explícito ni unicidad. `6863406` añadió el reintento de JSON
compacto y el incidente mostró que esa instrucción cambió el patrón
sin resolverlo. Las corridas de referencia también usaron otros
requisitos, 4096 de contexto y 1536 de salida. Los fragmentos aparecieron
antes de la validación y la síntesis 3FN, así que localizan el fallo en
la generación estructurada. La evidencia disponible no aísla el cambio
de prompt, el esquema, el caso o el presupuesto como causa única.
[Prompt y esquema del analista](src/modelador/agents.py).

**Comprobación local de compatibilidad.** En Ollama 0.40.17 y
`qwen3.5:4b`, una sonda con un arreglo de cinco valores iguales
devolvió cinco elementos en el control y dos al añadir
`maxItems: 2`. Al añadir solo `uniqueItems: true` volvió a
devolver cinco. El backend impone ambos controles. El detector
detiene la consulta al recibir cuatro repeticiones adicionales o
al superar el límite de elementos del arreglo raíz. También se
aplican presupuestos por agente y por diseño. Los límites de cálculo
del núcleo siguen siendo 30 atributos por síntesis y 14 por tabla.
[API de salidas estructuradas de Ollama](https://docs.ollama.com/capabilities/structured-outputs).

**Reproducciones reales acotadas.** En el restaurante original el
detector detuvo al analista tras 12 nombres, con 8 distintos y 4
repeticiones, tanto al omitir `maxItems` en la solicitud como al enviarlo.
Las corridas tardaron 13,122 s y 3,278 s, con estados de residencia
distintos. Los dos resultados fueron errores `ollama_degenerate_output`.
Ollama no reportó un motivo final ni tokens en esos cortes. La evidencia
confirma la detección temprana. Un ensayo adicional de estudiantes
por CLI con los controles activos terminó en 15,599 s, reportó
523 tokens de salida y pasó PostgreSQL y los ocho indicadores.
Estos ensayos fueron diagnósticos durante el desarrollo. Sus tiempos
quedan fuera de las matrices experimentales.
[Evidencias de estabilización](runs/fase4-estabilizacion/validacion-20261127/).
La generación correcta del restaurante complejo y la serie científica
definitiva quedan pendientes. El backend reconoce duplicados y nombres
fuera del universo declarado. La pertinencia de un nombre que el modelo
declara y usa de forma coherente requiere revisar el requisito.
La suite obtuvo 145 pruebas y 148 subpruebas aprobadas con PostgreSQL.
Se comprobó también el acceso por cookie, CSRF y el panel con ambos
perfiles. La compilación local de Docker quedó pendiente por falta de
acceso al socket. [Decisión técnica](docs/architecture/adr/008-limites-de-generacion-ollama.md).
[Guía y comandos de validación](docs/estabilizacion.md).

El piloto actual (3 casos, un modelo, una semilla) es delgado, y sus casos redactan las DF casi literalmente («student_id determina student_name»), con lo que se mide poco más que copiar la frase.

1. **Amplía `experiments/cases/reference.json` a 10–15 casos** con tres niveles de dificultad:
   - *explícito* (como los actuales),
   - *implícito* (las DF se deducen del texto sin enunciarlas),
   - *ambiguo* (falta información; el sistema debería declarar supuestos).
   Cada caso lleva `expected` y `expected_foreign_keys`. Mantén los casos en español.
2. **Métricas nuevas en `evaluation.py`:** exactitud de claves foráneas, número de llamadas y de reintentos por caso, tokens de entrada y salida, **costo estimado** y tiempo.
3. **Repeticiones:** ejecuta cada caso y modo **3 veces** y reporta media y rango. Una sola semilla no demuestra nada.
4. **Control de costo:** el benchmark pasa por `BudgetGuard`. Antes de lanzarlo, el agente calcula y muestra el costo estimado y pide confirmación al usuario si supera un umbral.
5. Genera `experiments/results/<fecha>/summary.csv` y una tabla en Markdown lista para el artículo (`docs/article/`).
6. **No cambies las cifras del artículo existente sin avisar.** Entrega las nuevas en un archivo aparte y deja que el usuario decida qué incorporar.

---

## Fase 6. Cierre y demostración (Día 9)  [P0]

1. **README** actualizado: instalación local, variables de entorno, cómo ejecutar pruebas, cómo desplegar en Render, cómo configurar la base y el rol de validación.
2. **`docs/demo.md`: guion de la demostración** de 5–7 minutos:
   1. Entrar con la contraseña.
   2. Pegar el caso de matrícula universitaria; ejecutar el modo multiagente; mostrar el progreso por agente.
   3. Revisar tablas, diagrama ER, auditoría de 3FN y la validación en PostgreSQL.
   4. Editar una DF y regenerar sin LLM; comparar versiones.
   5. Mostrar la comparación multiagente frente a agente único.
   6. Enseñar el panel de gasto.
   Incluye **un plan B**: un diseño ya guardado por si la API o la red fallan durante la demo, y capturas de pantalla.
3. **Prueba de humo final contra la URL de Render**, con una lista de comprobación (login, diseño real, cancelación, edición de DF, exportaciones, panel de gasto, reinicio del servicio).
4. **Informe final del agente** (`INFORME.md`): qué se hizo, qué quedó fuera, qué pasos manuales faltan por parte del usuario y problemas conocidos.

---

## 5. Lista de verificación final (todo debe cumplirse antes de la demo)

- [ ] `pytest` verde en el CI, incluida la prueba con PostgreSQL real.
- [ ] Ningún secreto en el repositorio (`git log -p | grep -i "sk-"` sin resultados; `.env` ignorado).
- [ ] La aplicación no arranca el modo OpenAI sin precios ni topes configurados.
- [ ] El tope de gasto detiene una ejecución en una prueba real con un valor mínimo.
- [ ] El rol `validator` no puede leer las tablas de la aplicación.
- [ ] Un DDL con sentencias no permitidas se rechaza sin ejecutarse.
- [ ] Sin sesión, ninguna ruta devuelve datos de diseños.
- [ ] El servicio de Render responde tras un reinicio y los diseños persisten.
- [ ] El guion de la demo se ha ensayado una vez completo contra la URL pública.
- [ ] Hay un diseño guardado de respaldo para el plan B.

## 6. Anexos

### 6.1 Variables de entorno: `.env.example`
```
APP_PASSWORD=cambia-esto
SESSION_SECRET=cadena-aleatoria-larga
DATABASE_URL=postgresql://app_user:***@host:5432/modelador_app
VALIDATION_DATABASE_URL=postgresql://validator:***@host:5432/modelador_validation
LLM_PROVIDER=openai
OPENAI_API_KEY=sk-...
OPENAI_MODEL=
PRICE_INPUT_PER_MTOK=
PRICE_OUTPUT_PER_MTOK=
DAILY_BUDGET_USD=1.00
TOTAL_BUDGET_USD=5.00
MAX_CALLS_PER_RUN=12
MAX_RUNS_PER_DAY=30
MAX_REQUIREMENTS_CHARS=6000
MAX_OUTPUT_TOKENS=2000
LLM_TIMEOUT_SECONDS=60
```
Los valores numéricos son puntos de partida conservadores; el usuario los ajusta.

### 6.2 Orden de recorte si hay retraso
Se recorta en este orden: 5 (benchmark ampliado) → 2.5 (exportaciones salvo el DDL) → 2.4 → 2.3 → 3.7 → 2.2 (cardinalidades). **No se recorta nunca:** 0.4, 1.1, 1.2, 3.4, 4.1, 4.2, 4.4 y 6.

### 6.3 Tabla del libro de uso (`migrations/002_usage_ledger.sql`)
```sql
CREATE TABLE usage_ledger (
    id             BIGSERIAL PRIMARY KEY,
    ts             TIMESTAMPTZ NOT NULL DEFAULT now(),
    design_id      UUID REFERENCES designs(id) ON DELETE SET NULL,
    agent          TEXT,
    model          TEXT NOT NULL,
    input_tokens   INTEGER NOT NULL,
    output_tokens  INTEGER NOT NULL,
    cost_usd       NUMERIC(12,6) NOT NULL
);
CREATE INDEX usage_ledger_ts_idx ON usage_ledger (ts);
```

### 6.4 Riesgos conocidos
| Riesgo | Mitigación |
|---|---|
| El plan gratuito de la base o de Render se suspende | Comprobar antes de la demo; plan B con capturas y diseño guardado |
| El modelo devuelve DF erróneas | Edición manual de DF (3.7); el artículo debe declarar que la 3FN es relativa a las DF declaradas |
| Costo mayor al previsto por reintentos | `MAX_CALLS_PER_RUN`, topes diario y total, límite del proveedor |
| `projected_fds` es exponencial | Mensaje claro al superar el límite de atributos; no ampliar el límite ahora |
| Condición de carrera en el presupuesto | Reserva con transacción y bloqueo de fila (1.2) |
