# Seguridad y alcance de la demostración

| Riesgo | Defensa implementada | Verificación |
|---|---|---|
| Consumo de cuota o lectura sin acceso | Sesión firmada obligatoria para las rutas de diseños, modelos, exportaciones, versiones e indicadores. | Invitados reciben redirección o HTTP 401. |
| Intentos de contraseña | Comparación de digests en tiempo constante. Cinco fallos por conexión de origen en diez minutos. La memoria tiene un máximo de 4096 orígenes. | Contraseña inválida y sexto intento probados. |
| Uso de una cookie fuera de sesión | Firma HMAC-SHA-256, expiración de 12 horas, cookie `__Host-` sobre HTTPS, `Secure`, `HttpOnly`, `SameSite=Lax` y sin `Domain`. | Firma incorrecta, vencimiento y rotación de credenciales. |
| CSRF | Token firmado en el formulario de entrada. Mutaciones de la aplicación con token de sesión en `X-CSRF-Token` y `Origin` exacto. | POST sin token, con token incorrecto y con origen distinto reciben HTTP 403. |
| Ejecución de contenido en el navegador | CSP con nonce por respuesta, sin scripts externos. `frame-ancestors 'none'`, `X-Frame-Options: DENY`, `nosniff`, `Referrer-Policy` y `no-store`. | Política y nonce comprobados. |
| Exposición de configuración y trazas | Las credenciales llegan mediante variables de entorno. Producción publica códigos y métricas permitidos, y conserva las trazas crudas en PostgreSQL. | La API y el JSON exportado omiten contenido crudo y mensajes internos. |
| Carga de DDL fuera de la gramática | Permite tablas con tipos del compilador, PK, UNIQUE, FK y sus índices. Verifica todo el lote antes de conectar y exige referencias a tablas creadas en el mismo lote. | Sentencias ajenas y referencias externas rechazadas antes de abrir una conexión. |
| Acceso a los datos de la aplicación | Dos bases efectivas y dos roles sin membresías ni privilegios elevados. El arranque exige que carezcan de CONNECT cruzado, incluidos los privilegios de PUBLIC. | Dos roles reales en PostgreSQL. Se probó que el validador no puede conectarse a la base de diseños. |
| Objetos persistentes y bloqueo por SQL | Esquema nuevo por ejecución, rollback incluso ante errores y plazos de 8 s por sentencia, 2 s de bloqueo y 20 s por lote una vez conectado. PostgreSQL 17+ añade un límite del servidor para la transacción. | DDL válido e inválido dejan cero esquemas de validación. |
| Reejecución al reiniciar | Las migraciones tienen bloqueo y transacción por versión. Los trabajos huérfanos quedan en error con su UUID. El cierre impide que arranquen pendientes y señala el fin de la ejecución entre etapas. | Dos inicializaciones, recuperación de trabajos huérfanos y persistencia de diseños, cuotas y tokens. |

La contraseña da acceso compartido a todos los diseños de la demo.
Cada navegador tiene su propia sesión firmada. Cerrar sesión elimina
la cookie de ese navegador. Cambiar la contraseña o el secreto revoca
las sesiones existentes. Una cookie copiada puede seguir siendo válida
hasta su expiración si las credenciales conservan sus valores.

El límite de intentos es en memoria y usa la dirección que ve el
servidor. En Render puede agrupar varios visitantes detrás de un proxy y
se reinicia con el proceso. El APP_ORIGIN de producción se fija mediante
configuración y el servidor no confía en cabeceras de cliente reenviadas.
Usa requisitos de demostración y restringe el acceso directo a PostgreSQL
a quienes deban administrar sus datos.

El modo local sin autenticación escucha únicamente en loopback.
Producción exige HTTPS público, dos bases y OpenRouter. El validador se
instala en una base dedicada a DDL transitorio. La gramática, el rol y la
separación de conexiones son controles independientes.
[Privilegios PostgreSQL](https://www.postgresql.org/docs/current/ddl-priv.html) y [plazos de ejecución](https://www.postgresql.org/docs/current/runtime-config-client.html).

El proveedor externo conserva sus límites de capacidad. Una sesión
válida puede consumir la cuota interna compartida. El registro cuenta
cada intento HTTP reservado. Los tokens reportados se guardan aunque la
generación falle en una validación posterior.

Consulta la [guía de despliegue](despliegue-render.md) para preparar las
bases, verificar roles y completar la demostración publicada.
