# Validación local V2

Ejecutar desde la raíz. Los comandos de verificación no infieren texto.

```bash
cd /home/renzo/Documents/articulo
export PYTHONPATH="$PWD/src"
.venv/bin/python scripts/revision_v2/reanalyze.py --verify-only
.venv/bin/python - <<'PY'
import hashlib,json,pathlib
p=pathlib.Path('runs/revision-v2/reanalisis-v1/sha256_salida.json')
d=json.loads(p.read_text())['files']
assert len(d)==8 and all(hashlib.sha256((p.parent/k).read_bytes()).hexdigest()==v for k,v in d.items())
print('8 hashes V2 intactos')
PY
.venv/bin/python -m pytest -q tests/test_laboratory_v2.py tests/test_evaluation_v2.py tests/test_reanalysis_v2.py
timeout 40 .venv/bin/python -m pytest -q
.venv/bin/python -m pytest -q --ignore=tests/test_web_security.py
.venv/bin/ruff check src scripts tests
git diff --check
```

Para TestClient en terminal real, repetir el control mínimo y la prueba específica siguiendo [diagnóstico](DIAGNOSTICO_TESTCLIENT.md). Si se dispone de Docker, construir la imagen existente de Python 3.12 en entorno aislado y ejecutar allí el control mínimo; no instalar ni cambiar versiones en `.venv`. Un resultado fuera del sandbox permitirá distinguir bloqueo del entorno de incompatibilidad de dependencias. Las pruebas PostgreSQL usan `TEST_QUOTA_DATABASE_URL` y requieren una base dedicada; el socket del servidor fue inaccesible desde este sandbox.

Los tres DDL históricos se obtienen con:

```bash
.venv/bin/python scripts/revision_v2/extract_historical_ddl.py --output runs/revision-v2/ddl-qwen4b-v1-local
```

El script exige un destino nuevo y verifica el manifiesto V1. Para validar con datos, crear **solo si no existe** la base local `modelador_revision_v2_lab` con rol de usuario normal; después ejecutar cada fixture con `--dsn modelador_revision_v2_lab --ddl runs/revision-v2/ddl-qwen4b-v1-local/<caso>.sql --operations experiments/revision_v2/sql_fixtures/<caso>.json --output runs/revision-v2/sql-local/<caso>.json`. No usar `DATABASE_URL`, servicios remotos ni una base existente de la aplicación.

```bash
psql -h /run/postgresql -d postgres -Atqc "SELECT 1 FROM pg_database WHERE datname='modelador_revision_v2_lab'"
# Ejecutar la siguiente línea solo si la consulta anterior no devolvió 1:
createdb -h /run/postgresql modelador_revision_v2_lab
unset PGHOST PGHOSTADDR PGPORT PGDATABASE PGSERVICE PGSERVICEFILE PGOPTIONS
for caso in matricula_universitaria pedidos_tienda citas_clinica; do
  .venv/bin/python scripts/revision_v2/sql_data_checks.py \
    --dsn modelador_revision_v2_lab \
    --ddl "runs/revision-v2/ddl-qwen4b-v1-local/${caso}.sql" \
    --operations "experiments/revision_v2/sql_fixtures/${caso}.json" \
    --output "runs/revision-v2/sql-local/${caso}.json"
done
export TEST_QUOTA_DATABASE_URL='postgresql:///modelador_revision_v2_lab'
.venv/bin/python -m pytest -q tests/test_webapp_postgres.py
```

El ejecutor comprueba el nombre de base y el socket efectivo y revierte el esquema; revisar `schema_absent_after=true`, `passed=true` y cada SQLSTATE. Si el rol no puede crear esquemas, configurar permisos mínimos localmente antes de repetir; no usar un superusuario remoto.

RSchema: descargar los dos archivos del commit fijo a un directorio temporal, y comparar los hashes antes de seleccionar:

```bash
mkdir -p /tmp/rschema-v2-locked
curl -fL 'https://raw.githubusercontent.com/hnuGraph/LLM4DBdesign/5eda099db3d9b768e5b532b5abc9f8fe117be85f/datasets/RSchema/annotation.jsonl' -o /tmp/rschema-v2-locked/annotation.jsonl
curl -fL 'https://raw.githubusercontent.com/hnuGraph/LLM4DBdesign/5eda099db3d9b768e5b532b5abc9f8fe117be85f/datasets/RSchema/annotation_ddl.jsonl' -o /tmp/rschema-v2-locked/annotation_ddl.jsonl
sha256sum /tmp/rschema-v2-locked/*.jsonl
.venv/bin/python scripts/revision_v2/select_rschema.py --schemas /tmp/rschema-v2-locked/annotation.jsonl --ddl /tmp/rschema-v2-locked/annotation_ddl.jsonl --output runs/revision-v2/rschema-candidatos-local
```

Los hashes esperados están en [`VIABILIDAD_RSCHEMA.md`](VIABILIDAD_RSCHEMA.md), y el script rechaza cualquier diferencia. Mantener los JSONL y el catálogo local fuera del ZIP. Si el formato real no pasa el importador, detener la selección y registrar el caso; no adaptar datos a ciegas.
