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
de tokens generados) y `OLLAMA_TOP_P` (entre 0 y 1). Al omitir los dos
últimos se usan los valores de Ollama para el modelo.

Para usar OpenRouter, configura `OPENROUTER_API_KEY` y `OPENROUTER_MODEL` con
un modelo gratuito explícito terminado en `:free` que admita JSON Schema.
El proveedor se selecciona mediante `LLM_PROVIDER=openrouter` o `--provider
openrouter`. No subas la clave al repositorio. El control de solicitudes usa
`runs/usage.sqlite3` y los límites de `.env.example`; las variables de ejemplo
deben exportarse en la consola, pues la aplicación no carga `.env` por sí sola.
Esta base local no es persistencia para Render: la cuota deberá trasladarse a
PostgreSQL antes del despliegue. La API remota requiere conexión y credenciales.

```bash
export OPENROUTER_API_KEY='tu-clave-local'
export OPENROUTER_MODEL='organizacion/modelo:free'
modelador --provider openrouter design examples/requirements.txt
```

Reemplaza el identificador de ejemplo con un modelo disponible en el catálogo
de OpenRouter que admita JSON Schema. Las llamadas remotas fuerzan un precio
máximo de cero; pueden fallar si el proveedor no admite ese formato o no tiene
capacidad disponible. Los reintentos también consumen cuota.

La validación del DDL requiere `psql` y acceso a una base de pruebas. El
usuario de la base necesita permiso `CREATE`. La comprobación crea un esquema
dentro de una transacción y ejecuta `ROLLBACK`. Si no configuras PostgreSQL, el
programa sigue generando y auditando el diseño e informa si pudo ejecutar el
DDL. Puedes usar `--postgres-dsn` o las variables de conexión que lee `psql`.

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
