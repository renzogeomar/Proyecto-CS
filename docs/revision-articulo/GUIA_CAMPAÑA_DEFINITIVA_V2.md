# Guía de campaña V2: plan candidato y puertas de ejecución

**Actualización 05.1:** el [piloto complementario](GUIA_PILOTO_COMPLEMENTARIO_V2.md) ya tiene ejecutor independiente, pero aún no se ha corrido. El manifiesto candidato de 144 puestos citado abajo es una instantánea previa a los cambios 05.1 y sus hashes de código dejarán bloqueada cualquier ejecución; se regenerará solamente después de las adjudicaciones y de cerrar el protocolo. No utilizarlo para el piloto de seis puestos.

La matriz candidata está en `runs/revision-v2/campania-calidad-candidata-v4/plan.json`. Contiene **144 puestos únicos**: seis casos RSchema seleccionados antes de inferir × cuatro configuraciones (Qwen 3.5 4B, Qwen 3.5 9B, DeepSeek R1 8B estándar y raw-prefill) × Single/Multi × semillas 11, 42 y 73. Cada puesto es una unidad de calidad. `cold/warm` corresponde al bloque de rendimiento separado y **no multiplica ni sustituye casos de calidad**. Las referencias externas no aparecen en los prompts ni en el plan candidato público, solo sus hashes tras adjudicación.

Parámetros **candidatos**: `num_ctx=16384`, `num_predict=8192` por consulta, `timeout_seconds=1800` por consulta, temperatura `0.2`, `top_p=0.9`, `think=false`, cero reintentos JSON. El límite agregado previsto es 8192 tokens Single y 24576 Multi; el timeout global usa 3600/7200 s, respectivamente, para no cortar un agente por el límite global antes del individual. El estimador del plan exige margen de contexto 512 tokens y una aproximación conservadora del prompt; el cómputo efectivo se revisará en el piloto. Digests completos, SHA-256 de requisitos, código, prompts y selector quedan en el manifiesto. Toda modificación posterior obliga a plan y salida nuevos.

**No se puede iniciar la campaña todavía.** Faltan dos revisiones independientes y adjudicación de seis referencias, viabilidad de ambos Qwen con el presupuesto común y del flujo Multi, configuración definitiva aprobada y autorización explícita para inferencias. El ejecutor rechaza el plan candidato; una eventual versión final debe tener `status=ready_after_human_approval`, hashes de las seis referencias, `reference_status=adjudicated`, `options_status=pilot_verified` y archivo de autorización con SHA-256 del plan. Revalida los digests efectivos de Ollama antes de ejecutar. Ninguno de estos campos se ha afirmado hoy.

## Piloto complementario y cómputo

`runs/revision-v2/piloto-complementario-candidato-v3/plan.json` contiene **seis puestos no puntuables** sobre matrícula histórica: Qwen 4B y 9B en Single/Multi, DeepSeek estándar y raw-prefill en Multi. Son dos Single + cuatro Multi, **14 llamadas LLM nominales** si Multi usa tres agentes y no hay reintentos. El piloto de 1800 s ya cubrió DeepSeek Single en 1536/8192; no se repite. Hay que confirmar memoria, longitud del prompt por agente, latencia y `done_reason` con el mismo contexto y límite, y decidir si las seis condiciones sostienen un protocolo común. El plan complementario también está bloqueado hasta autorización expresa; el archivo es una lista de puestos, no un botón de ejecución.

La campaña principal implica **72 diseños Single + 72 Multi = 144 diseños**; bajo tres agentes Multi y una llamada Single, **288 llamadas nominales**. La ablación prospectiva de tablas consume una llamada adicional por propuesta con DF y atributos recuperables, hasta **144 llamadas adicionales**; la rama de síntesis determinista y el baseline oráculo no llaman al LLM. Si alguna propuesta no contiene DF recuperables, su pareja queda no evaluable y el número real será menor; registrar el denominador. Los seis puestos piloto añaden 14 llamadas si se autorizan. Bloques de rendimiento cold/warm, repetición de sensibilidad y cualquier reintento requieren plan y contabilización separados; no forman parte de 144 ni de 288. El contrato de ablación en `scripts/revision_v2/table_ablation_v2.py` envía **solo los atributos y DF inferidos congelados** a la rama de tablas; valida JSON estrictamente y audita esa salida y la síntesis con el mismo SHA de entrada. La ejecución instrumentada de la ablación se programa después de cerrar la campaña principal; no está autorizada por el plan candidato.

Los cuatro puestos DeepSeek Single observados tardaron 81.100–655.358 s; esa banda no estima la dificultad de seis casos externos ni de Multi. Como **cota de presupuesto**, 288 llamadas × 1800 s = 144 h de consulta, sin cargas, SQL ni pausas. Una extrapolación ingenua de 81–655 s por diseño daría 3.2–26.2 h para 144 diseños de una llamada, pero subestima Multi y no se usará como promesa de duración. El piloto complementario debe alimentar una estimación por configuración y agente, con intervalos de incertidumbre y coste de carga de modelos. No se ejecutarán procesos competidores durante las medidas de rendimiento.

## Qué registra el ejecutor y qué permanece pendiente

`campaign_v2.py` admite un puesto o todos los puestos de un caso secuencialmente, bloqueo de archivo, reanudación por ID sin sobrescribir, traza de errores/interrupciones, monitor por PID y sistema, digests efectivos y SHA-256 de todo el código/prompts/requisitos y referencias aprobadas. Puntúa DF literal y por implicación, FK con extremos explícitos, precisión y cobertura de PK y atributos, número de tablas, 3FN, preservación y unión sin pérdida; guarda un baseline determinista desde DF expertas por caso. El `run` conserva estados de generación, validación formal y DDL. Ejecuta el DDL en la base local dedicada `modelador_revision_v2_lab` dentro de un esquema y transacción revertidos, en un archivo SQL separado. La prueba de DDL **sin operaciones** no cuenta como prueba de restricciones con datos: `data_status=not_run_requires_design_specific_fixture`. Los fixtures de datos para cada DDL de la campaña requieren mapeo experto de sus nombres/tipos reales; no se trasladan automáticamente fixtures Qwen ni los UUID raw. Cada referencia adjudicada debe aportar `attributes`, `functional_dependencies`, `expected_primary_keys`, `expected_table_count` y `expected_foreign_keys`. Estas FK deben usar `source_key`, `target_key`, `source_columns`, `target_columns` y `role`; una alineación imposible se registra como `adjudication_required`, no como error del modelo ni como cero automático.

El conteo de tablas del baseline es oracular, pues recibe DF expertas. El contrato de ablación no debe usar DF expertas en la rama LLM; ambas ramas reciben las mismas DF inferidas. Separar denominadores: propuesta ausente, propuesta recuperable rechazada, diseño aceptado, DDL PostgreSQL probado, y restricción SQL con datos probada. Ninguna observación del revisor queda completamente levantada hasta tener resultados externos adjudicados y campaña ejecutada.

## Comandos permitidos ahora, sin inferencias

```bash
cd /home/renzo/Documents/articulo
export PYTHONPATH="$PWD/src"
.venv/bin/python scripts/revision_v2/reanalyze.py --verify-only
.venv/bin/python scripts/revision_v2/reanalyze_pilot_1800.py \
  --input runs/revision-v2/piloto-real-1800 \
  --output runs/revision-v2/piloto-analisis-1800-nueva
.venv/bin/python scripts/revision_v2/campaign_v2.py \
  --schemas /tmp/rschema-v2-locked/annotation.jsonl \
  --plan runs/revision-v2/campania-calidad-candidata-v4/plan.json
.venv/bin/python -m pytest -q tests/test_pilot_closure_v2.py
.venv/bin/ruff check src scripts tests
git diff --check
```

El reanálisis exige **destino nuevo** y verifica V1 y el reanálisis V2 anterior. Si falta el JSONL privado de RSchema, el plan candidato existente puede leerse como archivo, pero no regenerarse ni ejecutarse.

## Comprobación manual del DDL raw con PostgreSQL local

Primero confirmar que la base dedicada existe y que no hay variables `PG*` que redirijan la conexión. `sql_data_checks.py` solo acepta el socket local y revierte el esquema. El DDL se compiló; **la ejecución siguiente sigue pendiente** y escribirá archivos nuevos.

```bash
cd /home/renzo/Documents/articulo
export PYTHONPATH="$PWD/src"
psql -h /run/postgresql -d postgres -Atqc "SELECT 1 FROM pg_database WHERE datname='modelador_revision_v2_lab'"
# Si la línea anterior no devolvió 1, crearla una sola vez:
# createdb -h /run/postgresql modelador_revision_v2_lab
unset PGHOST PGHOSTADDR PGPORT PGDATABASE PGSERVICE PGSERVICEFILE PGOPTIONS
mkdir -p runs/revision-v2/sql-raw-1800-local-v1
for limite in 1536 8192; do
  .venv/bin/python scripts/revision_v2/sql_data_checks.py \
    --dsn modelador_revision_v2_lab \
    --ddl "runs/revision-v2/raw-ddl-1800-v1/deepseek-raw-prefill-${limite}-single.sql" \
    --operations experiments/revision_v2/sql_fixtures_raw_uuid.json \
    --output "runs/revision-v2/sql-raw-1800-local-v1/deepseek-raw-prefill-${limite}-single.json"
done
```

Revisar `passed=true`, ocho operaciones por DDL, SQLSTATE esperados, `rolled_back=true` y `schema_absent_after=true`. Si la carpeta de salida ya tiene resultados, elegir sufijo nuevo para conservarlos. Esto añade evidencia PostgreSQL del piloto, sin inferir ni puntuarlo como campaña.

## Decisiones humanas antes de descongelar

1. Dos especialistas revisan los seis paquetes privados por separado; un adjudicador firma DF, claves, FK por rol, restricciones y pruebas con datos. El investigador custodia la licencia y los originales de RSchema.
2. El investigador autoriza o descarta el piloto complementario y verifica físicamente memoria, temperatura, carga y viabilidad Multi/Qwen. Si cambia cualquier parámetro común, se crea plan nuevo.
3. El investigador aprueba por escrito configuración final, matriz, baseline/ablación y tiempo de máquina, y solo entonces autoriza ejecutar un puesto de prueba y después bloques. El artículo permanece sin cambios hasta disponer de resultados defendibles.
