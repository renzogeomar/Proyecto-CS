# Selección y anotación de RSchema

El importador [`select_rschema.py`](../../scripts/revision_v2/select_rschema.py) trabaja con los dos JSONL del commit `5eda099db3d9b768e5b532b5abc9f8fe117be85f` y comprueba sus SHA-256 publicados en [viabilidad](VIABILIDAD_RSCHEMA.md). Escribe solo ID, dominios, tamaños y exclusiones. Las copias JSONL deben permanecer fuera de Git. La selección técnica de seis queda anidada en la de doce; ningún puesto es una anotación experta ni una autorización de redistribución.

```bash
cd /home/renzo/Documents/articulo
.venv/bin/python scripts/revision_v2/select_rschema.py \
  --schemas /tmp/rschema/annotation.jsonl \
  --ddl /tmp/rschema/annotation_ddl.jsonl \
  --output runs/revision-v2/rschema-candidates
```

El investigador debe revisar cada exclusión, la estructura real de tablas y el catálogo reversible de nombres antes de congelar casos. Dos especialistas trabajan independientemente con la [ficha en blanco](FICHA_ANOTACION_RSCHEMA.md). La [ficha de ejemplo](FICHA_EJEMPLO_V1.md) usa un caso sintético V1 y no cuenta como anotación RSchema. Si las DF no están sustentadas en el texto y adjudicadas, las métricas de equivalencia y 3FN frente a referencia quedan no evaluables. La [ficha de diseño experto](FICHA_DISENO_EXPERTO.md) se completa sin mostrar salidas de modelos. La licencia de los JSONL sigue sin confirmarse.
