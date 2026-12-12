#!/usr/bin/env bash
set -euo pipefail

cd "$(git rev-parse --show-toplevel)"
export OLLAMA_HOST=127.0.0.1:11435
export REVISION_PG_DSN="host=$PWD/.revision/postgres/socket port=55432 dbname=eval3fn"
ollama="$PWD/.revision/runtimes/ollama/bin/ollama"
for model in gemma3:4b-it-q4_K_M llama3.1:8b-instruct-q4_K_M ministral-3:3b-instruct-2512-q4_K_M; do
    "$ollama" pull "$model" > ".revision/logs/modelo-${model/:/-}.log" 2>&1
done
while read -r resident _; do
    if [[ -n "$resident" && "$resident" != NAME ]]; then
        "$ollama" stop "$resident"
    fi
done < <("$ollama" ps)
server_pid="$(systemctl --user show -p MainPID --value modelador-revision-ollama)"
exec "$PWD/.venv/bin/python" scripts/revision/replacement.py .revision/corpus.json .revision/preliminar-tres-modelos \
    --case matricula_universitaria --case pedidos_tienda --case citas_clinica \
    --pilot --ollama-pid "$server_pid"
