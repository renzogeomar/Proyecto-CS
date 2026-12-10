#!/usr/bin/env bash
set -euo pipefail

cd "$(git rev-parse --show-toplevel)"
while systemctl --user is-active --quiet modelador-revision-campana-etapa1.service; do
    sleep 30
done

for block in presupuesto-1536 presupuesto-3072 semillas rschema-muestra; do
    folder=".revision/campana-$block"
    .venv/bin/python scripts/revision/summarize.py "$folder" > "$folder/resumen.json"
done

.venv/bin/python - <<'PY'
import json
from pathlib import Path

summary = json.loads(Path(".revision/campana-rschema-muestra/resumen.json").read_text())
if summary["recorded"] != summary["planned"]:
    raise SystemExit("La muestra del Modelador aún está incompleta")
PY

trap 'bash scripts/revision/build_five_models.sh' EXIT
.venv/bin/python scripts/revision/schemaagent_campaign.py \
    .revision/corpus-rschema-muestra.json .revision/SchemaAgent .revision/campana-schemaagent
