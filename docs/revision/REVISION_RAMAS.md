# Estado de las ramas del repositorio

Auditoría de `renzogeomar/Proyecto-CS` con `git` y `gh` sobre los cuatro ramas
publicadas. Fecha del corte: 2026-12-11.

| Rama | Puntero | Ancestro de `main` | Adelante / atrás | CI | Estado |
| --- | --- | --- | --- | --- | --- |
| `main` | `d91dd55` | — | — | fallo (ruff) | Publicada |
| `fase-0-base` | `36c8e7b` | sí | 42 / 0 | sin ejecución propia | Integrada en `main` |
| `fase-1-modelos` | `036035c` | sí | 4 / 0 | correcto en el PR #2 | Integrada en `main` |
| `revision/pares-07` | `64592ef` | no | 0 / 2 | fallo (ruff) | Pendiente de fusión |

## Lectura

- `fase-0-base` y `fase-1-modelos` ya están contenidas en `main`: no hay trabajo
  sin fusionar en ellas. Se conservan como historia.
- `revision/pares-07` está dos commits por delante de `main` (`667736d` y
  `64592ef`). Aporta los scripts de la revisión, la métrica experimental
  `revision_metrics.py`, las pruebas del chase y de FK, el artículo de cinco
  modelos y la respuesta a la revisión 07. Es la única rama con trabajo pendiente.
- El CI falla en las tres ramas que lo ejecutaron por el mismo motivo: `ruff
  check .` sobre `paper/scripts/*.py`, que acumula errores de estilo (`E701`,
  `E702`, `E731`, `F401`, `I001`). El job nunca llega a `pytest`.

## Corrección aplicada en esta entrega

- `paper/scripts/*.py` se formateó con `ruff format` y se corrigieron los
  imports sin uso y las asignaciones `lambda`.
- `ruff check .` pasa en la rama.
- La suite completa (`pytest -q`) pasa con PostgreSQL 16, con las bases
  aisladas del CI: 149 pruebas y 148 subpruebas, sin omisiones.
- Se añadieron pruebas para los módulos de la revisión que no tenían cobertura:
  corpus y muestra externa, agenda de ejecuciones, resumen de campaña, puntuación
  de SchemaAgent y empaquetado de evidencias.

## Recomendación

1. Fusionar `revision/pares-07` en `main` mediante el PR abierto, una vez el CI
   esté en verde.
2. Conservar `fase-0-base` y `fase-1-modelos` como referencia histórica; no
   requieren más cambios.
3. Etiquetar el corte experimental en el release y no versionar `.revision/`.