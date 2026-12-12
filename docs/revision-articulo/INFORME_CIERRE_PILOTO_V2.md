# Cierre del piloto DeepSeek V2 (plan de 1800 s)

Fecha de análisis: 6 de diciembre de 2026. Fuentes inalteradas: `runs/revision-v2/piloto-real-1800/`. Derivados nuevos: `runs/revision-v2/piloto-analisis-1800-v1/`, `piloto-analisis-1800-v2/` `piloto-analisis-1800-v3/` y `piloto-analisis-1800-v4/`. Son cuatro puestos de **un caso histórico** (`matricula_universitaria`), no una muestra de calidad general ni parte puntuable de la campaña. `recorded` significa archivado, no éxito.

| Perfil / límite | Tiempo s | Tokens salida | Razonamiento / respuesta, caracteres | `done_reason` | Generación | Propuesta |
|---|---:|---:|---:|---|---|---|
| Estándar 1536 | 173.008 | 1536 | 6840 / 0 | `length` | `ollama_output_limit` | ausente |
| Estándar 8192 | 655.358 | 5218 | 20524 / 2506 | `stop` | `inconsistent_primary_key` | recuperable, rechazada |
| Raw-prefill 1536 | 86.818 | 598 | 0 / 2240 | `stop` | `ok` | aceptada |
| Raw-prefill 8192 | 81.100 | 598 | 0 / 2240 | `stop` | `ok` | aceptada |

El estándar de 1536 agotó `num_predict` antes de comenzar contenido final: es un **fallo de generación por límite de salida**. El estándar de 8192 terminó por `stop`, entregó JSON recuperable en `run.trace[0].output` y fue rechazado por la validación de claves: es un **rechazo formal**, no un timeout ni un diseño aceptado. El campo histórico `metrics_v2.fd.status=prediction_absent` reflejaba una ruta de evaluación incompleta; los JSON originales permanecen intactos. El evaluador nuevo recupera la propuesta y mantiene `accepted_design=false`.

La propuesta 8192 infirió cuatro DF: `student_id → student_name`, `course_id → course_name`, `professor_id → professor_name` y `{student_id, course_id} → grade`. Omitió `course_id → professor_id`. Por ello, `course_id⁺` bajo sus DF es `{course_id, course_name}`, mientras que bajo la referencia es `{course_id, course_name, professor_id, professor_name}`. La tabla `courses` contiene `professor_id` pero declara PK `course_id`; bajo las DF inferidas la clave candidata local sería `{course_id, professor_id}`. El validador emitió `inconsistent_primary_key`. La auditoría local de la propuesta rechazada obtuvo `valid_3nf=false`, `lossless_join=false` y `contains_candidate_key=false`; no faltaron atributos ni DF preservadas **respecto de sus propias DF**. La auditoría de esas mismas tablas frente a la referencia dio 3FN y unión sin pérdida verdaderas: esa diferencia muestra la dependencia del juicio respecto del conjunto de DF y no anula el rechazo formal producido con las DF inferidas.

En el reanálisis, precisión literal **1.0**, cobertura literal **0.8**, precisión por implicación **1.0**, cobertura por implicación **0.8**, equivalencia lógica **false**. La DF omitida explica el 0.8. En los dos raw-prefill las cuatro métricas de DF son 1.0, equivalencia verdadera y auditoría local aprobada. Sus artefactos son idénticos (`SHA-256 2326f8bd7a9fbb608580def34fa7a7be3e1a716814cb607dfbfc63a7840271e1`); el DDL compartido tiene SHA-256 `69b2d85ae929772b7ae49a5d825a63d727def18f4e752aa67c0075c9b793000f`. Esto solo prueba identidad en estos dos puestos.

## Recursos y cobertura del monitor

| Perfil / límite | Ciclos / filas PID | Mediana / hueco máximo s | Sobrecarga media ms/ciclo | RAM global pico MiB | VRAM global pico MiB | RSS pico de fila PID MiB | VRAM pico de fila PID MiB | GPU global pico % |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Estándar 1536 | 260 / 519 | 0.658 / 1.148 | 165.2 | 10098.246 | 4751 | 5364.742 | 4698 | 71 |
| Estándar 8192 | 1019 / 2036 | 0.642 / 0.761 | 143.5 | 10109.125 | 4751 | 5375.898 | 4698 | 68 |
| Raw 1536 | 137 / 272 | 0.636 / 0.842 | 136.2 | 10140.234 | 4751 | 5334.629 | 4698 | 76 |
| Raw 8192 | 120 / 238 | 0.653 / 1.419 | 177.8 | 9944.266 | 4751 | 5350.188 | 4698 | 77 |

CPU global pico: 78.399, 84.857, 71.025 y 83.375 % en el orden de la tabla. CPU de una fila PID pico: 900.137, 877.404, 871.216 y 877.729 % de **un núcleo**. RAM y VRAM globales son mediciones del sistema; los picos por PID corresponden a la fila más alta, no a la suma del árbol ni a memoria exclusiva. USS no estuvo disponible en ninguna fila. La memoria GPU por PID estuvo disponible en 258/519, 1016/2036, 134/272 y 116/238 filas respectivamente; no debe interpretarse la ausencia en otras filas como cero. Las series cubren el intervalo medido con cadencias subsegundo de mediana, pero no permiten atribuir consumo exclusivo a la inferencia ni separar ruido externo.

## PostgreSQL y límites de evidencia

Los fixtures históricos originales aprobaron **20/22** operaciones; dos operaciones mezclaban violaciones PK/FK y recibieron `23505`. Los fixtures corregidos de `runs/revision-v2/sql-local-v2/` aprobaron **22/22** en PostgreSQL 18.7 (7 matrícula, 7 pedidos, 8 citas). En los tres archivos `rolled_back=true` y `schema_absent_after=true`. Ambos resultados se conservan. **Esos DDL son históricos de Qwen, no el DDL raw del piloto.**

Los dos diseños raw tienen generación y validación formal aprobadas, y DDL compilado; todavía no consta ejecución de su DDL en PostgreSQL ni prueba con datos. Se extrajeron copias bajo `runs/revision-v2/raw-ddl-1800-v1/`; `experiments/revision_v2/sql_fixtures_raw_uuid.json` prueba sus identificadores y tipos UUID, PK, FK y NOT NULL sin reutilizar fixtures de Qwen. La ejecución local se explica en [la guía de campaña](GUIA_CAMPAÑA_DEFINITIVA_V2.md).

El reanálisis verifica antes los **68 ID y 408 hashes V1** y los ocho SHA-256 del reanálisis V2 anterior. Los resultados del piloto no justifican inferencias sobre RSchema ni sobre la campaña; quedan pendientes la viabilidad Multi, los Qwen bajo la configuración candidata, referencias adjudicadas y autorización humana.
