# Actualizar el artículo al completar la matriz

## Conservar esta edición

El corte actual está fijado en [corte_68.json](data/corte_68.json). Sus 68 estados están vinculados mediante SHA-256. Las copias seleccionadas permiten recompilar esta versión aunque el repositorio acumule resultados posteriores. Antes de editar la discusión, conservar el ZIP entregado y su hash.

[combinaciones_pendientes.csv](tables/combinaciones_pendientes.csv) enumera las 76 combinaciones restantes. Incluye 28 de la repetición 2, una de ellas interrumpida, y 48 de la repetición 3.

## Reanudar la campaña en una sesión futura

Los siguientes comandos ejecutan inferencias reales cuando el investigador los lance. La construcción del artículo no los ejecutó. Usar el equipo libre de otras inferencias, la revisión original y los modelos instalados con sus digests originales.

El orquestador rechaza cualquier puesto incompleto. Para reanudar conservando el intento 21, trasladar su carpeta a incidencias con un nombre nuevo. Esta operación no altera las 68 ejecuciones incluidas.

```bash
cd /home/renzo/Documents/articulo
python3 - <<'PY'
import json
from pathlib import Path
import shutil
source = Path('runs/benchmark-definitivo/repeticion-2/21-deepseek-raw-citas_clinica-multi-warm')
target = Path('runs/benchmark-incidencias/repeticion-2-21-interrupcion-original')
assert source.is_dir(), 'Revisar la ubicación del intento interrumpido'
assert not target.exists(), 'La evidencia ya está archivada; revisar antes de continuar'
state = json.loads((source / 'estado.json').read_text())
assert state['state'] == 'incomplete' and state['issue'] == 'KeyboardInterrupt'
target.parent.mkdir(parents=True, exist_ok=True)
shutil.move(str(source), str(target))
print('Intento conservado en', target)
PY
.venv/bin/python runs/configuracion-experimental/ejecutar_matriz_3fn.py --rep 2 --plan
.venv/bin/python runs/configuracion-experimental/ejecutar_matriz_3fn.py --rep 3 --plan
```

Verificar el plan y la revisión. El script incluye comprobaciones de hash y entorno que deben conservarse. Si la rama avanza, preparar un checkout independiente del commit experimental y sus evidencias antes de ejecutar. Una modificación de código o prompts constituye una campaña distinta.

```bash
.venv/bin/python runs/configuracion-experimental/ejecutar_matriz_3fn.py --rep 2
.venv/bin/python runs/configuracion-experimental/ejecutar_matriz_3fn.py --rep 3
```

La primera orden retoma los 28 puestos faltantes. Los 20 ya registrados se omiten. La interrupción archivada queda fuera del denominador. La segunda orden ejecuta los 48 puestos de la repetición 3. Si ocurre otra interrupción, inspeccionar y preservar su evidencia con el mismo procedimiento antes de reanudar.

## Construir una nueva edición

Crear una carpeta editorial independiente bajo `paper/ediciones/`, con el mismo árbol de fuentes, scripts y datos. Para evitar recursión al copiar, la copia se realiza mediante el ZIP conservado.

```bash
mkdir -p paper/ediciones/corte_144
unzip paper/output/articulo_ieee_fuentes.zip -d paper/ediciones/corte_144
```

Los scripts buscan las evidencias del repositorio o las copias del suplemento. Para usar las nuevas evidencias en esa ubicación, definir explícitamente el repositorio mediante `PAPER_REPO_ROOT`.

```bash
export PAPER_REPO_ROOT=/home/renzo/Documents/articulo
python3 paper/ediciones/corte_144/scripts/consolidar_resultados.py \
  --manifest paper/ediciones/corte_144/data/corte_144.json --new-cut
python3 paper/ediciones/corte_144/scripts/analizar_resultados.py
python3 paper/ediciones/corte_144/scripts/generar_figuras.py
```

`--new-cut` crea un manifiesto nuevo y exige que no exista. Revisar que contenga 144 estados registrados, 48 por repetición, con idénticos hashes experimentales, perfiles, opciones y digests. Conservar el manifiesto de 68 como antecedente y seleccionar explícitamente `corte_144.json` en las futuras consolidaciones de esa edición.

Para actualizar las copias del suplemento con las nuevas evidencias.

```bash
python3 paper/ediciones/corte_144/scripts/preparar_suplemento.py
```

## Revisión científica necesaria

- Actualizar el agrupamiento de resultados por repetición. El script genera el bloque principal R1, el complementario R2 y el consolidado completo. Al completar R3, añadir una salida por repetición y definir si la comparación principal será la matriz completa emparejada.
- Revisar la distribución de casos y el número de pares. La igualdad de las primeras 20 parejas no predice las restantes.
- Revisar medianas, medias, desviación, IQR y diferencias, con latencias separadas por resultado.
- Actualizar la redacción de resumen, abstract, diseño experimental, resultados, discusión y conclusiones. Las macros recalculan cifras principales, pero las explicaciones y denominadores en prosa requieren revisión.
- Revisar los controles de `verificar_articulo.py`, específicos del corte de 68. Cambiar las expectativas a partir del nuevo manifiesto, preservando el verificador original en esta edición.
- Confirmar autores y referencias. Revisar si el nuevo alcance requiere otras fuentes.
- Volver a inspeccionar cada página y verificar los límites de extensión del destino editorial.

```bash
make -C paper/ediciones/corte_144 pdf
python3 paper/ediciones/corte_144/scripts/verificar_articulo.py
python3 paper/ediciones/corte_144/scripts/empaquetar.py
unset PAPER_REPO_ROOT
```

Las comparaciones con otros modelos, contextos, prompts o código requieren grupos separados y una explicación explícita de la nueva configuración.
