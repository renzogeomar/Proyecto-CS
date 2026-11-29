# Validación final del Modelador 3FN

Ejecuta los comandos desde la raíz del repositorio y usa Bash. Para los
sondeos locales verifica que Ollama esté activo con `ollama list` y que
PostgreSQL responda con `pg_isready`.

## 1. Conservar los diseños y arrancar la web autenticada

Conserva el DSN que ya contiene tu historial. El ejemplo usa
`modelador_app_dev` y la base local de validación `modelador_lab`.
Las migraciones se aplican al arrancar si falta alguna. El bloque de
aprovisionamiento de la sección 4 es para bases nuevas de prueba y
Docker.

```bash
source .venv/bin/activate
python -m pip install -e '.[web,dev,analysis]'
export DATABASE_URL=postgresql:///modelador_app_dev
export VALIDATION_DATABASE_URL=postgresql:///modelador_lab
export APP_ENV=development APP_ORIGIN=http://127.0.0.1:8765 APP_SECURE_COOKIES=false
read -rsp 'Contraseña local de la demo (12 caracteres o más): ' APP_PASSWORD
printf '\n'
export APP_PASSWORD
export SESSION_SECRET="$(python -c 'import secrets; print(secrets.token_urlsafe(36))')"
export OLLAMA_CONTEXT_LENGTH=8192 OLLAMA_NUM_PREDICT=4096 OLLAMA_THINK=false
export OLLAMA_TEMPERATURE=0 OLLAMA_SEED=42 OLLAMA_JSON_RETRIES=1
export OLLAMA_STREAM_GUARD=1 OLLAMA_SEND_ARRAY_LIMITS=1
unset OLLAMA_TOP_P OLLAMA_DEEPSEEK_PROFILE OLLAMA_RETRY_NUM_PREDICT
unset OLLAMA_ANALYST_NUM_PREDICT OLLAMA_DICTIONARY_NUM_PREDICT OLLAMA_CODER_NUM_PREDICT OLLAMA_SINGLE_NUM_PREDICT

# Deja el perfil remoto disponible junto al local.
read -rsp 'Clave de OpenRouter: ' OPENROUTER_API_KEY
printf '\n'
export OPENROUTER_API_KEY
export WEB_OPENROUTER_MODELS='baidu/ernie-5.5-flash-preview:free'
export MAX_OUTPUT_TOKENS=4096 MAX_CALLS_PER_DAY=40 MAX_CALLS_PER_RUN=12 MAX_RUNS_PER_DAY=10
python -m modelador --provider ollama --model qwen3.5:4b serve --host 127.0.0.1 --port 8765 --timeout 240
```

Comprueba la disponibilidad del modelo remoto con
`python scripts/list_openrouter_free.py` y sustituye el identificador
si la variante dejó de estar disponible. La clave y el perfil habilitan
el selector. Una generación consume cuota remota al elegir OpenRouter y
enviar los requisitos. Para arrancar solo con Ollama puedes ejecutar
`unset WEB_OPENROUTER_MODELS` antes de `serve`.

Entra a `http://127.0.0.1:8765`, inicia sesión y abre el UUID de
estudiantes desde el historial. El panel de consumo indica las cuotas
persistentes de OpenRouter. Para consultar los mismos datos desde otra
terminal, conserva la cookie en un directorio privado.

```bash
export APP_ORIGIN=http://127.0.0.1:8765
read -rsp 'Contraseña local de la demo: ' APP_PASSWORD
printf '\n'
cookies=$(mktemp -d)
curl -fsS -c "$cookies/session" "$APP_ORIGIN/login" > "$cookies/login.html"
csrf=$(python -c 'import re,sys; print(re.search(r"csrf\" value=\"([^\"]+)", open(sys.argv[1]).read())[1])' "$cookies/login.html")
printf '%s' "$APP_PASSWORD" | curl -fsS -o /dev/null -w '%{http_code}\n' \
  -b "$cookies/session" -c "$cookies/session" -H "Origin: $APP_ORIGIN" \
  --data-urlencode 'password@-' --data-urlencode "csrf=$csrf" "$APP_ORIGIN/login"
unset APP_PASSWORD

uuid=bc955443-2172-4312-8f09-e122119becd2
curl -fsS -b "$cookies/session" "$APP_ORIGIN/api/designs/$uuid/status" |
  python -c 'import json,sys; x=json.load(sys.stdin); print(json.dumps({"id":x["id"], "status":x["status"], "checks":x["result"]["checks"]}, indent=2))'
curl -fsS -b "$cookies/session" "$APP_ORIGIN/admin/usage" | python -m json.tool
```

El POST de login devuelve HTTP 303. El UUID histórico estará disponible
cuando el DSN apunta a la base que conserva ese diseño.

## 2. Reproducir los casos con Ollama local

El archivo del restaurante acotado define un alcance de pedidos, meseros,
mesas, platillos y detalle. El de estudiantes reproduce la prueba
confirmada por el usuario. Cada ejecución usa su carpeta.

```bash
source .venv/bin/activate
mkdir -p runs/estabilizacion-manual
out=$(mktemp -d runs/estabilizacion-manual/run.XXXXXX)
git rev-parse HEAD > "$out/commit.txt"
cat > "$out/restaurante.txt" <<'TEXT'
Cada mesero tiene un mesero_id y un nombre. Cada mesa tiene un mesa_id y un número de mesa único. Cada platillo tiene un platillo_id, un nombre y un precio vigente.
Cada orden tiene un orden_id, fecha, estado, un mesero responsable y una mesa. Una orden tiene varios detalles. Cada detalle tiene un detalle_id y referencia una orden y un platillo. Registra cantidad y precio unitario cobrado. Conserva los precios históricos y toma el total de la orden de sus detalles.
TEXT
cat > "$out/estudiantes.txt" <<'TEXT'
Registra estudiantes con identificador y nombre. Cada estudiante pertenece a un curso identificado por curso_id. Cada curso tiene un nombre. estudiante_id determina el nombre y el curso del estudiante. curso_id determina el nombre del curso.
TEXT
export OLLAMA_CONTEXT_LENGTH=8192 OLLAMA_NUM_PREDICT=4096 OLLAMA_THINK=false
export OLLAMA_TEMPERATURE=0 OLLAMA_SEED=42 OLLAMA_STREAM_GUARD=1 OLLAMA_SEND_ARRAY_LIMITS=1
unset OLLAMA_TOP_P OLLAMA_DEEPSEEK_PROFILE OLLAMA_RETRY_NUM_PREDICT
unset OLLAMA_ANALYST_NUM_PREDICT OLLAMA_DICTIONARY_NUM_PREDICT OLLAMA_CODER_NUM_PREDICT OLLAMA_SINGLE_NUM_PREDICT

OLLAMA_JSON_RETRIES=1 python -m modelador --provider ollama --model qwen3.5:4b design \
  "$out/restaurante.txt" --mode multi --timeout 240 --postgres-dsn modelador_lab --output "$out/restaurante" || test "$?" -eq 1
OLLAMA_JSON_RETRIES=0 python -m modelador --provider ollama --model qwen3.5:4b design \
  "$out/estudiantes.txt" --mode single --timeout 240 --postgres-dsn modelador_lab --output "$out/estudiantes" || test "$?" -eq 1
```

Para repetir el fallo histórico, extrae solo el texto de la evidencia.
Ejecuta cada variante secuencialmente y conserva su propio directorio.
Iguala el estado cold o warm para comparar latencias y cambia una
variable a la vez.

```bash
python - "$out" <<'PY'
import json, sys
from pathlib import Path
source = Path("runs/fase3-interfaz/restaurante_repeticion_error.json")
Path(sys.argv[1], "restaurante_original.txt").write_text(json.loads(source.read_text())["result"]["requirements"])
PY

for bounded in 0 1; do
  OLLAMA_SEND_ARRAY_LIMITS="$bounded" OLLAMA_JSON_RETRIES=0 OLLAMA_STREAM_GUARD=1 \
    python -m modelador --provider ollama --model qwen3.5:4b design \
    "$out/restaurante_original.txt" --mode multi --timeout 240 --postgres-dsn modelador_lab \
    --output "$out/restaurante_original_schema_$bounded" || test "$?" -eq 1
done
```

Los resultados incluyen `ollama_limits`, `ollama_budget_usage` y los
parámetros efectivos por intento. Un presupuesto cargado por falta de
reporte equivale al máximo solicitado. Los tokens observados solo se
registran cuando el servidor los reporta.

## 3. Fijar la configuración antes de medir

Usa esta configuración controlada como punto de partida. El comando
`benchmark` desactiva la recuperación interactiva de JSON por agente.
Conserva los reintentos semánticos existentes del modo multi. El
detector y los límites enviados se controlan por separado. El límite de
arreglos y la unicidad en el backend se mantienen.

```bash
source .venv/bin/activate
export OLLAMA_CONTEXT_LENGTH=4096 OLLAMA_NUM_PREDICT=1536 OLLAMA_TEMPERATURE=0
export OLLAMA_SEED=42 OLLAMA_THINK=false OLLAMA_JSON_RETRIES=0
export OLLAMA_STREAM_GUARD=1 OLLAMA_SEND_ARRAY_LIMITS=1
export OLLAMA_MAX_DESIGN_SECONDS=900 OLLAMA_MAX_DESIGN_CALLS=12
export OLLAMA_MAX_DESIGN_OUTPUT_TOKENS=24576
unset OLLAMA_TOP_P OLLAMA_DEEPSEEK_PROFILE OLLAMA_RETRY_NUM_PREDICT
unset OLLAMA_ANALYST_NUM_PREDICT OLLAMA_DICTIONARY_NUM_PREDICT OLLAMA_CODER_NUM_PREDICT OLLAMA_SINGLE_NUM_PREDICT
mkdir -p runs/configuracion-experimental
meta=$(mktemp runs/configuracion-experimental/perfil.XXXXXX)
python - "$meta" <<'PY'
import json, sys
from pathlib import Path
from modelador.adapters.ollama import Ollama
from modelador.evaluation import load_cases
from modelador.provenance import benchmark_provenance
cases = Path("experiments/cases/reference.json")
client = Ollama("qwen3.5:4b", timeout=300)
record = benchmark_provenance(load_cases(cases), cases_path=cases)
record.update(ollama_options=client.ollama_options, ollama_limits=client.limits(recovery=False))
Path(sys.argv[1]).write_text(json.dumps(record, indent=2) + "\n")
PY
git status --short
ollama list
printf 'Configuración registrada en %s\n' "$meta"
```

Para la primera corrida diagnóstica de la nueva serie, con monitor de
recursos, puedes usar el comando siguiente. Usa como ancla de selección
del informe un identificador de la nueva serie.

```bash
python scripts/measure_ollama.py --thermal cold qwen3.5:4b \
  --case matricula_universitaria --mode single --timeout 300 --postgres-dsn modelador_lab
```

[Protocolo de Ollama y análisis de la matriz](experiments/ollama.md).

## 4. Aprovisionar y verificar bases y roles sin tocar los diseños

Usa un clúster de prueba aparte. Los comandos siguientes no cambian la
base de desarrollo y crean un socket local privado y un puerto TCP para
la prueba de Docker. Si el puerto 55484 está ocupado, elige otro y
actualiza el valor en el mismo bloque.

```bash
suite=$(mktemp -d /tmp/modelador-3fn-test.XXXXXX)
mkdir "$suite/socket"
initdb -W --auth-local=trust --auth-host=scram-sha-256 -D "$suite/data"
pg_ctl -D "$suite/data" -l "$suite/postgres.log" \
  -o "-c listen_addresses=127.0.0.1 -k $suite/socket -p 55484" -w start
export PGHOST="$suite/socket" PGPORT=55484
createdb modelador_test
createdb modelador_app_test
PGDATABASE=modelador_app_test psql -X -f scripts/setup_validator_role.sql
PGDATABASE=modelador_app_test psql -X -f scripts/setup_validator_role.sql
PGDATABASE=modelador_app_test psql -X
```

En esa sesión de `psql`, asigna contraseñas diferentes a los dos roles.
Usa caracteres seguros para URL al preparar los DSN del contenedor.

```text
\password modelador_app
\password modelador_validator
\q
```

Comprueba los dos permisos cruzados. PostgreSQL debe denegar ambas
conexiones.

```bash
psql -X -U modelador_validator -d modelador_app_test -c 'SELECT 1'
psql -X -U modelador_app -d modelador_validation -c 'SELECT 1'
```

### Suite completa

```bash
export TEST_QUOTA_DATABASE_URL="host=$PGHOST port=$PGPORT dbname=modelador_test"
export TEST_ISOLATED_APP_URL="host=$PGHOST port=$PGPORT dbname=modelador_app_test user=modelador_app"
export TEST_ISOLATED_VALIDATION_URL="host=$PGHOST port=$PGPORT dbname=modelador_validation user=modelador_validator"
python -m ruff check .
python -m pytest -q
```

### Imagen Docker en Linux

Usa los DSN TCP del clúster de prueba. El perfil remoto y la clave
ficticios permiten probar el arranque y la salud sin una generación.

```bash
docker build -t modelador-3fn:local .
read -rsp 'Contraseña de modelador_app de prueba: ' app_pg_password
printf '\n'
read -rsp 'Contraseña de modelador_validator de prueba: ' validation_pg_password
printf '\n'
export DATABASE_URL="postgresql://modelador_app:$app_pg_password@127.0.0.1:55484/modelador_app_test"
export VALIDATION_DATABASE_URL="postgresql://modelador_validator:$validation_pg_password@127.0.0.1:55484/modelador_validation"
unset app_pg_password validation_pg_password
export APP_ENV=production APP_ORIGIN=https://demo.test APP_SECURE_COOKIES=true PORT=18765
export APP_PASSWORD='solo-pruebas-locales'
export SESSION_SECRET="$(python -c 'import secrets; print(secrets.token_urlsafe(36))')"
export LLM_PROVIDER=openrouter OPENROUTER_MODEL=example/test:free OPENROUTER_API_KEY=prueba-sin-red
docker run -d --rm --name modelador-smoke --network host \
  -e DATABASE_URL -e VALIDATION_DATABASE_URL -e APP_ENV -e APP_ORIGIN \
  -e APP_PASSWORD -e SESSION_SECRET -e APP_SECURE_COOKIES -e PORT \
  -e LLM_PROVIDER -e OPENROUTER_MODEL -e OPENROUTER_API_KEY modelador-3fn:local
curl -fsS --retry 12 --retry-connrefused --retry-delay 1 http://127.0.0.1:18765/healthz
curl -sS -o /dev/null -w '%{http_code}\n' http://127.0.0.1:18765/
docker logs modelador-smoke
docker stop modelador-smoke
pg_ctl -D "$suite/data" -m fast -w stop
```

Salud devuelve `{"status":"ok"}` y la raíz devuelve HTTP 303. Cierra la
terminal de pruebas antes de volver a usar el DSN del desarrollo.
[Guía de despliegue público](despliegue-render.md).
