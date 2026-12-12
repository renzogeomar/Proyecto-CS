# Cómo continuar la revisión 07

Este documento describe cómo retomar el trabajo experimental y editorial a partir
de lo publicado en la rama `revision/pares-07` y del ZIP de evidencias del release.

## 1. Obtener el código

```bash
git clone https://github.com/renzogeomar/Proyecto-CS.git
cd Proyecto-CS
git checkout revision/pares-07
```

Crear el entorno con Python 3.12 e instalar dependencias:

```bash
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -e '.[dev,web,analysis]' \
    -r scripts/revision/requirements.txt
```

## 2. Obtener la evidencia

La evidencia cruda se versiona en el propio repositorio, bajo `.revision/`:
manifiestos, `runs/*.json`, trazas, muestras de recursos, resultados de
PostgreSQL, bitácora de la campaña y el corte congelado del manuscrito. El
`.gitignore` solo excluye los modelos, el clon de LLM4DBdesign y los scripts
locales que contienen credenciales.

```bash
git checkout revision/pares-07
ls .revision/campana-rschema-muestra/runs | head
```

El paquete consolidado también está versionado en
`docs/revision/resultados-revision-07-20261212.zip`, con su suma en
`SHA256SUMS-resultados-revision-07-20261212.txt`. Se verifica sin confiar en el
nombre:

```bash
.venv/bin/python scripts/revision/package_evidence.py \
    --verify docs/revision/resultados-revision-07-20261212.zip
```

El ZIP incluye `MANIFEST.json` con el SHA-256 de cada archivo y no contiene
modelos, entornos virtuales, credenciales ni datos internos de PostgreSQL.

## 3. Restaurar el entorno experimental

Para volver a ejecutar la campaña hace falta:

- Ollama 0.40.22 con los cinco modelos del protocolo. Los digests esperados
  están en `entorno/entorno.json` y en `paper/evidencias/entorno_revision_07.json`.
- PostgreSQL 18.7 en un contenedor desechable (credenciales fuera del ZIP):

```bash
docker run -d --name revision-pg18 \
    -e POSTGRES_PASSWORD=... -e POSTGRES_DB=eval3fn -p 127.0.0.1:55432:5432 postgres:18.7
```

- RSchema/SchemaAgent en la revisión fijada:

```bash
git clone https://github.com/hnuGraph/LLM4DBdesign.git .revision/upstream/LLM4DBdesign
git -C .revision/upstream/LLM4DBdesign checkout 5eda099db3d9b768e5b532b5abc9f8fe117be85f
```

El corpus se reconstruye con:

```bash
.venv/bin/python scripts/revision/corpus.py .revision/upstream/LLM4DBdesign > .revision/corpus.json
.venv/bin/python scripts/revision/external_sample.py .revision/corpus.json > .revision/corpus-rschema-muestra.json
```

Debe dar 518 anotaciones, 381 DDL publicados y seis casos externos (tres con
DF proyectadas y tres sin referencia inequívoca).

## 4. Reanudar la campaña

```bash
REVISION_PG_DSN='host=127.0.0.1 port=55432 dbname=eval3fn user=postgres password=...' \
    bash scripts/revision/run_revision_07.sh full
```

El orquestador arranca un Ollama dedicado en `127.0.0.1:11435`, descarga los
modelos y ejecuta los bloques en orden. Cada bloque es reanudable: si existe
`manifest.json`, se compara con la programación y se omiten las ejecuciones ya
registradas. Si un manifiesto no coincide, el script se detiene en lugar de
mezclar protocolos.

Bloques y tamaños: piloto Qwen 4B/9B (36), piloto de tres modelos (54),
presupuesto 1536 (2), presupuesto 3072 (2), semillas 11/23 (60), muestra de
RSchema (60) y SchemaAgent (6). En total, 220 ejecuciones.

## 5. Regenerar las tablas finales

```bash
.venv/bin/python scripts/revision/active_pilot.py paper-cinco-modelos/generated
.venv/bin/python scripts/revision/campaign_report.py paper-cinco-modelos/generated \
    --report paper/RESPUESTA_REVISION_07.md
```

Estos dos comandos producen `resumen.json`, `sintesis-df-fijas.json`,
`resultados.tex`, `latencias.tex`, `conteo.tex`, `campana.json`, `extraccion.tex`,
`comparacion-rschema.tex` y `estado-campana.tex`. Son los mismos comandos que
generaron las tablas incluidas en el ZIP; el archivo `comandos/generar_tablas.sh`
los reproduce.

## 6. Verificar y publicar una nueva edición

```bash
.venv/bin/python -m pytest -q
.venv/bin/ruff check .
.venv/bin/python scripts/revision/package_evidence.py \
    --output dist/resultados-revision-07-<fecha>.zip
.venv/bin/python scripts/revision/package_evidence.py --verify dist/resultados-revision-07-<fecha>.zip
```

El paquete se publica como asset de un release nuevo. No se versionan en git ni
el ZIP ni `.revision/`.

## 7. Límites conocidos

- El corte se regeneró con Ollama 0.40.22; el corte revisado usaba 0.40.17. Las
  latencias y algunos resultados a temperatura 0,3 pueden diferir.
- Las latencias medidas aquí incluyen una GPU de 4 GiB compartida con el
  escritorio; el texto del artículo debe declarar el hardware real.
- Los 54 runs deepseek del piloto anterior y las traducciones al español no
  forman parte del protocolo de cinco modelos y no se incluyen.
- La compilación del PDF requiere TeX Live, que no está disponible en el
  entorno de generación. Las tablas `.tex` sí se entregan.