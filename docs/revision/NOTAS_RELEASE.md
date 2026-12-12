# Revisión 07: evidencia experimental y pruebas

Corte regenerado el 12 de diciembre de 2026 con **Ollama 0.40.22**, **PostgreSQL 18.7**
y **RSchema/SchemaAgent `5eda099`**. Sustituye la sección de evidencias del corte
anterior (commit `64592ef`, Ollama 0.40.17).

## Qué incluye

- **Pruebas completas.** `ruff check .` sin errores y `pytest -q` con PostgreSQL:
  **166 pruebas y 148 subpruebas**, sin fallos ni omisiones. Se añadieron pruebas
  para `corpus`, `external_sample`, la agenda de la campaña, `summarize`,
  `campaign_report`, `schemaagent_campaign`, `postgres_checks` y el empaquetado
  de evidencias. El CI ahora pasa la etapa de estilo y llega a ejecutar la suite.
- **Campaña de cinco modelos.** 220 ejecuciones programadas: piloto de 90,
  presupuestos de salida (4), semillas 11/23 (60), muestra externa de RSchema (60)
  y SchemaAgent (6). Cada ejecución conserva su JSON, su traza, las muestras de
  CPU/RAM/GPU/VRAM y el resultado de PostgreSQL.
- **Tablas finales.** Los comandos son

  ```bash
  .venv/bin/python scripts/revision/active_pilot.py paper-cinco-modelos/generated
  .venv/bin/python scripts/revision/campaign_report.py paper-cinco-modelos/generated \
      --report paper/RESPUESTA_REVISION_07.md \
      --schemaagent-baseline .revision/baseline-corte-20261210/campana.json
  ```

  Están en `comandos/generar_tablas.sh` dentro del ZIP.
- **Evidencia versionada.** Las ejecuciones crudas se guardan en `.revision/`
  dentro del repositorio, no como asset externo. El paquete consolidado está en
  `docs/revision/resultados-revision-07-20261212.zip`; contiene `MANIFEST.json`
  con el SHA-256 de cada archivo y se verifica con
  `python scripts/revision/package_evidence.py --verify <zip>`. No contiene modelos,
  entornos virtuales, credenciales ni datos internos de PostgreSQL.
- **Auditoría de ramas.** `docs/revision/REVISION_RAMAS.md` documenta el estado de
  las cuatro ramas y la comparación entre cortes está en
  `docs/revision/COMPARACION_CORTES.md`.

## Resultados principales del corte

- Qwen 3.5 4B: 18/18 ejecuciones con criterio integral en el piloto.
- Qwen 3.5 9B: 29 ejecuciones aceptadas de 36; tres rechazos por PK inconsistente y
  cuatro cortes por el límite de 300 s. El modelo solo mantiene 5 de 33 capas en
  la GPU de 4 GiB, lo que explica sus tiempos.
- Gemma 3 4B: Multi produce DDL ejecutable; Single falla por PK inconsistente y por
  dependencias no preservadas.
- El resto de bloques (Llama, Ministral, semillas, RSchema y SchemaAgent) se
  completan en esta misma campaña; las cifras finales están en
  `paper-cinco-modelos/generated/campana.json`.

## Cambios que afectan al artículo

- La versión de Ollama del diseño experimental pasa de 0.40.17 a **0.40.22**.
- El texto de diseño experimental declara la GPU de 4 GiB, el reparto parcial de
  capas y el límite de 300 s por consulta.
- Las cifras escritas a mano en `results.tex` y `abstract.tex` deben contrastarse
  con `docs/revision/COMPARACION_CORTES.md` antes de publicar.

## Reproducción

`docs/revision/COMO_CONTINUAR.md` describe cómo clonar, restaurar el entorno,
reanudar la campaña, regenerar las tablas y verificar el ZIP.