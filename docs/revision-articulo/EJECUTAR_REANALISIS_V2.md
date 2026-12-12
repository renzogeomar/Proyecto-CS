# Reproducción del reanálisis V2

Ejecutar desde la raíz del repositorio. Estos comandos leen el corte V1 y escriben únicamente en `runs/revision-v2/`. No contactan Ollama, OpenRouter, PostgreSQL ni Render.

```bash
cd /home/renzo/Documents/articulo
git branch --show-current
git status --short
export PYTHONPATH="$PWD/src"
python scripts/revision_v2/reanalyze.py --verify-only
python -m pytest -q tests/test_evaluation_v2.py tests/test_reanalysis_v2.py
python scripts/revision_v2/reanalyze.py --output runs/revision-v2/reanalisis-v1
python scripts/revision_v2/reanalyze.py --verify-only
python -m pytest -q
ruff check src scripts tests
git diff --check
```

En el entorno de esta fase, `python -m pytest -q` se bloqueó durante la entrada de `TestClient` en `tests/test_web_security.py`; no debe interpretarse como suite aprobada. Para comprobar el resto mientras se investiga ese bloqueo:

```bash
python -m pytest -q --ignore=tests/test_web_security.py
```

El verificador exige los 68 ID, el commit histórico, 408 archivos con SHA-256 correcto, 48+20 ejecuciones y 32+11 éxitos V1. Si falla, el reanálisis se detiene antes de escribir. La salida se puede inspeccionar con:

```bash
python - <<'PY'
import csv, json
from pathlib import Path
p = Path('runs/revision-v2/reanalisis-v1')
print(json.dumps(json.loads((p / 'resumen.json').read_text()), ensure_ascii=False, indent=2))
for name in ('resultados_por_ejecucion.csv', 'calidad_r1.csv', 'df_equivalencia.csv', 'fk_evaluacion.csv', 'ablacion_retrospectiva.csv'):
    with (p / name).open(newline='', encoding='utf-8') as f:
        print(name, len(list(csv.DictReader(f))))
manifest = json.loads((p / 'sha256_salida.json').read_text())['files']
import hashlib
for name, expected in manifest.items():
    assert hashlib.sha256((p / name).read_bytes()).hexdigest() == expected, name
print('SHA-256 V2: OK')
PY
```

La fecha UTC del informe cambia en cada ejecución; los resultados de conteo, estados y métricas deben reproducirse mientras el corte y el evaluador permanezcan idénticos. Los archivos de `runs/` se conservan localmente y están ignorados por Git; para compartirlos, empaquetarlos explícitamente después de revisar si contienen datos privados.
