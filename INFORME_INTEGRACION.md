# Informe de integración de la fase 09

La rama local `integracion/articulo-final` se creó desde el `main` verificado en `d91dd55` e incorpora mediante dos merges la recuperación de fase 08.1 y la serie seleccionada de revisión 07. El ZIP del compañero y el árbol de `revision/pares-07` en `dff89ff90f7df3d1b804c61ebfa9bafd8d63522f` coinciden por ruta y bytes. Los 970 archivos coinciden. Hay cero archivos presentes solo en el ZIP, cero solo en el remoto y cero con contenido distinto.

Los cinco commits originales del compañero se conservan en la referencia local `origin/revision/pares-07`. La rama de integración usa cinco commits nuevos con los cambios seleccionados, los autores y las fechas originales, y una referencia explícita al commit de origen. El [mapa de commits](docs/fase09/MAPA_COMMITS_PARES.tsv) registra la correspondencia. Se eligió esta topología porque un merge directo de esa referencia haría alcanzables los corpus y las trazas ya versionados, incluso si se borraran en un commit posterior.

## Código y manuscritos

| Área | Resolución |
| --- | --- |
| `scripts/measure_ollama.py` | Se recuperó `allow_transition` como opción de los pilotos propios. El ejecutor del compañero llama al preparador con el comportamiento por defecto que rechaza otros modelos residentes. |
| `agents.py`, `pipeline.py`, `sql.py` | La instantánea de los 68 archivos coincide aquí con la base. Se aplicaron las diferencias del compañero para el contrato de FK declaradas en single y multi, su validación y el DDL resultante. El modo predeterminado conserva las FK derivadas y el renderizador determinista. |
| DF, ablaciones y recursos | Se conservan los dos evaluadores, los protocolos y los monitores en sus rutas originales. El reanálisis V2 usa clausuras y criterios históricos. La revisión de pares tiene métricas de relaciones y FK, su síntesis con DF fijas y su monitor por proceso. |
| PostgreSQL | Se integraron pruebas adicionales de DDL y restricciones, incluidas las del compañero. La suite verificó los roles y las bases separadas, la reversión de cambios y la persistencia web en una instancia descartable. |
| Manuscritos | El artículo original permanece identificable en `d91dd55`. Se incorporaron la revisión bajo `paper/` y las fuentes de `paper-cinco-modelos/`. Sus PDF y ZIP revisados exactos quedan en el ZIP del compañero. `paper/output/` en la rama sigue correspondiendo al artículo original y sus hashes. Las fuentes revisadas de ambos manuscritos se conservan sin redactar el artículo definitivo. |

La referencia original experimental `f6bba9d`, la base `d91dd55`, el commit de recuperación y `dff89ff` identifican instantáneas separadas. Los hashes de los planes y del código de cada estudio conservan su valor histórico. Un plan sellado con el código de otro corte seguirá sujeto a su control de hashes y a la aprobación registrada en ese corte.

## Resultados de pares

- El recálculo cotejó cada registro por puesto y por tarea del manifiesto. El piloto de calidad dio 14/30 éxitos integrales, las semillas adicionales 30/60, y RSchema 31/60 DDL aprobados y 0/30 éxitos integrales elegibles. La tabla por puesto registra el hash de cada original y los campos usados para los denominadores.
- La nota de limpieza documenta el descarte de las ejecuciones originales 21 a 23 por contención de GPU debida a Warcraft III. El corte limpio intermedio de 20 precede a las 60 ejecuciones finales. Los primeros 20 registros del corte final reproducen sus 15 DDL aprobados y 12 elegibles sin éxitos integrales. Los registros finales 21 a 23 corresponden a nuevas ejecuciones a las 08:45:15, 08:47:58 y 08:51:42 de Lima. Sus tareas concuerdan con el manifiesto. Las 495 muestras de GPU de esos puestos carecen de los dos PID documentados. Los tres registros contaminados no aparecen en la entrega ni en los árboles de Git revisados.
- El resumen congelado de SchemaAgent declara seis intentos y cero esquemas retornados. Los dos JSON del reintento coinciden con el manifiesto y apuntan a dos trazas concretas. Registran un timeout alrededor de 1200 segundos y un error del lanzador. Hay otras tres trazas del segundo caso con errores de longitud de contexto. Estas trazas muestran actividad del mismo caso y no permiten asignar estados a los otros cuatro puestos del plan de reintento. El corte congelado y el reintento quedan separados.
- Para reproducir el recálculo con la entrega privada ya extraída, ejecute `python scripts/fase09/auditar_pares.py RUTA_ENTREGA_PARES /tmp/pares-fase09`. La proyección permite contrastar los resultados con [RESULTADOS_CONSOLIDADOS.json](RESULTADOS_CONSOLIDADOS.json).

## Revisión de publicación

El repositorio de origen y su directorio RSchema ofrecen acceso a los datos. La revisión del árbol fijado consta en la [nota de viabilidad](docs/revision-articulo/VIABILIDAD_RSCHEMA.md). No se encontró allí una licencia que cubra la redistribución del corpus o de sus anotaciones. El acceso al preprint corresponde a su propia publicación. [Repositorio upstream](https://github.com/hnuGraph/LLM4DBdesign) · [Directorio RSchema](https://github.com/hnuGraph/LLM4DBdesign/tree/main/datasets/RSchema) · [Preprint Text2Schema](https://arxiv.org/abs/2503.23886v2).

Se revisaron las rutas y blobs alcanzables, incluidos contenedores ZIP anidados de la base, los cinco commits de pares y ambas ramas nuevas. La búsqueda cubrió formatos conocidos de claves, DSN con autenticación, asignaciones de secretos y rutas de entornos, modelos y volcados. Las coincidencias observadas en el árbol de publicación fueron ejemplos, variables de entorno o fixtures de pruebas. El cotejo del material textual nuevo con secuencias de 16 palabras de los requisitos originales no detectó coincidencias. El corpus, las anotaciones, las trazas, los modelos y los volcados quedan en [custodia](INVENTARIO_EVIDENCIAS_PRIVADAS.md). La revisión de patrones no sustituye la autorización para redistribuir datos.

Los scripts históricos de empaquetado esperan el árbol privado y sus opciones originales. Las guías que describen esas entregas siguen documentando ese contexto. Para compartir los datos de esta fase corresponde usar la proyección de métricas y los artefactos enumerados en el manifiesto de entrega.

## Comandos para después de la revisión

La integración a `main` queda pendiente de revisión y de la decisión sobre el despliegue automático de Render antes de publicar `main`. Desde el repositorio local, compruebe que la base remota siga siendo ancestro de la rama de integración. Use nombres de ramas explícitos para publicar solo el contenido auditado.

```bash
git fetch origin
git merge-base --is-ancestor origin/main integracion/articulo-final
git diff --check origin/main..integracion/articulo-final
git push -u origin recuperacion/fase081
git push -u origin integracion/articulo-final
```

Una vez aprobadas las ramas y revisado Render, el avance de `main` puede hacerse mediante un PR desde `integracion/articulo-final`, conservando el historial mediante un merge. Si el equipo autoriza el flujo directo y la protección de ramas lo admite, el equivalente local es un avance rápido.

```bash
git switch main
git pull --ff-only origin main
git merge --ff-only integracion/articulo-final
git push origin main
```
