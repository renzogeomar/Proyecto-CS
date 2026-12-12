# Validación PostgreSQL pendiente del piloto complementario

Los seis DDL aceptados y fixtures están en `runs/revision-v2/piloto-complementario-ddl-v1/`. Son cinco SQL distintos: Qwen 9B Multi y DeepSeek raw-prefill Multi tienen el mismo SHA. La compilación y la coincidencia de FK compiladas con FK derivadas fueron verificadas sin conexión. `postgres_status=not_executed` para los seis. `pk.status=reference_absent` significa que falta una lista independiente de PK de referencia; las PK presentes en el DDL sí se prueban con datos, sin atribuirles corrección semántica externa.

Los fixtures se generaron de los nombres y tipos **efectivos**: Qwen 4B usa BIGINT y nombres españoles; Qwen 9B Single usa UUID; Qwen 9B Multi/DeepSeek raw Multi usan INTEGER; DeepSeek estándar Multi usa TEXT. Cada diseño tiene 12 o 13 operaciones: inserciones válidas, PK simple y compuesta duplicadas (`23505`), tres FK inexistentes aisladas (`23503`) y NULL en PK (`23502`); tres esquemas con `grade NOT NULL` tienen además un negativo específico. Los seis DDL no declaran UNIQUE alternativa fuera de PK, por lo que no existe una restricción de esa clase que se pueda acreditar. Total preparado: **75 operaciones**. No se reutilizó el fixture UUID de DeepSeek raw Single.

`sql_data_checks.py` exige exactamente la base local `modelador_revision_v2_lab` por socket, crea un esquema temporal, usa SQL parametrizado y savepoints, revierte la transacción y comprueba que el esquema desapareció. Ejecuta personalmente estos comandos cuando PostgreSQL esté libre:

```bash
cd /home/renzo/Documents/articulo
export PYTHONPATH="$PWD/src"
unset PGSERVICE PGSERVICEFILE PGHOST PGHOSTADDR PGPORT PGDATABASE PGOPTIONS
mkdir -p runs/revision-v2/sql-complementario-local-v1
for slot in \
  viabilidad-qwen4b-single-42 \
  viabilidad-qwen4b-multi-42 \
  viabilidad-qwen9b-single-42 \
  viabilidad-qwen9b-multi-42 \
  viabilidad-deepseek-standard-multi-42 \
  viabilidad-deepseek-raw-multi-42; do
  .venv/bin/python scripts/revision_v2/sql_data_checks.py \
    --dsn modelador_revision_v2_lab \
    --ddl "runs/revision-v2/piloto-complementario-ddl-v1/$slot.sql" \
    --operations "runs/revision-v2/piloto-complementario-ddl-v1/$slot-operations.json" \
    --output "runs/revision-v2/sql-complementario-local-v1/$slot.json" || break
done
```

Comprueba los seis resultados y las 75 operaciones:

```bash
.venv/bin/python - <<'PY'
import json
from pathlib import Path
p = Path('runs/revision-v2/sql-complementario-local-v1')
rows = [json.loads(x.read_text()) for x in sorted(p.glob('viabilidad-*.json'))]
assert len(rows) == 6, f'Solo hay {len(rows)} resultados'
assert all(x['passed'] and x['rolled_back'] and x['schema_absent_after'] for x in rows)
assert sum(len(x['operations']) for x in rows) == 75
assert all(all(op['passed'] for op in x['operations']) for x in rows)
print('SQL complementario: 6 DDL, 75/75 operaciones, esquemas revertidos')
PY
```

Si una operación falla, conserva ese resultado y usa una carpeta nueva para cualquier fixture corregido; no cambies el SQL histórico ni ajustes el SQLSTATE esperado para ocultar una violación simultánea. La validación DDL, las restricciones con datos y la calidad semántica son resultados distintos. El SQL histórico 22/22 y el raw Single 16/16 permanecen como evidencias previas independientes.
