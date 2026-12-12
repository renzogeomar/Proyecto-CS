#!/usr/bin/env bash
set -euo pipefail

cd "$(git rev-parse --show-toplevel)"
export REVISION_PG_DSN="host=$PWD/.revision/postgres/socket port=55432 dbname=eval3fn"
server_pid="$(systemctl --user show -p MainPID --value modelador-revision-ollama)"
.venv/bin/python - <<'PY'
import os
import psycopg

with psycopg.connect(os.environ["REVISION_PG_DSN"], connect_timeout=5) as connection:
    assert connection.execute("SELECT 1").fetchone() == (1,)
PY

runner=(.venv/bin/python scripts/revision/campaign.py --ollama-pid "$server_pid")
llama=(--configuration llama31-8b --method single --case pedidos_tienda --case citas_clinica --block quality --pilot)

"${runner[@]}" .revision/corpus.json .revision/campana-presupuesto-1536 "${llama[@]}"
"${runner[@]}" .revision/corpus.json .revision/campana-presupuesto-3072 "${llama[@]}" --output-tokens 3072
"${runner[@]}" .revision/corpus.json .revision/campana-semillas --block quality --quality-seed 11 --quality-seed 23 \
    --case matricula_universitaria --case pedidos_tienda --case citas_clinica
"${runner[@]}" .revision/corpus-rschema-muestra.json .revision/campana-rschema-muestra --block quality --pilot
