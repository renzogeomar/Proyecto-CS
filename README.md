# Modelador 3FN

Modelador relacional que convierte requisitos escritos en tablas, un diccionario
de datos y DDL para PostgreSQL. Compara un flujo con agentes especializados
con otro de un solo agente. El núcleo de Python comprueba tercera forma normal
(3FN) respecto de las dependencias funcionales que recibe.

## Instalación

Requiere Python 3.10 o superior. Desde la raíz del repositorio:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
modelador --help
```

Para generar diseños, [Ollama](https://ollama.com/download) debe estar iniciado
y tener un modelo local. El modelo predeterminado se descarga con
`ollama pull qwen3.5:4b`. También se pueden descargar `qwen3.5:9b` y
`deepseek-r1:8b`. El contexto por defecto es de 8192 tokens; configura
`OLLAMA_CONTEXT_LENGTH` para modificarlo. Usa `--model` antes del subcomando o
configura `OLLAMA_MODEL` para cambiarlo. Puedes indicar otra instancia con
`OLLAMA_URL` o `--ollama-url`. También puedes exportar `OLLAMA_THINK`
(`true` o `false`, por defecto `false`), `OLLAMA_TEMPERATURE` (por defecto
0), `OLLAMA_SEED` (por defecto 42), `OLLAMA_NUM_PREDICT` (máximo positivo
de tokens generados) y `OLLAMA_TOP_P` (entre 0 y 1). En un diseño,
el tope predeterminado de salida es de 4096 tokens por agente.
`top_p` se deja al modelo si no se configura.

Para usar OpenRouter, instala el extra `web` y elige una variante explícita
`:free` que anuncie JSON Schema. El catálogo público puede consultarse sin
clave. Con `DATABASE_URL`, aplica las migraciones de cuota y uso en orden.
Si ya tienes la 002, basta con la 003. Al omitir `DATABASE_URL`, el adaptador
usa SQLite en `USAGE_LEDGER_PATH` (por defecto `runs/usage.sqlite3`). Exporta
las variables en la consola, ya que la aplicación no carga `.env`.

```bash
python -m pip install -e '.[web]'
python scripts/list_openrouter_free.py
export DATABASE_URL='postgresql:///modelador_app_dev'
psql -X "$DATABASE_URL" -v ON_ERROR_STOP=1 -1 -f migrations/002_usage_ledger.sql
psql -X "$DATABASE_URL" -v ON_ERROR_STOP=1 -1 -f migrations/003_openrouter_usage_metadata.sql

read -rsp 'Clave de OpenRouter: ' OPENROUTER_API_KEY
printf '\n'
export OPENROUTER_API_KEY
export OPENROUTER_MODEL='baidu/ernie-5.5-flash-preview:free'
export MAX_OUTPUT_TOKENS=4096 OPENROUTER_MAX_RETRIES=0
unset OPENROUTER_REASONING_EFFORT

modelador --provider openrouter probe --timeout 120
modelador --provider openrouter design examples/requirements.txt \
  --mode single --timeout 120 --postgres-dsn modelador_lab
```

`probe` envía un JSON Schema estricto mínimo, reserva una sola llamada y
deja su traza en `runs/fase1-openrouter-probe/`. Ejecuta un diseño completo
después de revisar el resultado del sondeo. Las llamadas exigen precio
de entrada y salida cero y compatibilidad con los parámetros enviados.
Cada intento HTTP se reserva por separado. El máximo de reintentos es
configurable de 0 a 2 mediante `OPENROUTER_MAX_RETRIES` (por defecto 2) y
respeta `Retry-After` hasta `OPENROUTER_MAX_RETRY_WAIT_SECONDS` (por defecto 60).
Un diseño `multi` puede hacer varias llamadas por sus etapas y sus
reintentos de validación, sujetos a `MAX_CALLS_PER_RUN`.

Revisa `trace[].error_code`, `trace[].usage` y `trace[].partial_response`
si falla una ejecución. Con Baidu, la prueba descrita en
[PLAN_DESARROLLO.md](PLAN_DESARROLLO.md) alcanzó `finish_reason=length`
con 2000 tokens y terminó en ambos modos con 4096. Los tokens de
razonamiento forman parte de la generación.
El catálogo indica si el modelo admite un `OPENROUTER_REASONING_EFFORT`
distinto de su valor predeterminado. Baidu ERNIE 5.5 Flash gratuito
anuncia razonamiento obligatorio y solo `high`.
[Controles de razonamiento de OpenRouter](https://openrouter.ai/docs/guides/best-practices/reasoning-tokens)

La validación del DDL usa `psycopg` del extra `web` y una base de pruebas
con permiso `CREATE`. Comprueba las sentencias permitidas antes de crear
un esquema temporal y ejecutar el lote con `ROLLBACK`. Puedes configurar
`--postgres-dsn` o `VALIDATION_DATABASE_URL`. Sin PostgreSQL, el programa
genera y audita el diseño e informa que el DDL no se pudo verificar.

## Recuperación de JSON en Ollama

En la web y en `modelador design`, el adaptador envía el JSON Schema
a Ollama y también lo valida localmente. Ante un fallo recuperable,
la aplicación solicita una generación completa y compacta con el
mismo esquema. Cada rol dispone de un reintento de recuperación.
`OLLAMA_JSON_RETRIES=0` lo desactiva. El comando `benchmark` deja
esta recuperación desactivada y conserva las reglas de cada etapa.

Si Ollama agota el tope de salida efectivo, el reintento
puede usar un límite superior autorizado por
`OLLAMA_RETRY_NUM_PREDICT`. La aplicación acota ese valor con el
contexto solicitado, los tokens de entrada reportados y un
margen de 128 tokens. Si faltan los datos para calcular el margen,
se conserva el presupuesto original. La aplicación conserva el
contexto y el plazo por consulta. Un límite de contexto confirmado
requiere ajustar la configuración o acotar los requisitos antes de
reintentar.
[Parámetros de generación de Ollama](https://github.com/ollama/ollama/blob/main/docs/modelfile.mdx#parameter) y [contexto en Ollama](https://docs.ollama.com/context-length).

| Código | Evidencia |
|---|---|
| `ollama_output_limit` | JSON incompleto o vacío, `done_reason=length` y se alcanzó el `num_predict` de ese intento. |
| `ollama_context_limit` | Ollama informó explícitamente un límite de contexto. |
| `ollama_length_limit` | Ollama informó `length` sin datos concluyentes sobre qué límite se alcanzó. |
| `ollama_json_incomplete` | El fragmento termina antes de que el JSON se complete. |
| `ollama_json_invalid` | La salida tiene sintaxis JSON incorrecta. |
| `ollama_content_empty` | El canal de respuesta está vacío sin evidencia de un límite. |
| `ollama_schema_mismatch` | El JSON se pudo decodificar y falla el esquema. |
| `ollama_degenerate_output` | El cliente detectó al menos cuatro ocurrencias repetidas en el arreglo raíz de atributos y cerró la consulta. |
| `attributes_duplicate` | El JSON completo contiene nombres duplicados en un arreglo de atributos. |
| `attributes_outside_universe` | Una entidad o dependencia usa atributos fuera del universo de su respuesta. |
| `ollama_array_limit` | La respuesta supera el límite de elementos del formato. El detector también puede identificarlo mientras lee los atributos. |
| `ollama_design_time_limit`, `ollama_design_call_limit`, `ollama_design_token_limit` | Se alcanzó un tope compartido por todas las etapas y reintentos del diseño. |

`OLLAMA_STREAM_GUARD=0` desactiva la detección temprana.
`OLLAMA_SEND_ARRAY_LIMITS=0` omite `maxItems` en el esquema enviado
a Ollama. El backend valida los límites y la unicidad en ambos casos.
Por diseño se permiten 900 s, 12 llamadas y 24576 tokens de salida de
forma predeterminada. Una llamada sin reporte final carga el máximo
solicitado al presupuesto. Consulta los ajustes en `.env.example`.
[Guía de validación final](docs/estabilizacion.md).

La traza registra `attempt`, `started_at`, `seconds`, las opciones
efectivas de Ollama y `retry_of`. En un fallo registra también
`partial_response`, `error_code` y la telemetría disponible, incluidos
tokens, `done_reason` y posición del parser.

Para probar solo el cambio de presupuesto del restaurante desde la web,
arranca FastAPI con los valores siguientes y repite el mismo texto en
modo single. El primer intento usa el nuevo límite de 4096.

```bash
export DATABASE_URL=postgresql:///modelador_app_dev
export VALIDATION_DATABASE_URL=postgresql:///modelador_lab
export OLLAMA_CONTEXT_LENGTH=8192 OLLAMA_NUM_PREDICT=4096
export OLLAMA_THINK=false OLLAMA_TEMPERATURE=0 OLLAMA_SEED=42
export OLLAMA_JSON_RETRIES=0
unset OLLAMA_RETRY_NUM_PREDICT
modelador --provider ollama --model qwen3.5:4b serve --timeout 240
```

Para un diseño complejo, el modo multi reparte el análisis, el
diccionario y la codificación. Si el caso supera los 30 atributos
admitidos por la síntesis, divide los requisitos en módulos. Un límite
interno produce `case_attribute_limit` o `table_attribute_limit` y
termina en el primer análisis que lo alcanza. La integración global
de módulos requiere una auditoría propia.
[Límites del núcleo y comandos manuales](docs/architecture/limites-y-modulos.md).

## Interfaz FastAPI

Con `DATABASE_URL`, usa `modelador serve` para abrir el historial
persistente. La página permite elegir perfiles autorizados, consultar
cuotas de PostgreSQL, ver la auditoría y el ER, y editar dependencias
como una versión nueva. Los estados de la auditoría incluyen el
resultado del chase de unión sin pérdida cuando hay evidencia.
Configura `WEB_OLLAMA_MODELS` y `WEB_OPENROUTER_MODELS` para añadir
modelos al perfil de arranque.
[Comandos, comprobaciones y checklist](docs/architecture/interfaz-web.md).

## Seguridad y despliegue

La CLI arranca en `127.0.0.1` para el uso local con Ollama. En producción
exige autenticación, origen HTTPS, OpenRouter `:free` y dos bases
PostgreSQL con roles separados. Los secretos se configuran mediante
variables de entorno. `/healthz` permanece público y los diseños, las
exportaciones y las cuotas requieren sesión. El Blueprint de Render
usa un servicio Docker Free. La instancia PostgreSQL Free se crea
aparte y vence a los 30 días.
[Guía de Docker y Render](docs/despliegue-render.md) ·
[Modelo de seguridad](docs/seguridad.md).

## Uso

Ejecuta estos comandos desde la raíz. Sustituye `modelador_lab` por el nombre
de tu base de pruebas.

```bash
modelador design examples/requirements.txt --mode multi --postgres-dsn modelador_lab
modelador design examples/requirements.txt --mode single
modelador benchmark experiments/cases/reference.json --postgres-dsn modelador_lab
PGDATABASE=modelador_lab modelador serve
```

La interfaz web escucha en `http://127.0.0.1:8765`. También puedes usar
`python -m modelador` en lugar de `modelador`. El CLI y la web muestran el
progreso de las etapas. Cada consulta a Ollama tiene un plazo de 240 segundos,
configurable con `--timeout` después del subcomando. Al cancelar con `Ctrl+C`
durante el diseño por CLI, el JSON registra la cancelación y las etapas ya
completadas.

### Web con diseños persistentes

Para guardar los diseños, instala el extra `web` y arranca el servidor
con `DATABASE_URL`. El servidor FastAPI aplica las migraciones al
arrancar. Usa `VALIDATION_DATABASE_URL` para indicar la base de pruebas
donde se ejecuta y revierte el DDL generado.

```bash
python -m pip install -e '.[web]'
export DATABASE_URL='postgresql:///modelador_app_dev'
export VALIDATION_DATABASE_URL='postgresql:///modelador_lab'
modelador --provider ollama --model qwen3.5:4b serve
```

Cada diseño tiene un enlace que se puede volver a abrir tras un reinicio.
La versión 1 guarda el artefacto y la validación del DDL. Los diseños
fallidos y cancelados conservan su estado y su traza. La cancelación
detiene las siguientes consultas después de que termine la llamada en
curso. La conexión de la aplicación responde en `/healthz`. Puedes
consultar las rutas JSON en `/docs` mientras el servidor está activo.
Con `DATABASE_URL` sin definir, `modelador serve` conserva el servidor
local con archivos JSON. El argumento `--output` se aplica a ese modo.

Para crear una versión manual, desde `/docs` envía a
`POST /designs/{id}/versions` la versión base y las dependencias completas.
La aplicación reconstruye el esquema sin llamar al LLM y conserva las
versiones anteriores. Por ejemplo, el cuerpo puede ser:

```json
{
  "base_version": 1,
  "functional_dependencies": [
    {"determinant": ["student_id"], "dependent": ["student_name"]}
  ]
}
```

`GET /api/designs/{id}/versions` lista las versiones y
`GET /api/designs/{id}/versions/{version}` recupera una versión concreta.
Con `GET /designs/{id}/export/{kind}?version=1` puedes descargar `ddl`,
`dictionary.csv`, `dictionary.md` o `json`. Al omitir la versión se usa
la más reciente.

Este avance usa la interfaz local. El acceso con contraseña y el
despliegue se contemplan en la fase 4 del plan.

Los resultados locales aparecen en `runs/`. Cada benchmark crea una
subcarpeta para los JSON y el resumen CSV. La ruta se muestra al terminar.
El benchmark compara dependencias y esquemas con el caso de referencia, y
registra por separado la ejecución del DDL y cualquier recuperación del
codificador.

### Diagnóstico y comparación de modelos en Ollama

Descarga los modelos y confirma sus versiones locales con `ollama list`.
Desde la raíz del repositorio, empieza con un caso por modelo. El script
mide CPU y RAM del equipo Linux y, si está disponible `nvidia-smi`, VRAM y
utilización de cada GPU NVIDIA. Usa un equipo sin otras cargas intensivas
para que las lecturas sean comparables.

```bash
export PYTHONPATH="$PWD/src"
export OLLAMA_CONTEXT_LENGTH=8192 OLLAMA_THINK=false OLLAMA_TEMPERATURE=0 OLLAMA_SEED=42
unset OLLAMA_NUM_PREDICT OLLAMA_TOP_P
for modelo in qwen3.5:4b qwen3.5:9b deepseek-r1:8b; do
  ollama pull "$modelo" || continue
  python scripts/measure_ollama.py "$modelo" --case matricula_universitaria \
    --mode single --timeout 240 --postgres-dsn modelador_lab
  ollama stop "$modelo"
done
```

Cada ejecución tiene su propia carpeta en `runs/fase1-mediciones/`. El
archivo `resources.csv` identifica el modelo y contiene una muestra por
segundo, aproximadamente. La subcarpeta del benchmark contiene
`summary.csv` y un JSON por caso y modo. Revisa `run.trace[].usage` en
cada JSON:

- `headers_seconds`, `first_frame_seconds` y `first_chunk_seconds` miden
  desde el inicio de la petición hasta las cabeceras, la primera línea del
  stream y el primer fragmento de texto, respectivamente. Los tiempos de la
  primera respuesta y del primer razonamiento se guardan por separado.
- `thinking_chars` y `response_chars` cuentan los dos canales. Si Ollama
  emite razonamiento con `think=false`, queda marcado en
  `thinking_with_think_disabled`. Solo se analiza como JSON el canal de
  respuesta.
- `load_seconds`, `prompt_eval_seconds`, `generation_seconds`, los tokens
  y `done_reason` vienen del cierre de Ollama. Cuando falta ese mensaje, se
  conservan los tiempos y fragmentos observados y los campos de cierre quedan
  ausentes. Una respuesta interrumpida o un JSON inválido guarda
  `partial_response` y `partial_thinking` si esos canales entregaron texto.

Si el caso se agota, puedes repetirlo en una corrida independiente con otro
contexto o límite de generación. Por ejemplo:

```bash
OLLAMA_CONTEXT_LENGTH=4096 OLLAMA_NUM_PREDICT=512 \
  python scripts/measure_ollama.py deepseek-r1:8b --case matricula_universitaria \
  --mode single --timeout 120 --postgres-dsn modelador_lab
```

Para el benchmark completo, omite `--case` y `--mode`. Cada modelo
ejecutará los tres casos en los dos modos. Conserva las mismas opciones para
comparar corridas. En el CSV, `first_chunk_seconds` corresponde a la primera
consulta del diseño y los tiempos de Ollama, caracteres y tokens suman los
valores disponibles en la traza. Consulta el JSON cuando una etapa falle o
se use la recuperación del codificador.

Para comparar modos sin mezclar la carga del modelo, usa
`--thermal cold` o `--thermal warm` antes del nombre del modelo y mide
un caso y un modo por corrida. El [protocolo reproducible](docs/experiments/ollama.md)
incluye los comandos y el diagnóstico específico de DeepSeek.

## Código y evidencia

| Ruta | Contenido |
|---|---|
| [`src/modelador/`](src/modelador/) | Núcleo 3FN, orquestación, agentes, DDL, CLI, web y adaptadores |
| [`tests/`](tests/) | Pruebas de normalización, flujos, reintentos, streaming y benchmark |
| [`examples/`](examples/) | Entrada de ejemplo para el CLI |
| [`experiments/`](experiments/) | Casos de referencia, plantilla de TOAD y resumen de la corrida piloto |
| [`docs/architecture/`](docs/architecture/README.md) | Diagrama y decisión de arquitectura |
| [`docs/article/`](docs/article/) | [Avance IEEE en PDF](docs/article/avance.pdf) y [proyecto LaTeX](docs/article/avance_latex.zip) |
| [`docs/research/`](docs/research/) | Revisión, exportaciones de Scopus y plantilla original |

El [CSV piloto](experiments/results/pilot/summary.csv) proviene de la corrida
`run_20261123T022054_082730Z_85c0f7ca`. Los tres casos son sintéticos. La
[planilla de TOAD](experiments/templates/manual_toad.csv) se reserva para las
mediciones de diseño manual. Si conservas las corridas de la estructura
anterior, sus rutas pasan de `prototype/runs/` a `runs/` sin cambiar los
identificadores de las ejecuciones.

## Pruebas y compilación

Para instalar las herramientas de desarrollo y ejecutar las comprobaciones:

```bash
python -m pip install -e '.[dev]'
ruff check .
pytest
python -m unittest discover -s tests -v
```

Las pruebas usan un modelo simulado y pueden ejecutarse sin Ollama ni una base
PostgreSQL disponible. `unittest` también funciona desde la raíz sin instalar
el paquete. El extra `web` prepara las dependencias de las fases posteriores:
`python -m pip install -e '.[web,dev]'`. El archivo `requirements.txt` se
genera a partir de ese extra con `pip-compile --extra web --strip-extras
--output-file requirements.txt pyproject.toml`; fue resuelto en Linux con
Python 3.14 y debe regenerarse y comprobarse para el Python del contenedor.
Las variables de `.env.example` son ejemplos y no habilitan el despliegue.

Para compilar el artículo con LaTeX y `latexmk`:

```bash
cd docs/article
latexmk -pdf -outdir=build avance.tex
```
