# Interfaz FastAPI del Modelador 3FN

## Perfiles y cuotas

La aplicación incluye el perfil de arranque. `WEB_OLLAMA_MODELS` y
`WEB_OPENROUTER_MODELS` autorizan perfiles adicionales como listas
separadas por comas. El servidor valida cada par proveedor-modelo al
recibir el diseño. `GET /api/generation-options` publica identificadores y
límites efectivos de la aplicación. La disponibilidad de un perfil se
comprueba al generar. Un contexto o presupuesto administrado por el
proveedor se muestra como dato no informado. La clave API, el DSN y la
URL privada de Ollama permanecen en la configuración del servidor.

`GET /admin/usage` lee `quota` y `usage_ledger` en PostgreSQL. Durante el
sondeo de un diseño y al terminar, la página actualiza el proveedor y
modelo del trabajo, el saldo diario interno y los tokens acumulados.
Los diseños y llamadas agotados conservan el código `quota_exhausted`.
Las solicitudes realmente enviadas pasan por las reservas existentes.
Los perfiles Ollama carecen de reservas en ese libro. El panel indica la
próxima medianoche UTC. El proveedor externo puede imponer límites
independientes y devolver HTTP 429 aun cuando quede saldo interno.
El panel muestra el origen de cada límite y mantiene el saldo externo
sin consultar. [Límites de OpenRouter](https://openrouter.ai/docs/api/reference/limits).

## Resultados y versiones

La generación, JSON, consistencia estructural de las claves, 3FN por
tabla, cobertura de atributos, preservación de DF, unión sin pérdida y
DDL en PostgreSQL tienen estados independientes. La edición manual
regenera sin inferencia y el estado JSON dice **No aplica**. Cualquier
dato matemático ausente en una versión histórica se muestra como
**Sin verificar**. El DDL aprobado comprueba ejecución en una transacción
de validación. La auditoría se refiere a las dependencias declaradas.

La síntesis clásica añade una relación con una clave candidata cuando
ninguna relación contiene una. Se comprueba la descomposición resultante
con un chase de DF. Cada fila del tableau representa una relación. Las
reglas unifican símbolos y la unión es sin pérdida cuando una fila queda
completamente distinguida. Si el tableau satura sin esa fila, la
descomposición tiene pérdida. Con cobertura incompleta o al alcanzar
el presupuesto de trabajo, el resultado queda sin verificar. La
presencia de una clave candidata en una relación se registra como una
observación adicional. En una descomposición arbitraria puede haber
pérdida aun con esa observación positiva. [Chase de dependencias](https://cris.huji.ac.il/en/publications/testing-implications-of-data-dependencies/).

El restaurante acotado preserva las DF declaradas y cumple 3FN por tabla.
El chase detecta pérdida al tratar las tablas de detalles y pagos como
proyecciones de una relación universal. Añadir una relación clave en la
síntesis clásica verifica esta propiedad formal bajo las DF dadas.
En requisitos reales, una asociación entre detalles y pagos requiere
una justificación de negocio. La integración modular automática sigue
pendiente de esa validación y de la reconciliación global.

El diagrama nativo muestra tablas, PK y FK. El detalle textual identifica
cada relación y sus columnas. Si la versión histórica carece de FK
guardadas, las referencias inferidas se etiquetan como tales. Las páginas
de versiones conservan el diccionario, DF, claves candidatas, auditoría,
DDL y las descargas SQL, CSV, Markdown, JSON y Mermaid. Las nuevas
versiones se guardan por separado y el servidor rechaza una base obsoleta.

## Validación manual del prompt 4

Ejecuta desde la raíz, con Ollama iniciado y las bases locales
`modelador_app_dev` y `modelador_lab` disponibles.

```bash
source .venv/bin/activate
python -m pip install -e '.[web,dev]'
export DATABASE_URL=postgresql:///modelador_app_dev
export VALIDATION_DATABASE_URL=postgresql:///modelador_lab
export WEB_OLLAMA_MODELS='qwen3.5:4b,qwen3.5:9b'
export OLLAMA_CONTEXT_LENGTH=8192 OLLAMA_NUM_PREDICT=4096
export OLLAMA_THINK=false
unset OLLAMA_DEEPSEEK_PROFILE WEB_OPENROUTER_MODELS
modelador --provider ollama --model qwen3.5:4b serve --host 127.0.0.1 --port 8765 --timeout 240
```

En una segunda terminal, consulta el catálogo y el panel mediante HTTP.
Estas comprobaciones solo leen configuración pública y PostgreSQL.

```bash
curl -fsS http://127.0.0.1:8765/api/generation-options | python -m json.tool
curl -fsS http://127.0.0.1:8765/admin/usage | python -m json.tool
```

1. Abre `http://127.0.0.1:8765/` y selecciona Ollama, un modelo autorizado
   y modo single. Comprueba los límites al cambiar el perfil. Usa este
   requisito para un caso pequeño. «Registra estudiantes con identificador
   y nombre. Cada estudiante pertenece a un curso identificado por
   curso_id. Cada curso tiene un nombre. estudiante_id determina el
   nombre y el curso del estudiante. curso_id determina el nombre del curso».
2. Durante la generación observa el progreso. Al finalizar revisa los ocho
   estados por separado. Si se genera un artefacto, abre el ER y contrasta
   sus PK y FK con el diccionario y el DDL.
3. Copia el DDL y descarga los cinco formatos. En **Editar dependencias
   funcionales**, guarda una modificación válida y vuelve a la versión
   anterior. Comprueba que el DDL y la auditoría corresponden a la versión
   elegida. Reinicia FastAPI y abre el diseño desde el historial.
4. Repite con las [condiciones documentadas del restaurante](limites-y-modulos.md#validación-manual)
   para observar el truncamiento o el límite estructural. El botón **Acotar
   requisitos** devuelve el foco al formulario para revisar el alcance.
5. Comprueba que el servidor rechaza un perfil que no figura en el catálogo.

```bash
curl -sS -o /dev/null -w '%{http_code}\n' -H 'Content-Type: application/json' \
  -d '{"requirements":"Caso de prueba","mode":"single","provider":"ollama","model":"modelo-no-autorizado"}' \
  http://127.0.0.1:8765/designs
```

Para consultar el consumo real registrado por OpenRouter sin iniciar
una generación remota, reinicia el mismo comando de FastAPI con un perfil
gratuito autorizado. Lee la clave sin mostrarla en la terminal.

```bash
read -rsp 'Clave OpenRouter: ' OPENROUTER_API_KEY
printf '\n'
export OPENROUTER_API_KEY
export WEB_OPENROUTER_MODELS='baidu/ernie-5.5-flash-preview:free'
export MAX_OUTPUT_TOKENS=4096
modelador --provider ollama --model qwen3.5:4b serve --host 127.0.0.1 --port 8765 --timeout 240
```

En otra terminal, compara el panel con las tablas.

```bash
curl -fsS http://127.0.0.1:8765/admin/usage | python -m json.tool
psql -X -d modelador_app_dev -c "SELECT kind, count FROM quota WHERE day = (now() AT TIME ZONE 'UTC')::date ORDER BY kind;"
psql -X -d modelador_app_dev -c 'SELECT sum(input_tokens), sum(output_tokens), sum(reasoning_tokens) FROM usage_ledger;'
```

Selecciona Ollama y comprueba que una generación local conserva esos
contadores. Las pruebas automatizadas ejercitan el agotamiento y el
consumo durante la generación con un transporte remoto simulado.

```bash
export TEST_QUOTA_DATABASE_URL=postgresql:///modelador_quota_test
python -m pytest -q tests/test_lossless_join.py tests/test_presentation.py tests/test_webapp_postgres.py tests/test_openrouter.py
ruff check .
```

## Checklist del prompt 4

- [x] Chase con regresiones de unión con y sin pérdida.
- [x] Cuotas PostgreSQL con saldo, tokens, renovación UTC y límites externos diferenciados.
- [x] Selector autorizado y límites públicos por perfil.
- [x] Ocho estados, advertencias y códigos con acciones de acotación.
- [x] ER, PK, FK, claves candidatas, diccionario, DF, DDL y cinco descargas.
- [x] Historial y edición con auditoría por versión.
- [x] Pruebas de persistencia, cuotas, disponibilidad y solicitudes inválidas.
- [x] Interfaz comprobada en Chromium a 1366 y 390 píxeles.
- [ ] Disponibilidad del modelo remoto en la sesión de demostración, si se decide usarlo.
- [ ] Autenticación y validación de despliegue en Render.
