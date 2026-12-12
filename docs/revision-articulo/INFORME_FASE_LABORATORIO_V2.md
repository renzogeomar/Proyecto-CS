# Informe de fase de laboratorio V2

Se implementaron instrumentos aislados de selección RSchema, monitor de procesos, pruebas SQL con datos y orquestación con proveedor simulado. No se ejecutaron inferencias ni pruebas contra PostgreSQL real. El corte V1 y las salidas del evaluador 2.0.0 permanecen intactos.

## Evidencia y límites

- [`select_rschema.py`](../../scripts/revision_v2/select_rschema.py) verifica hashes de las dos fuentes RSchema, une por ID y requisito, registra exclusiones y propone seis ID anidados en doce con suplentes. Los JSONL no están disponibles localmente: **la selección real no se ejecutó**. Las fichas están en [guía de anotación](GUIA_ANOTACION_RSCHEMA.md). Falta comprobar la forma exacta de `answer` contra esos archivos y adjudicar correspondencias de nombres y FK.
- [`monitor_process.py`](../../scripts/revision_v2/monitor_process.py) lee `/proc`, mide CPU por intervalo como porcentaje de un núcleo, RSS, USS disponible y memoria GPU por PID vía `nvidia-smi` cuando exista. La utilización GPU por PID queda ausente; RSS agregado puede duplicar páginas compartidas. Registra PID y tiempo de creación para evitar continuidad falsa ante reciclado.
- [`sql_data_checks.py`](../../scripts/revision_v2/sql_data_checks.py) restringe base y host, valida gramática DDL, usa SQL parametrizado, SAVEPOINT y reversión final. Los [fixtures](../../experiments/revision_v2/sql_fixtures/) contienen datos ficticios. Sin base dedicada disponible y autorizada no se ejecutaron inserciones reales.
- [`orchestrate.py`](../../scripts/revision_v2/orchestrate.py) valida IDs, contexto, presupuesto y digest, admite dry-run y reanudación con un proveedor inyectado; su CLI no realiza inferencias. Falta integrar el proveedor real y congelar los planes antes del piloto.

La fase anterior permanece en 24 celdas R1, 16 éxitos, 51 DF recuperables, 47 equivalentes, 43 FK evaluables y 24 parejas Single recuperables, de las cuales 20 tablas originales y 24 síntesis cumplen 3FN local. Son recuentos de ejecuciones o parejas, con tres dominios históricos. [`aggregate_quality.py`](../../scripts/revision_v2/aggregate_quality.py) produjo una salida separada en `runs/revision-v2/agregados-v2-1/`: 36 celdas únicas entre R1 y R2, ninguna discordancia observada, equivalencia DF 47/51 entre evaluables y 47/68 entre intentos. No modifica el evaluador 2.0.0.

El bloqueo de `TestClient` se reprodujo con FastAPI mínima, según [diagnóstico](DIAGNOSTICO_TESTCLIENT.md). El motivo exacto sigue abierto. La licencia de RSchema, las anotaciones y el presupuesto experimental requieren decisiones humanas. El paquete ZIP excluye fuentes RSchema y evidencias privadas.

Verificación: 15 pruebas específicas aprobadas; suite sin `test_web_security.py`: **127 aprobadas, 25 omitidas, 135 subpruebas aprobadas**. La suite completa volvió a agotarse tras 25 segundos en el bloqueo conocido. `ruff check src scripts tests` y `git diff --check` pasaron. El monitor produjo cuatro muestras de un proceso `sleep` real, con cero muestras sin PID raíz y sobrecarga media 34,36 ms en esta ejecución. El corte V1 volvió a verificar 68 ID y 408 hashes; los ocho hashes del reanálisis 2.0.0 siguieron intactos. No se ejecutaron pruebas PostgreSQL reales por falta de base dedicada, ni se usaron JSONL RSchema locales.

La [guía de piloto](GUIA_PILOTO_V2.md) contiene preparación manual y criterios de detención. El artículo V1 y los resultados del evaluador 2.0.0 no se reescribieron.
