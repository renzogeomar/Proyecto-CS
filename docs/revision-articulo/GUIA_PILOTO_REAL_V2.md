# Piloto real V2: ejecución manual futura

**Estado:** preparado, no ejecutado. Solo matrículas, modo Single, DeepSeek estándar/raw-prefill, `num_ctx=16384` constante, presupuestos 1536/8192, T=0.2, `top_p=0.9`, semilla 42 y timeout 600 s. Es un piloto de factibilidad, excluido de los denominadores de calidad. La longitud de prompt se **estima** como bytes UTF-8/3 + 1024; los contadores reales de Ollama deberán revisarse después. No se garantiza que 16k quepa en 6 GiB de VRAM.

```bash
cd /home/renzo/Documents/articulo
export PYTHONPATH="$PWD/src"
ollama list
ollama ps
.venv/bin/python scripts/revision_v2/pilot_ollama.py --make-plan runs/revision-v2/piloto-plan-local.json
.venv/bin/python scripts/revision_v2/pilot_ollama.py --plan runs/revision-v2/piloto-plan-local.json
```

Revisar el plan, el digest, el estado de residencia y la memoria. Solo entonces, con el equipo libre de otras inferencias, ejecutar **un** puesto:

```bash
.venv/bin/python scripts/revision_v2/pilot_ollama.py --plan runs/revision-v2/piloto-plan-local.json --execute --slot deepseek-standard-1536-single --output runs/revision-v2/piloto-real-v2
```

Para continuar, sustituir `--slot` por `deepseek-standard-8192-single`, `deepseek-raw-prefill-1536-single` o `deepseek-raw-prefill-8192-single`; ejecutar uno cada vez. Repetir el mismo comando para reanudar: un resultado existente compatible se conserva. Si hay OOM, swap excesivo, contexto insuficiente, fallo de preparación o monitor sin muestras, detenerse y registrar la incidencia. Una enmienda previa a la campaña debe fijar cualquier contexto alternativo; cambiar contexto y presupuesto a la vez no permite atribuir el efecto solo al presupuesto.

Verificar cada JSON, CSV de recursos, `done_reason`, tokens, razonamiento, auditoría y DDL antes del siguiente puesto. El plan queda invalidado si cambian scripts, evaluador, pipeline, agente, caso o estado dirty de Git; generar uno nuevo en otra ruta y documentar la enmienda. El piloto no activa la matriz de 504 ni rellena las 76 ejecuciones V1 pendientes.
