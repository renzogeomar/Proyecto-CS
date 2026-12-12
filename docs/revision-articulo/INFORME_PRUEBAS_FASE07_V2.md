# Verificación de fase 07

**Fecha:** 9 de diciembre de 2026. Ninguna comprobación de esta fase llamó a Ollama, realizó precargas o ejecutó la campaña.

## Pruebas ejecutadas en Codex

| Comprobación | Resultado |
|---|---|
| `PYTHONPATH="$PWD:$PWD/src" .venv/bin/pytest -q --ignore=tests/test_web_security.py` | 179 aprobadas, 25 omitidas, 135 subpruebas aprobadas; 8,02 s. |
| `.venv/bin/ruff check src/modelador/evaluation_v2.py scripts/revision_v2 tests/test_phase061_v2.py tests/test_phase07_v2.py` | Aprobado. |
| `git diff --check` | Aprobado. |
| `PYTHONPATH=src .venv/bin/python scripts/revision_v2/reanalyze.py --verify-only` | 68 ejecuciones y 408 archivos/hashes del corte V1 comprobados; commit histórico `f6bba9deae2b36911f796329687e200912bf3325`. |
| `timeout 20s ... pytest -q tests/test_web_security.py` | Terminó por tiempo (código 124), sin salida. No se interpreta como prueba aprobada ni como fallo funcional demostrado. |

Las pruebas nuevas cubren procedencia de requisitos y selección, cambio de fichas, matemáticas obsoletas, aprobación parcial, congelación simulada sin autorización de inferencia, alteraciones de código, protocolo, selección, parámetros y referencias, alineación ciega, hashes y exportación sin escoger el mejor intento. Las pruebas previas cubren reanudación sin duplicados, incidencias, interrupciones, presupuesto temporal global, transiciones de modelo y separación de referencias del prompt. Los dobles de prueba de aprobación viven únicamente en directorios temporales de la prueba; no constituyen una decisión real.

El investigador informó para la **fase 06.1 en su equipo** 177 pruebas aprobadas, 25 omitidas y 144 subpruebas aprobadas, con una advertencia deprecatoria Starlette/TestClient; Ruff y `git diff --check` aprobaron. Ese recuento pertenece a otro corte de la suite. No se modificaron dependencias para ocultar la advertencia. TestClient funciona en su entorno, de acuerdo con la comprobación previa del investigador. Para repetir hoy la suite completa allí:

```bash
cd /home/renzo/Documents/articulo
export PYTHONPATH="$PWD:$PWD/src"
.venv/bin/pytest -q
.venv/bin/ruff check src/modelador/evaluation_v2.py scripts/revision_v2 tests/test_phase061_v2.py tests/test_phase07_v2.py
git diff --check
```

## SQL e integridad de datos

La lectura de los JSON locales generados anteriormente por el investigador confirma PostgreSQL 18.7 y **22/22** operaciones de fixtures corregidos, **16/16** de DeepSeek raw Single, y **75/75** del piloto complementario: **113/113 operaciones**, no 113 diseños. Cada resultado indica reversión de transacción y ausencia posterior del esquema temporal. La serie anterior de fixtures con **20/22** permanece como evidencia. Los dos raw Single comparten DDL SHA-256 `69b2d85ae929772b7ae49a5d825a63d727def18f4e752aa67c0075c9b793000f`; en los seis diseños complementarios hay cinco DDL distintos porque Qwen 9B Multi y DeepSeek raw Multi comparten SHA-256 `1a0d2b9b71c6cde44998b5eb35a64ddecbd3c6154b7b01f0bbfcc294b592268f`. Esta fase no volvió a ejecutar SQL ni modelos.

El JSONL original `annotation.jsonl` coincide con SHA-256 `3ab18c248076f2df7ed4f82b3f8e4dc670b6973a1ce5d65caf3930aed9b7c4e4`. `annotation_ddl.jsonl` no estaba disponible; su restauración y verificación se documentan en `GUIA_CONGELACION_REFERENCIAS_V2.md`. El protocolo y la ejecución siguen sin autorización.

Tras reforzar la validación de contenidos y del manifiesto se generó `campana-calidad-candidata-fase07-v2.json` con hashes del código final. La versión `v1` permanece como evidencia de preparación previa y no debe emplearse para congelar.
