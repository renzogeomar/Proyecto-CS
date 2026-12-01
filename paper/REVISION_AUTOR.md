# Revisión científica y responsabilidad de autoría

## Resultado de la revisión

El artículo presenta un estudio implementado y un corte experimental incompleto. Las cifras esperadas se confirmaron contra los estados y diseños originales. Se identifican 48 ejecuciones principales y 20 complementarias, 43 éxitos integrales y 25 rechazos. La interrupción manual y la incidencia de preparación están excluidas.

La comparación de arquitecturas estudia flujos completos. El perfil raw-prefill cambia endpoint, plantilla y prefijo. Las métricas semánticas de referencia se distinguen de la corrección formal. Se conserva la definición histórica de éxito integral y se verifica adicionalmente el chase. Los datos de recursos son globales.

## Confirmaciones de autoría y destino

- [ ] Confirmar la lista y el orden de autores. La entrega utiliza provisionalmente a Renzo Geomar Mamani Quispe, identificado en la solicitud. El avance anterior incluye también a Alberth Edwar Riveros Vilca y Antonio Arroyo Paz. La guía docente identifica a Antonio Arroyo Paz como docente. Estas evidencias requieren una decisión humana sobre las contribuciones de la versión final.
- [ ] Confirmar `remamaniq@unsa.edu.pe`, tomado del avance existente, y la afiliación mostrada. No se añadió ORCID.
- [ ] Confirmar el congreso, asignatura o publicación de destino y si permite resumen y abstract bilingües y ocho páginas.
- [ ] Revisar que el título, objetivos y alcance coincidan con el trabajo que defenderá la autoría.

## Comprobación de afirmaciones

- [ ] Revisar personalmente los tres enunciados y sus DF de referencia.
- [ ] Examinar los cuatro rechazos de Qwen 9B y los cuatro de raw-prefill en pedidos Single.
- [ ] Confirmar la distinción entre `success`, éxito integral y cumplimiento de todos los requisitos de negocio.
- [ ] Revisar las advertencias sobre FK derivadas por nombres y claves y sobre ausencia de puntuación experimental de `expected_foreign_keys`.
- [ ] Reconocer que `valid_3nf` combina 3FN y consistencia de la PK en esta implementación.
- [ ] Verificar la tabla de lecturas iniciales de CPU. El 100 % original procede de intervalos iniciales de 1 ms. Se presentan también las estadísticas posteriores a la primera muestra.
- [ ] Confirmar el hardware nominal. El log y los recursos verifican CPU, memoria visible y GPU, con la denominación completa de Laptop GPU proporcionada por el investigador.
- [ ] Registrar para futuras pruebas la versión real del servidor PostgreSQL. La evidencia actual solo identifica el cliente 18.6.
- [ ] Completar la campaña y revisar las conclusiones cuando exista un nuevo corte, preservando esta edición.

## Fuentes y originalidad

Se verificaron 20 referencias con fuentes primarias o documentos originales. La tabla bibliográfica registra el alcance de consulta. Algunas fuentes se consultaron mediante resumen y metadatos, y sus afirmaciones se limitaron a ese contenido. Text2Schema, AutoGen y MetaGPT se citan por las versiones arXiv consultadas. El capítulo de Guimarães tiene publicación en línea de 2025 y año del volumen 2026. El orden de autores de XGrammar se tomó del PDF publicado, que difiere del orden de su página de metadatos.

- [ ] Leer las fuentes más cercanas al trabajo y comprobar las atribuciones.
- [ ] Revisar la redacción y asumir responsabilidad sobre cada afirmación.
- [ ] Ejecutar la revisión de similitud que exija la institución. No se realizó una evaluación de Turnitin ni se afirma una tasa de similitud.

## Transparencia en el uso de IA

El manuscrito incorpora una declaración que identifica OpenAI Codex y las tareas asistidas, incluidas redacción, análisis y figuras. La política de IEEE exige declarar contenido generado por IA e identificar las secciones y el alcance de su uso. [Política de IEEE](https://journals.ieeeauthorcenter.ieee.org/become-an-ieee-journal-author/publishing-ethics/guidelines-and-policies/submission-and-peer-review-policies/).

La revista Disciplinares de la UNSA exige transparencia sobre IA generativa. Esa política pertenece a la revista. No se ha confirmado un reglamento institucional único aplicable a esta asignatura o al destino final. La guía local de revisión del artículo identifica el contexto académico, pero no una regla específica sobre IA. [Política de Disciplinares](https://revistas.unsa.edu.pe/index.php/disciplinares/politica-IA).

- [ ] Confirmar con el docente o editor la política aplicable y ajustar la declaración con precisión.
- [ ] Asegurar que todos los autores revisen y aprueben la entrega.

## Capturas

Las figuras científicas y el ER exportado respaldan la implementación y el análisis. No se requiere una captura manual indispensable para esta versión. Se dispone de doce figuras originales regenerables, con tres seleccionadas para el cuerpo principal.
