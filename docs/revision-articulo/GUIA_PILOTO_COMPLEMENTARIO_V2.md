# Piloto complementario V2: ejecución local de seis puestos

Esta guía corresponde al [plan ejecutable](../../runs/revision-v2/piloto-complementario-ejecutable-v3/plan.json). El plan conserva seis puestos de viabilidad sobre `matricula_universitaria`; **no forma parte de los 144 diseños de calidad**. Fue generado con hashes SHA-256 efectivos de código, prompts y caso, commit local y digests completos de los tres modelos. El ejecutor rechaza cualquier cambio del plan o de esos archivos. No modifica `campaign_v2.py` ni habilita la campaña o la ablación.

## Antes de cada puesto

```bash
cd /home/renzo/Documents/articulo
export PYTHONPATH="$PWD/src"
PLAN="$PWD/runs/revision-v2/piloto-complementario-ejecutable-v3/plan.json"
SALIDA="$PWD/runs/revision-v2/piloto-complementario-real-local-v1"
.venv/bin/python scripts/revision_v2/complementary_pilot_v2.py --plan "$PLAN"
.venv/bin/python scripts/revision_v2/complementary_pilot_v2.py \
  --plan "$PLAN" --check --slot viabilidad-qwen4b-single-42
```

El primer comando es un dry-run estático; el segundo solo consulta `GET /api/tags`, `/api/ps`, `/api/version` y `/proc`, además de `nvidia-smi`. **No precarga ni genera texto.** Debe confirmar digests, que no haya otro modelo residente, RAM disponible ≥1024 MiB y monitor GPU/VRAM disponible. Si el commit o código cambió desde la generación del plan, crear un plan nuevo en una carpeta nueva con `--make-plan`; nunca editar el existente.

## Orden recomendado y comandos exactos

Ejecuta **una línea a la vez**, revisa su JSON y el estado del equipo antes de pasar a la siguiente. El orden empieza por Qwen 4B Single y deja DeepSeek Multi al final.

```bash
.venv/bin/python scripts/revision_v2/complementary_pilot_v2.py --plan "$PLAN" --execute --slot viabilidad-qwen4b-single-42 --output "$SALIDA"
.venv/bin/python scripts/revision_v2/complementary_pilot_v2.py --plan "$PLAN" --execute --slot viabilidad-qwen4b-multi-42 --output "$SALIDA"
.venv/bin/python scripts/revision_v2/complementary_pilot_v2.py --plan "$PLAN" --execute --slot viabilidad-qwen9b-single-42 --output "$SALIDA"
.venv/bin/python scripts/revision_v2/complementary_pilot_v2.py --plan "$PLAN" --execute --slot viabilidad-qwen9b-multi-42 --output "$SALIDA"
.venv/bin/python scripts/revision_v2/complementary_pilot_v2.py --plan "$PLAN" --execute --slot viabilidad-deepseek-standard-multi-42 --output "$SALIDA"
.venv/bin/python scripts/revision_v2/complementary_pilot_v2.py --plan "$PLAN" --execute --slot viabilidad-deepseek-raw-multi-42 --output "$SALIDA"
```

Antes de cada línea puedes repetir `--check --slot ID` para verificar la residencia y memoria del puesto siguiente. El ejecutor vuelve a hacer esa comprobación al recibir `--execute`. Cada invocación acepta **exactamente un puesto** y un destino `piloto-complementario-real-*` bajo `runs/revision-v2/`; congela allí una copia del plan y usa bloqueo de archivo. Si el JSON del puesto ya existe, responde `existing` sin precarga ni inferencia. Si hay una incidencia sin resultado, exige otra carpeta: no sobrescribe la evidencia.

## Condición técnica y presupuesto

En los seis puestos se fijan `num_ctx=16384`, `num_predict=8192` por agente, `timeout_seconds=1800` por consulta, `temperature=0.2`, `top_p=0.9`, semilla 42, `think=false`, cero reintentos JSON y estado warm. El presupuesto de salida es 8192 tokens Single y 24576 Multi. El límite de llamadas del diseño es **una** Single y **tres** Multi; el límite global de tiempo es 3600/7200 s para dar margen entre agentes, sin aumentar el timeout de cada consulta. La comprobación del contexto efectivo ocurre tras la precarga mediante `/api/ps` y se repite al final. La traza registra los límites efectivos de cada agente.

`prepare_model` hace **una llamada de calentamiento** por puesto warm con `num_predict=8`; queda en `preparation.warmup`, fuera del tiempo y del presupuesto del diseño. Si había un modelo igual residente, la preparación puede incluir una llamada de descarga `/api/chat` con mensajes vacíos, contabilizada como `unload_api_calls`. Con seis puestos completados se esperan **14 llamadas nominales de diseño + seis de calentamiento**; los rechazos tempranos pueden reducir las primeras. No cuentes el calentamiento dentro de las 14 ni como diseño de calidad.

Cada puesto produce `ID-started.json` antes de precargar, seguido de `ID.json`, `ID-resources.csv` y `ID-monitor-health.json`. La marca inicial impide repetir el puesto en la misma carpeta si el proceso termina abruptamente antes de guardar el resultado. El JSON separa `preparation_seconds`, tiempos reportados de precarga, tiempo por agente, `design_seconds` y `total_seconds`; conserva uso de tokens, `done_reason`, respuesta parcial, propuesta recuperable rechazada y auditoría. El CSV contiene RAM/CPU/VRAM/GPU global y RSS/USS/VRAM por PID; sus filas PID no son instantes independientes. El archivo de salud contiene ciclos, RAM disponible, swap usado y errores del monitor. Si falla la precarga se conserva un registro de incidencia parcial; si falla otra etapa se conserva un archivo `ID-incidence-*.json`.

## Detener el piloto

El ejecutor impide iniciar con RAM disponible <1024 MiB o sin GPU/VRAM global medible. Durante el diseño cancela si la RAM disponible cae bajo 1024 MiB, si el swap crece más de 512 MiB durante tres ciclos, si falta la primera muestra del monitor o se pierde la cobertura durante tres ciclos, o si el hilo del monitor falla. Si Ollama comunica OOM, context limit u otro error, conserva su código y traza; **detén la serie y revisa ese puesto** antes de continuar. Evita ejecutar otros modelos o procesos intensivos durante la medición. No repitas en la misma carpeta un puesto con incidencia sin resultado; crea una carpeta nueva y conserva ambas.

## Estimación posterior, sin inferencias

Una vez registrados los seis puestos, genera una extrapolación descriptiva de los tiempos observados por modelo y arquitectura:

```bash
.venv/bin/python scripts/revision_v2/complementary_pilot_v2.py \
  --estimate "$SALIDA" \
  --estimate-output runs/revision-v2/piloto-complementario-estimacion-local-v1.json
```

El cálculo multiplica cada tiempo por 18 puestos de su configuración/arquitectura y añade los dos DeepSeek Single de 8192 tokens ya archivados. Marca por separado cold frente a warm y los fallos/rechazos como tiempos censurados. Si falta cualquiera de los seis puestos, el total queda `null`. La estimación no incluye calentamientos, PostgreSQL, pausas ni la variación de los casos externos; **no autoriza** los 144 diseños. La decisión final sobre configuración común y campaña corresponde al investigador tras revisar estos resultados.
