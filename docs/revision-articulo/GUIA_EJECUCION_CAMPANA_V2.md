# Guía de ejecución futura — campaña externa V2

**No ejecutar ahora.** Faltan aprobación específica del [protocolo](PROTOCOLO_EXPERIMENTAL_DEFINITIVO_V2.md), congelación y autorización **independiente** de inferencias. La [guía de congelación](GUIA_CONGELACION_REFERENCIAS_V2.md) precede a estos pasos. El plan candidato no admite `--execute`.

## Integridad, recursos y servicios (solo lectura)

```bash
cd /home/renzo/Documents/articulo
source .venv/bin/activate
export PYTHONPATH="$PWD:$PWD/src"
python scripts/revision_v2/reanalyze.py --verify-only
sha256sum /tmp/rschema-v2-locked/annotation.jsonl docs/revision-articulo/PROTOCOLO_EXPERIMENTAL_DEFINITIVO_V2.md
python -m pytest -q
ruff check src scripts tests
git diff --check
free -h
nvidia-smi --query-gpu=name,memory.total,memory.used,utilization.gpu --format=csv,noheader
curl -fsS http://127.0.0.1:11434/api/version
curl -fsS http://127.0.0.1:11434/api/tags > /tmp/ollama-tags-v2.json
curl -fsS http://127.0.0.1:11434/api/ps > /tmp/ollama-residentes-v2.json
pg_isready -h /run/postgresql -d modelador_revision_v2_lab
psql -h /run/postgresql -d modelador_revision_v2_lab -Atqc 'SHOW server_version;'
```

Compara los digests completos de `/tmp/ollama-tags-v2.json` con los `model_digest` del plan congelado. Comprueba RAM, swap, VRAM y carga competidora. Estas consultas GET no precargan modelos. El monitor registrará recursos globales y por PID; el cambio de residente y calentamiento se registran en **preparación**, fuera del intervalo de diseño.

## Autorización posterior e independiente

Solo después de aprobar el protocolo, ejecuta `freeze_references_v2.py` según la guía de congelación. Comprueba `plan.json`, `provenance.json` y seis referencias. Congelar no crea autorización de campaña. Cuando decidas expresamente iniciar inferencias, prepara un archivo privado `autorizacion-ejecucion.json` con `authorized=true`, tu identificación, fecha y `plan_sha256` calculado así:

```bash
python - <<'PY'
import hashlib, json
from pathlib import Path
plan = json.loads(Path('runs/revision-v2/referencias-congeladas-fase07-v1/plan.json').read_text())
print(hashlib.sha256(json.dumps(plan, sort_keys=True).encode()).hexdigest())
PY
```

No existe ese archivo hoy. `campaign_v2.py` exige el hash, `--execute` y exactamente un `--slot` o `--block`.

## Bloques manejables

Empieza por **un puesto** y revisa sus recursos. Después agrupa seis puestos por caso y perfil (Single/Multi × tres semillas), con carpeta propia para cada grupo. Ejemplo **solo tras ambas aprobaciones**:

```bash
python scripts/revision_v2/campaign_v2.py \
  --schemas /tmp/rschema-v2-locked/annotation.jsonl \
  --plan runs/revision-v2/referencias-congeladas-fase07-v1/plan.json \
  --references-dir runs/revision-v2/referencias-congeladas-fase07-v1/references \
  --approval runs/revision-v2/referencias-congeladas-fase07-v1/autorizacion-ejecucion.json \
  --output runs/revision-v2/campana-externa-real-v1/bloque-a7dc-qwen4b \
  --execute --slot 67552f0a13602ec03b41a7dc-qwen4b-single-11
```

Para los seis puestos del mismo caso y perfil, reutiliza **esa carpeta**; los completos devuelven `existing`:

```bash
python - <<'PY' > /tmp/fase-v2-bloque-slots.txt
import json
from pathlib import Path
plan = json.loads(Path('runs/revision-v2/referencias-congeladas-fase07-v1/plan.json').read_text())
for slot in plan['slots']:
    if slot['case'] == '67552f0a13602ec03b41a7dc' and slot['configuration'] == 'qwen4b':
        print(slot['id'])
PY
while IFS= read -r slot_id; do
  python scripts/revision_v2/campaign_v2.py \
    --schemas /tmp/rschema-v2-locked/annotation.jsonl \
    --plan runs/revision-v2/referencias-congeladas-fase07-v1/plan.json \
    --references-dir runs/revision-v2/referencias-congeladas-fase07-v1/references \
    --approval runs/revision-v2/referencias-congeladas-fase07-v1/autorizacion-ejecucion.json \
    --output runs/revision-v2/campana-externa-real-v1/bloque-a7dc-qwen4b \
    --execute --slot "$slot_id" || break
done < /tmp/fase-v2-bloque-slots.txt
```

Repite con los otros casos/perfiles cambiando filtros y carpeta. `--block ID_DEL_CASO` procesa 24 puestos seguidos y puede durar muchas horas. El orden del plan (caso→perfil→modo→semilla) puede influir en calentamiento y memoria; documenta las condiciones iniciales. Cada puesto guarda JSON, CSV de recursos, salud de monitor, preparación, tiempos por agente y un `*-semantic.json` inicialmente pendiente de alineación. La validación SQL automática comprueba el DDL en la base dedicada con transacción revertida; `data_status` sigue pendiente hasta usar fixtures específicos.

## Progreso e incidencias

```bash
find runs/revision-v2/campana-externa-real-v1 -name '*-resources.csv' -o -name '*-semantic.json'
find runs/revision-v2/campana-externa-real-v1 -name '*-incidence-*.json' -o -name '*-started.json'
```

Un registro completo se reanuda sin inferencia duplicada. Ante incidencia o marcador `-started.json` sin resultado, conserva la carpeta y crea otra para **ese puesto** con vínculo documentado; no borres evidencia ni selecciones el mejor intento. Clasifica por separado fallo previo, timeout, cancelación manual, monitor y rechazo formal. El límite global de 1800 s no se reinicia por agente.

## SQL con datos, evaluación y exportación

Después de cada bloque, crea fixtures válidos e inválidos para los nombres/tipos **efectivos** y ejecuta `sql_data_checks.py` hacia carpeta nueva; verifica SQLSTATE, rollback y eliminación de esquema. No reutilices fixtures incompatibles. Para revisión semántica ciega en lo posible, prepara un paquete sin perfil/modo/semilla/tiempo/aceptación:

```bash
python scripts/revision_v2/blind_alignment_packet_v2.py \
  --record runs/revision-v2/campana-externa-real-v1/bloque-a7dc-qwen4b/ID_DEL_PUESTO.json \
  --reference runs/revision-v2/referencias-congeladas-fase07-v1/references/67552f0a13602ec03b41a7dc.json \
  --output runs/revision-v2/alineaciones-privadas-v1/PAQUETE_CIEGO.json
```

En una **copia privada** del paquete completa `reviewer`, `rationale`, atributos, tablas, roles FK y evidencia textual de adicionales; conserva `version`, `run_sha256` y `reference_sha256`. Después, sin nueva inferencia:

```bash
python scripts/revision_v2/evaluate_external_v2.py \
  --record runs/revision-v2/campana-externa-real-v1/bloque-a7dc-qwen4b/ID_DEL_PUESTO.json \
  --reference runs/revision-v2/referencias-congeladas-fase07-v1/references/67552f0a13602ec03b41a7dc.json \
  --alignment runs/revision-v2/alineaciones-privadas-v1/PAQUETE_CIEGO.json \
  --output runs/revision-v2/evaluacion-externa-v1/ID_DEL_PUESTO.json
python scripts/revision_v2/export_campaign_v2.py \
  --plan runs/revision-v2/referencias-congeladas-fase07-v1/plan.json \
  --inputs runs/revision-v2/campana-externa-real-v1 \
  --output runs/revision-v2/exportacion-campana-v1
sha256sum runs/revision-v2/exportacion-campana-v1/*
tar -czf runs/revision-v2/exportacion-campana-v1.tar.gz -C runs/revision-v2 exportacion-campana-v1
sha256sum runs/revision-v2/exportacion-campana-v1.tar.gz
```

Los nombres en mayúsculas son marcadores a sustituir. La exportación conserva intentos y duplicaciones; no equivale al análisis estadístico. No publiques los JSONL ni las fichas privadas de RSchema.
