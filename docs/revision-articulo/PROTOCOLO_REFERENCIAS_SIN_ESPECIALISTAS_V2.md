# Referencias externas sin especialistas disponibles

## Alcance y niveles de evidencia

Los seis ID de RSchema/Text2Schema siguen congelados según `runs/revision-v2/rschema-candidatos-v2/manifest.json`: seis sectores y tamaños 2/2/2. No se reemplazó ningún caso por el desempeño esperado de un modelo. La muestra y el JSONL original tienen hashes fijados en ese manifiesto; el JSONL original **no está presente actualmente en este entorno**. Los requisitos y esquemas de los seis casos permanecen en las fichas locales privadas, en `runs/`, fuera del repositorio público. La licencia y cualquier redistribución siguen sujetas a revisión del investigador.

Se emplean tres niveles que deben figurar separados en cada análisis:

1. **Referencia publicada:** tablas, columnas, PK y FK del esquema fuente de RSchema. Es evidencia de lo publicado, no prueba de que cada restricción sea una verdad del dominio.
2. **Anotación propia asistida por IA:** identificación conservadora de DF explícitas en el texto, roles, ambigüedades, restricciones y posibles alternativas. Las seis fichas generadas son borradores; no hay revisión independiente ni acuerdo entre especialistas.
3. **Derivación matemática:** clausuras, cobertura canónica, síntesis 3FN, preservación y unión sin pérdida calculadas para las DF candidatas. Estas propiedades no certifican la corrección semántica de las DF elegidas.

`scripts/revision_v2/draft_references_v2.py` produce seis JSON y seis fichas Markdown **privados** en `runs/revision-v2/referencias-candidatas-privadas-v1/`. El universo usa identificadores reversibles `tabla__columna`. Cada alias FK conserva identidad de columna y rol; cinco referencias tienen nombres distintos entre origen y destino. Las DF estructurales `PK → cada atributo no clave de la tabla` se etiquetan `published_primary_key`. Solo las claves respaldadas por frases textuales aparecen como `requirement_explicit`; el resto exige decisión del investigador. Se registran por separado diferencias requisito–esquema y alternativas ambiguas.

## Comparación posterior

La salida de `compare_external` distingue coincidencia literal de equivalencia por implicación **después** de una alineación atributo a atributo revisada. Una alineación ausente o incompleta queda `pending_researcher_alignment`; no se penaliza automáticamente un nombre diferente. Se informan PK/FK por extremos, precisión/cobertura, auditoría formal, PostgreSQL y restricciones con datos en campos distintos. Una alternativa de tablas puede ser matemáticamente válida aunque no tenga el mismo número de tablas publicadas. Las FK con dos roles hacia la misma tabla se mantienen separadas. Las columnas de origen y destino de nombre distinto se comparan con sus correspondencias explícitas; el compilador actual no convierte automáticamente un alias de rol en la misma identidad global. La equivalencia de DF estructurales no demuestra equivalencia de políticas de negocio.

La comparación con RSchema no constituye evaluación con especialistas independientes ni una ejecución emparejada de SchemaAgent. B-M6 queda **parcialmente atendida**. Las DF ambiguas deben analizarse en variantes de sensibilidad, no resolverse según el éxito de nuestros modelos. No se incorpora ninguna referencia a los prompts de generación; en el ejecutor, el proveedor recibe el requisito original y la referencia solo llega al evaluador tras la generación.

## Congelación y autorización

1. Revisar personalmente las seis fichas y editar **copias** de los JSON privados; completar `researcher_decisions` con decisiones específicas, alternativas y `approval=true` solo cuando corresponda. Conservar los borradores originales.
2. Crear un archivo privado de decisiones con nombre del investigador, `protocol_approved=true`, motivo del protocolo y, para cada ID, `approved=true`, `candidate_sha256` vigente y una justificación. No escribir firmas ni dictámenes de especialistas inexistentes.
3. Recuperar localmente el `annotation.jsonl` original de RSchema y verificar su SHA-256 mediante `select_rschema.load`; el script de congelación compara también requisito y esquema fuente por caso.
4. Ejecutar `freeze_references_v2.py --approve` hacia carpeta **nueva**. El resultado fija hashes de las seis referencias y produce un plan con estado `ready_after_human_approval`, sin ejecutar diseños. El plan candidato de esta fase permanece bloqueado y no se modifica.
5. La campaña exige además un archivo de **autorización de ejecución** separado, con `authorized=true` y `plan_sha256` del plan congelado. Requiere `--execute` y un `--slot` o `--block`. No generar ese archivo hasta decidir iniciar la campaña.

La aprobación propia no se denominará adjudicación doble. El presupuesto candidato es `num_ctx=16384`, `num_predict=8192` por llamada, `temperature=0.2`, `top_p=0.9`, semillas 11/42/73, `think=false`, cero reintentos JSON, warm, 1800 s por llamada y **1800 s globales por diseño**. Single dispone de 8192 tokens agregados y una llamada; Multi, 24576 y tres llamadas nominales. El presupuesto global empieza al comenzar el diseño y no se reinicia para cada agente. El piloto usó 7200 s globales para Multi; el nuevo límite es prospectivo y uniforme. El plan de 144 puestos se conserva en `runs/revision-v2/campana-calidad-candidata-fase06-v5.json` con estado bloqueado. Solo una ejecución simultánea; cambio de modelo residente, precarga, errores e interrupciones se registran sin borrar evidencia ni repetir un puesto sin revisar su carpeta.

El protocolo sigue pendiente de aprobación personal, de referencias revisadas y de autorización expresa de ejecución. Tampoco sustituye la campaña histórica incompleta; su cambio de unidad de análisis y muestra deberá explicarse al revisor.
