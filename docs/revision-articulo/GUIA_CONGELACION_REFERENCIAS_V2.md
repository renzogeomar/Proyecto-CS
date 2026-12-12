# Congelación privada de seis referencias V2

**Ahora:** los seis criterios y la metodología sin especialistas están aprobados, documentados en `runs/revision-v2/referencias-revisadas-fase07-v1/decisiones-investigador.json`. El archivo conserva `protocol_approved=false`; **no ejecutes la congelación** hasta aprobar específicamente el presupuesto y el [protocolo candidato](PROTOCOLO_EXPERIMENTAL_DEFINITIVO_V2.md). Congelar referencias tampoco autoriza inferencias.

## Comprobaciones de procedencia sin inferencia

```bash
cd /home/renzo/Documents/articulo
export PYTHONPATH="$PWD:$PWD/src"
printf '%s  %s\n' \
  3ab18c248076f2df7ed4f82b3f8e4dc670b6973a1ce5d65caf3930aed9b7c4e4 \
  /tmp/rschema-v2-locked/annotation.jsonl | sha256sum -c -
```

`annotation_ddl.jsonl` falta en esta sesión. Si sigue ausente, restaura **exactamente** la versión del commit fijado, fuera de Git, y comprueba el hash:

```bash
mkdir -p /tmp/rschema-v2-locked
curl -fL \
  'https://raw.githubusercontent.com/hnuGraph/LLM4DBdesign/5eda099db3d9b768e5b532b5abc9f8fe117be85f/datasets/RSchema/annotation_ddl.jsonl' \
  -o /tmp/rschema-v2-locked/annotation_ddl.jsonl
printf '%s  %s\n' \
  ce17d9aac0acba21b6d91aff9af1d3663ce1598176dea391b04dbfcb16a4f2e6 \
  /tmp/rschema-v2-locked/annotation_ddl.jsonl | sha256sum -c -
```

La comparación de los seis requisitos, esquemas y FK con `annotation.jsonl`, los hashes individuales y la reversibilidad ya constan en el manifiesto privado de fase 07. Para verificar de nuevo los resultados matemáticos sin tocar las fichas:

```bash
.venv/bin/python - <<'PY'
import json
from pathlib import Path
import sys
sys.path.insert(0, 'scripts/revision_v2')
from recalculate_reference_v2 import recalculate
root = Path('runs/revision-v2/referencias-revisadas-fase07-v1')
files = sorted(root.glob('675*.json'))
assert len(files) == 6
for path in files:
    reference = json.loads(path.read_text())
    assert recalculate(reference) == reference, path.name
print('Seis fichas coherentes; protocolo y ejecución aún bloqueados')
PY
```

## Decisión pendiente del investigador

Revisa el documento del protocolo, en particular `num_ctx=16384`, `num_predict=8192` por consulta, 1800 s por consulta y global, 144 puestos/288 consultas, orden secuencial, monitor y reglas de evaluación. Si lo apruebas, comunica expresamente la aprobación de **esa configuración y del hash del documento**. La aprobación previa de los seis criterios no cubre este paso. Si cambias el protocolo, se recalcula el hash y se prepara un plan nuevo antes de congelar.

Solo tras esa declaración, copia el archivo de decisiones a un **nombre privado nuevo** y completa manualmente `protocol_approved=true`, `protocol_rationale` y `protocol_approval_source` con el texto real de tu decisión. Conserva `campaign_execution_authorized=false`. El campo `protocol_sha256` debe igualar:

```bash
sha256sum docs/revision-articulo/PROTOCOLO_EXPERIMENTAL_DEFINITIVO_V2.md
```

El congelador verifica: identidad del investigador, procedencia y alcance de aprobación, seis decisiones individuales con SHA vigente, JSONL original, manifiesto de selección, requisitos y esquemas fuente, FK/PK, recálculo matemático, hash del protocolo y carpeta nueva. Si todo pasa, crea `plan.json`, seis referencias congeladas y `provenance.json` con hashes de código, referencias, decisiones, selección, JSONL y protocolo. Comando **para después de aprobar el protocolo**:

```bash
.venv/bin/python scripts/revision_v2/freeze_references_v2.py \
  --approve \
  --candidates runs/revision-v2/referencias-revisadas-fase07-v1 \
  --decisions runs/revision-v2/referencias-revisadas-fase07-v1/decisiones-protocolo-aprobado.json \
  --schemas /tmp/rschema-v2-locked/annotation.jsonl \
  --selection runs/revision-v2/rschema-candidatos-v2/manifest.json \
  --output runs/revision-v2/referencias-congeladas-fase07-v1
```

La salida debe ser nueva; nunca edites las fichas candidatas ni el archivo de decisiones original. La prueba de fase 07 verifica que el archivo actual, con `protocol_approved=false`, **no puede congelar**. El congelador no crea un archivo de autorización de campaña. La [guía de ejecución](GUIA_EJECUCION_CAMPANA_V2.md) reserva ese paso para otra decisión tuya.
