# Guía de laboratorio y piloto V2

El piloto requiere decisión manual del investigador. No se lanzó ninguna inferencia en esta fase. Antes de iniciarlo, confirmar espacio, temperatura, modelo residente, digests, presupuesto y ausencia de otros procesos LLM. `num_ctx=16384`, `num_predict=8192` es solo candidato DeepSeek; puede exceder 6 GiB de VRAM. Calidad usa otro candidato: semillas 11/42/73, temperatura 0.2, `top_p=0.9`, contexto 8192, salida 4096 y timeout 600 s por consulta.

Verificación y plan sin inferencia:

```bash
cd /home/renzo/Documents/articulo
export PYTHONPATH="$PWD/src"
.venv/bin/python scripts/revision_v2/reanalyze.py --verify-only
.venv/bin/python scripts/revision_v2/orchestrate.py --plan experiments/revision_v2/plan_piloto_ejemplo.json --output runs/revision-v2/piloto-dry-run
.venv/bin/python scripts/revision_v2/aggregate_quality.py --output runs/revision-v2/agregados-v2-1
```

El plan de ejemplo usa digests e insumos de prueba, de modo que **no autoriza ejecución real**. Antes del piloto, generar un plan congelado con los digests reales de `ollama list`, hashes de casos, tokens medidos por agente y presupuestos agregados suficientes. El orquestador actual solo ejecuta proveedores inyectados en Python; su CLI es deliberadamente `--plan` y no conecta Ollama. Para un piloto manual autorizado, usar el diagnóstico existente de un solo caso siguiendo [`docs/experiments/ollama.md`](../experiments/ollama.md), guardando la salida en `runs/revision-v2/piloto-manual/` y el monitor V2 aparte. Etiquetar cada perfil, presupuesto, contexto y digest; no mezclar piloto con resultados puntuables. Si un par 8192/16384 no cabe, registrar OOM, recursos y `done_reason`, y acordar una enmienda antes de la campaña. Si cambia contexto además del presupuesto, etiquetar el contraste como conjunto.

Para medir un proceso no LLM y verificar el monitor:

```bash
sleep 4 & pid=$!
.venv/bin/python scripts/revision_v2/monitor_process.py --pid "$pid" --seconds 3 --interval 0.5 --output runs/revision-v2/monitor-prueba.csv
wait "$pid"
```

Base de laboratorio: inspeccionar primero `psql -lqt` y crear `modelador_revision_v2_lab` solo si no existe y el usuario local tiene permisos. La suite usa `TEST_QUOTA_DATABASE_URL`. No usar `DATABASE_URL` ni la base `modelador_app_dev` para estas pruebas.

```bash
psql -lqt
createdb modelador_revision_v2_lab
export TEST_QUOTA_DATABASE_URL='postgresql:///modelador_revision_v2_lab'
.venv/bin/python -m pytest -q tests/test_webapp_postgres.py
```

No ejecutar `createdb` si la base ya existe. El ejecutor de datos requiere un DDL aceptado por el validador y operaciones sintéticas de `experiments/revision_v2/sql_fixtures/`. Los fixtures están hechos para las tablas de Qwen 4B Single del corte histórico y se deben cotejar con el DDL elegido antes de usarlos. Los estados UNIQUE y CHECK se puntúan solo cuando la restricción está presente; los fixtures iniciales cubren inserción válida, PK duplicada, FK huérfana y NOT NULL.
