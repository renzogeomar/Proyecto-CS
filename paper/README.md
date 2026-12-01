# Artículo IEEE del Modelador autónomo 3FN

La entrega corresponde al corte experimental de 68 diseños de la revisión `f6bba9deae2b36911f796329687e200912bf3325`. Se construyó con IEEEtran de conferencia, reutilizando la clase del material previo. La carpeta del artículo es independiente del código experimental.

## Entregables

- [Artículo PDF](output/articulo_ieee.pdf).
- [Paquete de fuentes para Overleaf](output/articulo_ieee_fuentes.zip).
- [Fuente principal](main.tex) y [secciones](sections/).
- [Bibliografía](references.bib) y [verificación de fuentes](evidencias/verificacion_referencias.csv).
- [Doce figuras](figures/), en PDF, SVG y PNG a 300 DPI.
- [Tablas CSV y LaTeX](tables/).
- [Consolidado de diseños](data/resultados_consolidados.csv), [estadísticas](data/resumen_estadistico.json) y [diccionario](data/DICCIONARIO.md).
- [Inventario de evidencias](evidencias/inventario.md), [revisión del autor](REVISION_AUTOR.md) y [actualización futura](ACTUALIZAR_RESULTADOS.md).
- [Datos y artefactos complementarios](supplementary/), con copias cotejadas de las evidencias relevantes y un DDL real.

## Compilar sin regenerar datos

Desde la raíz del repositorio, con TeX Live y latexmk disponibles.

```bash
make -C paper pdf
```

En Overleaf, importar el ZIP, seleccionar `main.tex` y compilar con pdfLaTeX. El paquete incluye `IEEEtran.cls`, `IEEEtran.bst`, la bibliografía y las figuras PDF. El PDF se puede compilar sin Python, modelos ni bases de datos.

## Regenerar análisis, figuras y PDF

Se requieren Python, Matplotlib, NumPy, Graphviz y TeX Live con español, inglés, IEEEtran y BibTeX. El entorno de análisis usado se registra en [entorno_articulo.json](evidencias/entorno_articulo.json). Para instalar bibliotecas, usar un entorno propio del artículo.

```bash
python3 -m venv paper/.venv
paper/.venv/bin/python -m pip install -r paper/requirements-paper.txt
make -C paper PYTHON=.venv/bin/python all
```

También se puede usar una instalación ya disponible sin modificar el entorno experimental.

```bash
python3 paper/scripts/consolidar_resultados.py
python3 paper/scripts/analizar_resultados.py
python3 paper/scripts/generar_figuras.py
make -C paper pdf
python3 paper/scripts/verificar_articulo.py
python3 paper/scripts/empaquetar.py
```

Los scripts leen primero las evidencias del repositorio. Si el paquete está extraído fuera del repositorio, utilizan las copias de `supplementary/evidencias/`. La consolidación reconstruye solo los estados incluidos en `data/corte_68.json` y comprueba sus hashes. La revisión formal adicional usa `core.py` sin inferencias ni conexión SQL. Se conserva una copia exacta de ese módulo para reproducir el análisis desde el ZIP.

La verificación es deliberadamente específica de esta edición de 68 ejecuciones. Un corte nuevo necesita una copia editorial independiente y una revisión científica de sus controles y afirmaciones.

## Comprobaciones

```bash
python3 -m unittest discover -s paper/scripts -p 'test_*.py' -v
python3 paper/scripts/verificar_articulo.py
```

[verificacion.json](output/verificacion.json) informa el conteo, la compilación y los cruces automáticos. La revisión visual se registra en [revision_visual.md](evidencias/revision_visual.md). Las advertencias tipográficas `Underfull` corresponden a ajuste de espacios y se revisan visualmente. El control exige ausencia de desbordamientos, referencias indefinidas y caracteres ausentes.

La [prueba de reproducción del ZIP](evidencias/reproduccion_paquete.md) reconstruyó los datos, las figuras y el PDF desde las evidencias incluidas y cotejó los resultados con esta edición. La suite del análisis aprobó nueve pruebas.

## Interpretación

La primera repetición constituye la comparación balanceada. La segunda parcial sirve para repetibilidad y el consolidado para descripción. Las tablas de latencia separan éxito integral y fallo. Las medias de recursos corresponden al sistema completo. CPU incluye campos originales y campos que excluyen la lectura inicial de intervalo subsegundo. La semántica adicional queda identificada mediante el prefijo `posthoc_`.

El artículo utiliza a Renzo como autor provisional y su correo tomado del avance existente. La composición final de autores y el destino editorial requieren confirmación humana. El texto contiene una declaración de asistencia con IA. El paquete no constituye una certificación de originalidad por Turnitin.
