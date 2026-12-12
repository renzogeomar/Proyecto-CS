# Inventario de evidencias privadas

El depósito persistente son los ZIP originales en `Documents/recuperacion-articulo`. Las extracciones de revisión se hicieron en directorios temporales con acceso restringido. [SHA256_CUSTODIA.txt](docs/fase09/SHA256_CUSTODIA.txt) registra hashes y rutas internas sin copiar registros, datos o trazas al árbol de publicación.

| Origen | Material en custodia | Motivo |
| --- | --- | --- |
| `articulo_283_29.zip` | Originales de `articulo/runs/`, bases locales, logs, bundles, dump PostgreSQL, patch de cuotas, DOCX de revisión y referencias auxiliares Git. | Contenido local, trazas completas, material editorial y respaldo histórico. El patch queda pendiente de revisión de contenido. |
| `revision-v2_287_29.zip` | Referencias y adjudicaciones, anotaciones y planes congelados, pilotos y muestras de recursos, registros SQL, entregas completas y diagnóstico del primer puesto externo. | Trazabilidad de los estudios y restricción de redistribución de datos externos y derivados. Las copias reducidas se verificaron antes de seleccionar documentos y código. |
| `Proyecto-CS-revision-pares-07.zip` | `.revision/` completa, corpus, manifiestos, ejecuciones, trazas de SchemaAgent, logs y paquetes publicados por pares. Los PDF revisados y los ZIP compilados exactos están en su ruta original. | Los paquetes pueden contener requisitos, anotaciones, trazas y datos de entorno. Las fuentes de los manuscritos están incorporadas. |
| Repositorio upstream fijado en `5eda099` | `datasets/RSchema/annotation.jsonl`, SHA-256 `3ab18c248076f2df7ed4f82b3f8e4dc670b6973a1ce5d65caf3930aed9b7c4e4`. Copia temporal para pruebas. | Fuente original para cotejar referencias en pruebas offline. Permiso para redistribuir pendiente de acreditación. |
| Referencia local `origin/revision/pares-07` | Cinco commits originales del compañero, con autoría, fechas y objetos intactos. | Sus árboles históricos ya alcanzan corpus y trazas. Su inclusión como ancestro trasladaría esos objetos a la rama de integración. |

Conservar el ZIP del compañero como original. Los registros finales de RSchema contienen datos de entrada en `run.requirements` y trazas. Sus versiones completas y las del corpus, los logs y la adaptación con respuestas se mantienen en custodia. El nombre de cada ejecución publicable en la matriz remite al puesto y a su SHA-256.
