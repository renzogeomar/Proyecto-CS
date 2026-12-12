# Comandos locales de las correcciones V2

Ejecutar desde `/home/renzo/Documents/articulo`. No se deben reutilizar destinos ya existentes.

```bash
cd /home/renzo/Documents/articulo
export PYTHONPATH="$PWD/src"
.venv/bin/python scripts/revision_v2/reanalyze.py --verify-only
.venv/bin/python -m pytest -q tests/test_lab_correction_v2.py tests/test_laboratory_v2.py
.venv/bin/ruff check src scripts tests
git diff --check
```

**SQL, solo en la base local dedicada ya preparada:** mantener el DDL extraído por ID y hash, usar los fixtures V2 y escribir resultados nuevos.

```bash
unset PGHOST PGHOSTADDR PGPORT PGDATABASE PGSERVICE PGSERVICEFILE PGOPTIONS
for caso in matricula_universitaria pedidos_tienda citas_clinica; do
  .venv/bin/python scripts/revision_v2/sql_data_checks.py \
    --dsn modelador_revision_v2_lab \
    --ddl "runs/revision-v2/ddl-qwen4b-v1/${caso}.sql" \
    --operations "experiments/revision_v2/sql_fixtures_v2/${caso}.json" \
    --output "runs/revision-v2/sql-local-v2/${caso}.json"
done
```

Revisar que `passed=true`, `schema_absent_after=true` y que el negativo FK de pedidos/citas devuelva `23503`. Las operaciones válidas, PK, NOT NULL y FK suman 22 comprobaciones en estos fixtures; UNIQUE alternativas y CHECK son no aplicables para estos tres DDL. Detenerse si aparece otro SQLSTATE; conservar el JSON y revisar la restricción concreta.

**RSchema:** los JSONL verificados están en `/tmp/rschema-v2-locked/`. El manifiesto nuevo ya existe en `runs/revision-v2/rschema-candidatos-v2/`; para reproducir, elegir otra ruta nueva:

```bash
.venv/bin/python scripts/revision_v2/select_rschema.py \
  --schemas /tmp/rschema-v2-locked/annotation.jsonl \
  --ddl /tmp/rschema-v2-locked/annotation_ddl.jsonl \
  --output runs/revision-v2/rschema-candidatos-v2-reproduccion
.venv/bin/python scripts/revision_v2/private_forms.py \
  --schemas /tmp/rschema-v2-locked/annotation.jsonl \
  --manifest runs/revision-v2/rschema-candidatos-v2-reproduccion/manifest.json \
  --output runs/revision-v2/rschema-candidatos-v2-reproduccion/fichas_privadas
```

Las fichas contienen texto de terceros. Permanecen privadas y requieren dos revisores independientes, adjudicación de DF, PK/FK y roles, y aprobación del catálogo antes de la campaña.

**Piloto:** reanalizar evidencia sin inferir:

```bash
.venv/bin/python scripts/revision_v2/summarize_pilot.py \
  --input runs/revision-v2/piloto-real-v2 \
  --output runs/revision-v2/piloto-analisis-v2-reproduccion
```

Tras aprobar la [enmienda](ENMIENDA_PILOTO_1800.md), preparar un plan nuevo y examinarlo; `--make-plan` consulta solo metadatos locales de Ollama:

```bash
.venv/bin/python scripts/revision_v2/pilot_ollama.py \
  --make-plan runs/revision-v2/piloto-plan-1800-local.json --timeout 1800
.venv/bin/python scripts/revision_v2/pilot_ollama.py \
  --plan runs/revision-v2/piloto-plan-1800-local.json
```

La ejecución manual posterior requiere `--execute --slot <ID>` y una carpeta nueva; seguir [GUIA_PILOTO_REAL_V2.md](GUIA_PILOTO_REAL_V2.md). No ejecutar inferencias mientras se revisa esta corrección.
