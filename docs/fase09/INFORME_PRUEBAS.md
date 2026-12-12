# Pruebas y conflictos de la fase 09

| Verificación | Resultado |
| --- | --- |
| `python -m pytest -q -rs tests paper/scripts/test_analisis.py` | **249 aprobadas, 148 subpruebas aprobadas, 0 omitidas**. |
| `ruff check .` | Aprobado. |
| `git diff --check main..integracion/articulo-final` | Aprobado. Las tablas verificadas conservan CRLF y los archivos de terceros IEEEtran conservan su formato original por atributo de ruta. |
| `git fsck --full --no-dangling` | Sin errores. |
| `PYTHONPATH=src python scripts/revision_v2/reanalyze.py --verify-only` | 68 estados, 408 hashes, 43 éxitos V1. |
| `PYTHONPATH=src python -m modelador --help` | Entrada CLI disponible. La suite cubre el diseño, el DDL, las exportaciones y las interfaces web con transportes simulados. |

Se usó un entorno virtual nuevo con Python 3.14, pytest 9.2.0 y Ruff 0.17.7. Se instalaron los extras `web,dev,analysis` y las dependencias de `scripts/revision/requirements.txt`. PostgreSQL 18.7 se inició con un socket Unix privado y con las dos bases de aplicación y validación aprovisionadas mediante `scripts/setup_validator_role.sql`. Las pruebas usaron una copia verificada del corpus privado y las trazas de recuperación bajo `runs/` en el árbol temporal. El entorno de ejecución carecía de credenciales de proveedores y bloqueó conexiones IP y consultas DNS desde Python. La verificación ejecutó cero inferencias.

Ambos merges se aplicaron sin conflictos de texto. El compañero no modificó `measure_ollama.py` y el respaldo de fase 08.1 tenía las mismas versiones base de `agents.py`, `pipeline.py` y `sql.py`. Los cambios de ambos quedaron activos en sus respectivos puntos de entrada. Dos pruebas de las fases 06 y 06.1 usaban un doble del ejecutor con la firma anterior y llegaban al preflight real de GPU al combinarse con el código 08.1. Se adaptaron los dobles para comprobar la política actual sin depender de hardware. Las pruebas específicas de fase 08.1 siguen ejerciendo todo el flujo de decisión del preflight.

Para reproducir el recuento completo, restaure primero `articulo/runs/` y el contenido de la copia `revision-v2/` bajo `runs/revision-v2/` en un clon de pruebas. El corpus con hash verificado se requiere en la ruta privada que declaran las pruebas V2. Configure `TEST_QUOTA_DATABASE_URL`, `TEST_ISOLATED_APP_URL` y `TEST_ISOLATED_VALIDATION_URL` con una instancia descartable y los roles separados, según [el procedimiento de estabilización](../estabilizacion.md). Ausentes los archivos de custodia o esas bases, la suite de un clon público por sí solo no representa la ejecución completa de este informe.
