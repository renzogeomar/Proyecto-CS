#!/usr/bin/env bash
# Orquesta la campaña de la revisión 07 compartiendo el namespace de PID con
# Ollama para poder medir CPU, RAM y VRAM del proceso y de sus runners.
set -euo pipefail

cd "$(git rev-parse --show-toplevel)"
mode="${1:-full}"
export REVISION_PG_DSN="${REVISION_PG_DSN:?Define REVISION_PG_DSN con la conexion de PostgreSQL 18.7}"
export OLLAMA_HOST="127.0.0.1:11435"
export OLLAMA_MODELS="$PWD/.revision/models"
export OLLAMA_NUM_PARALLEL=1
export OLLAMA_MAX_LOADED_MODELS=1
export CARDWIRE_ALLOW=1

mkdir -p .revision/logs
exec 9>.revision/run.lock
flock -n 9 || { echo "Ya hay una campaña en ejecución." >&2; exit 1; }

log() { printf '%s %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$*" | tee -a .revision/logs/campaign.log; }

if curl -sf http://127.0.0.1:11435/api/version >/dev/null 2>&1; then
    echo "El puerto 11435 ya está ocupado por otro servidor; deténlo antes de continuar." >&2
    exit 1
fi

log "Iniciando Ollama 0.40.22 en 11435"
/usr/local/bin/ollama serve >.revision/logs/ollama.log 2>&1 &
SERVER=$!
echo "$SERVER" >.revision/ollama.pid
cleanup() {
    kill "$SERVER" 2>/dev/null || true
    wait "$SERVER" 2>/dev/null || true
}
trap cleanup EXIT

for _ in $(seq 1 60); do
    if curl -sf http://127.0.0.1:11435/api/version >/dev/null 2>&1; then break; fi
    sleep 1
done
curl -sf http://127.0.0.1:11435/api/version >/dev/null || { echo "Ollama no arrancó." >&2; exit 1; }
log "Servidor Ollama PID $SERVER"

log "Verificando PostgreSQL antes de ejecutar inferencias"
if ! .venv/bin/python - "$REVISION_PG_DSN" <<'PY'
import sys
import psycopg

dsn = sys.argv[1]
if "password" not in dsn:
    raise SystemExit("El DSN no incluye password")
with psycopg.connect(dsn, connect_timeout=5) as connection:
    version = connection.execute("SELECT version()").fetchone()[0]
    if not version.startswith("PostgreSQL 18.7"):
        raise SystemExit(f"Se esperaba PostgreSQL 18.7: {version[:40]}")
print(version.split(",")[0])
PY
then
    log "PostgreSQL no responde o no es 18.7: se detiene la campaña"
    exit 1
fi
log "PostgreSQL 18.7 conectado"

log "Descargando/verificando los cinco modelos"
for model in \
    qwen3.5:4b \
    qwen3.5:9b \
    gemma3:4b-it-q4_K_M \
    llama3.1:8b-instruct-q4_K_M \
    ministral-3:3b-instruct-2512-q4_K_M; do
    log "pull $model"
    /usr/local/bin/ollama pull "$model" >>.revision/logs/pull.log 2>&1
done
/usr/local/bin/ollama list | tee -a .revision/logs/campaign.log

run() {
    local label="$1"; shift
    local attempts=0
    # Reintenta el bloque completo: los manifiestos hacen que solo se ejecuten
    # las tareas pendientes, así que un fallo de warmup o de memoria no pierde
    # las ejecuciones ya registradas.
    while (( attempts < 4 )); do
        attempts=$((attempts + 1))
        log "INICIO $label (intento $attempts)"
        if .venv/bin/python "$@" 2>&1 | tee -a .revision/logs/campaign.log; then
            log "FIN $label"
            return 0
        fi
        log "REINTENTO $label tras fallo"
        sleep 30
    done
    log "ABORTA $label tras $attempts intentos"
    return 1
}

common=(--url http://127.0.0.1:11435 --postgres "$REVISION_PG_DSN" --ollama-pid "$SERVER")

if [[ "$mode" == "preflight" ]]; then
    run preflight scripts/revision/experimental.py .revision/corpus.json .revision/preflight \
        --case matricula_universitaria --configuration qwen4b --method single \
        --block quality --pilot "${common[@]}"
    .venv/bin/python scripts/revision/environment.py --url http://127.0.0.1:11435 \
        --postgres "$REVISION_PG_DSN" >.revision/preflight/entorno.json
    log "Preflight completado"
    exit 0
fi

run piloto-qwen scripts/revision/experimental.py .revision/corpus.json .revision/preliminar-gpu-libre-20261206 \
    --case matricula_universitaria --case pedidos_tienda --case citas_clinica \
    --configuration qwen4b --configuration qwen9b --pilot "${common[@]}"

run piloto-tres-modelos scripts/revision/replacement.py .revision/corpus.json .revision/preliminar-tres-modelos \
    --case matricula_universitaria --case pedidos_tienda --case citas_clinica --pilot "${common[@]}"

run presupuesto-1536 scripts/revision/campaign.py .revision/corpus.json .revision/campana-presupuesto-1536 \
    --configuration llama31-8b --method single --case pedidos_tienda --case citas_clinica \
    --block quality --pilot "${common[@]}"

run presupuesto-3072 scripts/revision/campaign.py .revision/corpus.json .revision/campana-presupuesto-3072 \
    --configuration llama31-8b --method single --case pedidos_tienda --case citas_clinica \
    --block quality --pilot --output-tokens 3072 "${common[@]}"

run semillas scripts/revision/campaign.py .revision/corpus.json .revision/campana-semillas \
    --block quality --quality-seed 11 --quality-seed 23 \
    --case matricula_universitaria --case pedidos_tienda --case citas_clinica "${common[@]}"

run rschema scripts/revision/campaign.py .revision/corpus-rschema-muestra.json .revision/campana-rschema-muestra \
    --block quality --pilot "${common[@]}"

run schemaagent scripts/revision/schemaagent_campaign.py .revision/corpus-rschema-muestra.json \
    .revision/upstream/LLM4DBdesign .revision/campana-schemaagent-reintento

for folder in campana-presupuesto-1536 campana-presupuesto-3072 campana-semillas campana-rschema-muestra; do
    .venv/bin/python scripts/revision/summarize.py ".revision/$folder" >".revision/$folder/resumen.json"
done
.venv/bin/python scripts/revision/environment.py --url http://127.0.0.1:11435 \
    --postgres "$REVISION_PG_DSN" >.revision/entorno.json

.venv/bin/python scripts/revision/active_pilot.py paper-cinco-modelos/generated
.venv/bin/python scripts/revision/campaign_report.py paper-cinco-modelos/generated \
    --report paper/RESPUESTA_REVISION_07.md
log "Campaña y tablas completadas"
