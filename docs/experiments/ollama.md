# Protocolo de evaluación local con Ollama

## Diagnóstico de matrícula

Las seis corridas en `runs/fase1-diagnostico/` usaron 4096 tokens de
contexto, temperatura 0, semilla 42, `think=false` y 300 s por consulta.
Ambos Qwen terminaron en los dos modos y su DDL pasó PostgreSQL. La
primera etapa de `single` incluyó 29,52 s de carga en Qwen 3.5 4B y
30,43 s en Qwen 3.5 9B. En `multi` el analista empezó con el modelo
cargado. Los tiempos originales mezclan dos estados de carga.

En Ollama 0.40.17, el DeepSeek instalado corresponde al ID `6995872bfe4c`,
DeepSeek R1 8.2B GGUF Q4_K_M, arquitectura Qwen3. `/api/show` anuncia
`thinking` en `capabilities`, omite los controles `thinking.values` y
devuelve una plantilla Jinja que no consulta una opción de activación
del razonamiento. El log del runner confirma que se eligió
`gguf_chat_template`. La API recibió `think=false` y emitió razonamiento:
16 448 caracteres en `single` y 18 684 en el analista de `multi`. Ambos
canales de respuesta estaban vacíos al vencer el plazo.
[Controles de razonamiento de Ollama](https://docs.ollama.com/capabilities/thinking)

El runner tokenizó las entradas iniciales de DeepSeek en 254 tokens
para `single` y 212 para el analista. La traza parcial repite listas
de atributos y revisiones de dependencias funcionales. Durante la
generación, ambos intentos llenaron el contexto de 4096 y el runner
registró un desplazamiento que descartó 2045 tokens. Por tanto, 4096
alberga el prompt con margen, pero se agota con el razonamiento observado.
En las cuatro corridas de Qwen, la llamada que más tokens reportó sumó
1214 entre entrada y generación. Un contexto mayor para DeepSeek es una
prueba aparte. Puede retrasar el desplazamiento y aumentar la VRAM
necesaria.

### Alternativas observadas en DeepSeek

En sondas calientes con el analista del caso de referencia, contexto
4096, semilla 42, `think=false` y 768 tokens de generación:

| Variante | Resultado |
| --- | --- |
| `/api/chat`, temperatura 0,6 | 3201 caracteres de razonamiento y cero de respuesta. Terminó por `length`. |
| `/api/chat`, temperatura 0,6, con las instrucciones reunidas en el mensaje de usuario | Emitió 2049 caracteres de razonamiento y 1097 de respuesta. El límite dejó el JSON incompleto. |
| `/api/generate` en modo raw, temperatura 0, con el bloque de razonamiento cerrado en el prefijo | Produjo un JSON válido para el analista en 28,39 s. Se aceptaron sus dependencias funcionales y el núcleo generó un esquema en 3FN respecto de ellas. |

`num_predict` limita la generación total. Los dos primeros ensayos
muestran por qué un tope pequeño puede consumir el presupuesto antes del
JSON final. La variante de usuario único y temperatura 0,6 sigue la
configuración sugerida por el equipo de DeepSeek. El prefijo del tercer
ensayo depende del formato de este checkpoint y modifica la estrategia
de inferencia. Evalúa su calidad como perfil separado.
[Recomendaciones de DeepSeek](https://github.com/deepseek-ai/DeepSeek-R1#usage-recommendations) · [API de generación de Ollama](https://docs.ollama.com/api/generate)

El perfil `raw-prefill` también completó los dos modos del caso
`matricula_universitaria` de `experiments/cases/reference.json` con
4096 de contexto, 1536 tokens máximos y 300 s por consulta. `single`
tardó 45,707 s en frío y `multi` tardó 62,786 s en caliente. Ambos
obtuvieron `schema_success=true`, precisión y cobertura de 1,0 y
`postgres_status=passed`. En `multi` el codificador terminó con
`coder_status=ok`. Las dos corridas emitieron cero caracteres de
razonamiento. Los tiempos corresponden a estados de carga distintos.
Quedan por medir los otros casos y la repetibilidad de este resultado.

Conserva el DeepSeek estándar en la comparación, incluidos sus errores.
Para una demostración con la configuración común, Qwen 3.5 4B ya tiene
evidencia de los dos modos. Si hace falta otro control de tamaño similar
a DeepSeek, `qwen2.5:7b-instruct` es un candidato adicional orientado a
instrucciones y JSON. Su rendimiento con estos casos queda por medir.
[Ficha de Qwen 2.5 7B Instruct](https://ollama.com/library/qwen2.5:7b-instruct)

## Comparación reproducible

Usa el mismo servidor local y máquina, sin inferencias simultáneas. Anota
el equipo y evita actualizar Ollama o descargar versiones nuevas entre
corridas de la misma serie. El script guarda el digest, la versión del
servidor, el contexto, las opciones, el estado de residencia y el
calentamiento en `experiment.json`.

- **Frío** descarga de RAM y VRAM el modelo seleccionado si estaba
  residente y verifica que Ollama quede sin modelos. La primera etapa
  incluye la carga del modelo. La caché de archivos del sistema operativo
  puede seguir caliente.
- **Caliente** parte del mismo estado sin modelos, ejecuta un mensaje
  neutral de hasta ocho tokens y verifica residencia y contexto antes del
  benchmark. El calentamiento se registra fuera del tiempo del diseño.
- Mide cada combinación de modelo, caso y modo en un proceso separado.
  Mantén contexto, presupuesto, temperatura y plazo iguales durante una
  serie. Para resultados comparables, repite al menos tres veces y alterna
  el orden de los modelos. Resume la mediana por modo y estado de carga
  junto con el número de éxitos, timeouts y respuestas truncadas.
- El plazo es por consulta del modelo. `multi` puede hacer varias
  consultas incluso en un solo diseño. Conserva `schema_success`,
  precisión y cobertura de dependencias, estado del codificador y del DDL
  junto con las mediciones de tiempo.

```bash
source .venv/bin/activate
export PYTHONPATH="$PWD/src"
export OLLAMA_CONTEXT_LENGTH=4096 OLLAMA_TEMPERATURE=0 OLLAMA_SEED=42 OLLAMA_THINK=false
export OLLAMA_NUM_PREDICT=1536
unset OLLAMA_TOP_P OLLAMA_DEEPSEEK_PROFILE
ollama list
ollama ps

# Una repetición del caso de referencia en frío y en caliente.
for modelo in qwen3.5:4b qwen3.5:9b deepseek-r1:8b; do
  for estado in cold warm; do
    for modo in single multi; do
      python scripts/measure_ollama.py --thermal "$estado" "$modelo" \
        --case matricula_universitaria --mode "$modo" --timeout 300 \
        --postgres-dsn modelador_lab
    done
  done
  ollama stop "$modelo"
done
```

Para extender la comparación, repite ese bloque con el mismo perfil para
`pedidos_tienda` y `citas_clinica`. Para probar el prefijo en una serie
propia:

```bash
for modo in single multi; do
  OLLAMA_DEEPSEEK_PROFILE=raw-prefill \
    python scripts/measure_ollama.py --thermal warm deepseek-r1:8b \
      --case matricula_universitaria --mode "$modo" --timeout 300 \
      --postgres-dsn modelador_lab
done
ollama stop deepseek-r1:8b
```

Cada ejecución guarda `resources.csv` junto a la subcarpeta del benchmark
en `runs/fase1-mediciones/`. El primer muestreo sirve de referencia y los
siguientes incluyen uso global de CPU y RAM, memoria de cada GPU y
utilización de GPU NVIDIA. La CPU requiere dos lecturas para calcular un
porcentaje. Confronta los picos con esa referencia y verifica que las
columnas de GPU tengan datos si estás midiendo con NVIDIA. Los archivos
anteriores en `runs/` permanecen como evidencia de las configuraciones con
las que se obtuvieron.
