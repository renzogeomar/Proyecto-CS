#!/usr/bin/env bash
set -euo pipefail

cd "$(git rev-parse --show-toplevel)"
export CARDWIRE_ALLOW=1
export REVISION_PG_DSN="host=$PWD/.revision/postgres/socket port=55432 dbname=eval3fn"
python="$PWD/.venv/bin/python"
run_name="${1:-preliminar-original}"
export OLLAMA_HOST=127.0.0.1:11435

while systemctl --user is-active --quiet modelador-revision-piloto; do
    sleep 20
done

modelctl="$PWD/.revision/runtimes/ollama/bin/ollama"
while read -r resident _; do
    if [[ -n "$resident" && "$resident" != NAME ]]; then
        "$modelctl" stop "$resident"
    fi
done < <("$modelctl" ps)

manual_gpu_threshold=200
until gpu_processes="$(nvidia-smi --query-compute-apps=pid,used_gpu_memory --format=csv,noheader,nounits)" &&
      ! awk -F, -v threshold="$manual_gpu_threshold" \
        '$2 ~ /^[[:space:]]*[0-9]+[[:space:]]*$/ && $2+0>=threshold {found=1} END {exit !found}' <<< "$gpu_processes"; do
    sleep 30
done

server_pid="$(systemctl --user show -p MainPID --value modelador-revision-ollama)"
"$python" scripts/revision/experimental.py .revision/corpus.json ".revision/$run_name" \
    --case matricula_universitaria --case pedidos_tienda --case citas_clinica \
    --pilot --ollama-pid "$server_pid"

"$python" -c 'import json; print(json.load(open(".revision/corpus.json"))["cases"][0]["requirements"]["es"])' |
    "$python" scripts/revision/schemaagent_local.py .revision/SchemaAgent ".revision/$run_name-schemaagent" \
        --model qwen3.5:4b
"$python" scripts/revision/translate_corpus.py .revision/corpus.json .revision/rschema-es
