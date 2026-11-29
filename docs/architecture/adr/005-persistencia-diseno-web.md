# ADR-005. Persistencia de diseños de la web

**Estado:** aceptado.

**Fecha:** 2026-11-25.

Con `DATABASE_URL`, `modelador serve` ejecuta FastAPI y aplica las
migraciones SQL numeradas durante el arranque. El diseño y su primera
versión se finalizan en la misma transacción. La validación de DDL usa
la conexión indicada por `VALIDATION_DATABASE_URL`. La cuota y el libro
de uso conservan sus tablas en la base de la aplicación.

Cada instancia mantiene un bloqueo asesor de PostgreSQL por su ID
durante su vida. En el arranque se marcan como interrumpidos los diseños
pendientes de instancias cuyo bloqueo ya está libre. Este mecanismo
permite iniciar otra instancia mientras hay diseños activos. El progreso
intermedio es local al proceso y la consulta de estado lee PostgreSQL.

La solicitud de cancelación se guarda en PostgreSQL y se consulta entre
llamadas al proveedor. El estado de cancelación prevalece al finalizar.
El servidor previo sigue disponible para el trabajo local con archivos
cuando se omite `DATABASE_URL`.

Las ediciones manuales generan una versión nueva desde las dependencias
enviadas y el diccionario de la versión base. La síntesis usa el núcleo
3FN y el generador de DDL sin llamar al proveedor. El registro del diseño
se bloquea al guardar y se compara la versión base con la versión actual.
Las exportaciones leen la versión solicitada y conservan los resultados
de las ediciones previas.
