# Guía de despliegue en Render

## Estado y alcance

El Blueprint y la imagen están preparados. La autenticación, el arranque de
FastAPI con `PORT`, el apagado por SIGTERM y el aislamiento se verificaron
localmente con PostgreSQL y respuestas de proveedor simuladas. Construir
y ejecutar la imagen requiere acceso a Docker. El daemon local rechazó
el acceso a `/var/run/docker.sock`. El despliegue público y la generación
real desde Render siguen pendientes de autorización y verificación.

Render ofrece Web Service y una instancia PostgreSQL gratuita activa por
workspace. El PostgreSQL Free tiene 1 GB, vence tras 30 días, carece de
copias de seguridad gestionadas y puede reiniciarse. Tras expirar hay un
período de 14 días para actualizar el plan antes del borrado. El servicio
web gratuito se suspende tras 15 minutos de inactividad y puede tardar
aproximadamente un minuto en volver. Usa esta opción para una demo
temporal, exporta antes del vencimiento y revisa los límites de uso.
Para conservar datos durante más tiempo puedes usar PostgreSQL existente
con copias y dos bases lógicas aisladas. Cualquier plan de pago requiere
tu decisión previa.
[Planes gratuitos](https://render.com/docs/free).

## 1. Preparar el repositorio

Desde la raíz comprueba la rama y la revisión que se va a publicar.

```bash
git branch --show-current
git status --short
git log -5 --oneline
git diff --check
```

Revisa que las credenciales estén en variables de entorno de Render.
La lista de inclusión de `.dockerignore` limita el contexto al paquete,
su manifiesto, las migraciones y la lista de dependencias fijadas. Envía
la rama al repositorio conectado a Render solo cuando autorices la
publicación.

```bash
git push -u origin fase-1-modelos
```

## 2. Crear el PostgreSQL dedicado

1. En Render elige **New → Postgres** y selecciona **Free** si tienes
   disponibilidad. Usa Oregon, la región predeterminada del Blueprint.
   Si eliges otra región, declara el mismo valor como `region` del servicio
   en `render.yaml` antes de publicarlo.
2. Selecciona una base dedicada para la aplicación. Anota el nombre
   **efectivo** que aparece en **Info**, porque Render puede añadir un sufijo.
3. En **Connect**, identifica host externo, puerto y usuario inicial
   administrador. Autoriza únicamente tu acceso externo para preparar la
   base. Usa la conexión interna para el servicio web en la misma región.
4. El script se ejecuta contra la base dedicada y crea la base lógica
   `modelador_validation` y los roles de aplicación y validación.
   Restringe CONNECT de PUBLIC en ambas bases. Si reutilizas un servidor,
   verifica primero que esos nombres y permisos estén reservados para
   este proyecto. Render permite crear bases lógicas adicionales dentro
   de una misma instancia. Los roles creados por SQL se gestionan con
   PostgreSQL. [Conexiones y bases adicionales](https://render.com/docs/postgresql-creating-connecting)
   y [credenciales de PostgreSQL](https://render.com/docs/postgresql-credentials).

```bash
export PGHOST='HOST_EXTERNO_DE_RENDER'
export PGPORT=5432
export PGDATABASE='NOMBRE_EFECTIVO_BASE_APLICACION'
export PGUSER='USUARIO_ADMIN_DE_RENDER'
export PGSSLMODE=require
psql -X -W -f scripts/setup_validator_role.sql
psql -X -W
```

Dentro de `psql`, asigna contraseñas distintas a los roles con las
indicaciones interactivas. Puedes elegir contraseñas largas con caracteres
seguros en URL. Si contienen otros caracteres, codifícalos en el DSN.

```text
\password modelador_app
\password modelador_validator
\q
```

Comprueba los permisos en ambas direcciones. Los dos últimos comandos
deben fallar con permiso de conexión denegado.

```bash
PGUSER=modelador_app psql -X -W -c 'SELECT current_database(), current_user;'
PGUSER=modelador_validator PGDATABASE=modelador_validation psql -X -W -c 'SELECT current_database(), current_user;'

PGUSER=modelador_validator psql -X -W -c 'SELECT 1;'
PGUSER=modelador_app PGDATABASE=modelador_validation psql -X -W -c 'SELECT 1;'
```

En Render usa las credenciales de los roles restringidos. Sustituye los
marcadores al introducir los valores en **Environment**.

```text
DATABASE_URL=postgresql://modelador_app:PASSWORD_APP@HOST_INTERNO:5432/BASE_APP?sslmode=require
VALIDATION_DATABASE_URL=postgresql://modelador_validator:PASSWORD_VALIDATOR@HOST_INTERNO:5432/modelador_validation?sslmode=require
```

El rol de la aplicación crea sus tablas en `modelador_app_data`; el
validador opera en su propia base. El arranque comprueba identidades,
privilegios y permisos cruzados antes de migrar. Si tu proveedor impide
crear la segunda base o los roles, usa un PostgreSQL que permita cumplir
esas condiciones. Revisa y limita el acceso externo tras el aprovisionamiento.
[Modelo de seguridad](seguridad.md).

## 3. Configurar el Blueprint y los secretos

1. En Render elige **New → Blueprint**, conecta el repo y selecciona
   `fase-1-modelos` y `render.yaml` en la raíz.
2. Revisa que solo se vaya a crear el Web Service Docker con plan
   **Free**. Las bases se preparan aparte. Los despliegues posteriores son
   manuales. Aplicar el Blueprint crea el servicio y puede iniciar su
   primer despliegue.
3. Introduce `DATABASE_URL` y `VALIDATION_DATABASE_URL` de la sección
   anterior en los campos secretos. Usa `APP_PASSWORD` de al menos 12
   caracteres y conserva `SESSION_SECRET` generado por Render. El
   secreto debe tener al menos 32 caracteres. `APP_SECURE_COOKIES=true`
   es obligatorio. `APP_ORIGIN` se obtiene de `RENDER_EXTERNAL_URL`;
   si usas dominio propio, fija `APP_ORIGIN` como su origen HTTPS exacto.
4. Configura `OPENROUTER_API_KEY` con la clave del proyecto y
   `OPENROUTER_MODEL` como un identificador explícito `:free` con
   salida estructurada. Puedes consultar el catálogo sin consumir una
   generación con `python scripts/list_openrouter_free.py`. Para
   autorizar más perfiles introduce `WEB_OPENROUTER_MODELS` como
   lista separada por comas. La aplicación acepta solo OpenRouter en
   producción y mantiene el requisito de precio de entrada y salida cero.
5. Revisa `LLM_PROVIDER=openrouter`, `MAX_RUNS_PER_DAY=10`,
   `MAX_CALLS_PER_DAY=40`, `MAX_CALLS_PER_RUN=12`,
   `MAX_REQUIREMENTS_CHARS=6000`, `MAX_OUTPUT_TOKENS=4096`,
   `LLM_TIMEOUT_SECONDS=120`, `OPENROUTER_MAX_RETRIES=1` y
   `OPENROUTER_MAX_RETRY_WAIT_SECONDS=10`. El puerto se toma de
   `PORT`, que Render establece a 10000 por defecto. El estado de salud
   se consulta en `/healthz`.
   [Variables y secretos](https://render.com/docs/configure-environment-variables),
   [Blueprint](https://render.com/docs/blueprint-spec) y [puerto del servicio](https://render.com/docs/web-services#port-binding).

## 4. Primer despliegue y verificación pública

1. Confirma el plan y aplica el Blueprint. En **Events → Logs** revisa
   el arranque, las migraciones y el estado de salud. Si cambias variables
   más tarde usa **Save and deploy** o **Manual Deploy → Deploy latest commit**.
2. En otra terminal guarda la URL pública y comprueba salud y protección.

```bash
export DEMO_URL='https://TU-SERVICIO.onrender.com'
curl -fsS "$DEMO_URL/healthz"
curl -sS -o /dev/null -w '%{http_code}\n' "$DEMO_URL/"
curl -sS -o /dev/null -w '%{http_code}\n' "$DEMO_URL/admin/usage"
```

Los resultados esperados son `{"status":"ok"}`, HTTP 303 y HTTP 401.
Abre la URL en una ventana privada, prueba una contraseña incorrecta y
luego inicia sesión. Verifica el perfil autorizado y el panel de cuota
antes de ejecutar un requisito pequeño no confidencial. El botón
**Diseñar** realiza una llamada real y requiere tu autorización de uso.
Comprueba el UUID, los estados de normalización y PostgreSQL, la
descarga por versión y el aumento de contadores y tokens reportados.

En Render usa **Manual Deploy → Restart service** o inicia un nuevo
despliegue de la misma revisión. Abre el mismo UUID en el historial y
compara versiones, auditoría y saldo. Durante una prueba de interrupción
un trabajo huérfano debe aparecer como error de reinicio. La aplicación
no programa un reenvío de ese trabajo. Una consulta ya iniciada puede
seguir hasta su plazo o hasta que Render termine el proceso. Una parada
forzosa puede perder el progreso que aún estaba en memoria. Las reservas
y los tokens ya asentados en PostgreSQL se conservan.
[Despliegues y señales de apagado](https://render.com/docs/deploys).

## 5. Docker local

```bash
docker build -t modelador-3fn:local .
```

En Linux, con PostgreSQL accesible por TCP en el host y las dos bases
de prueba preparadas, exporta los dos DSN locales de roles limitados.
El siguiente arranque comprueba producción y salud sin llamar a
OpenRouter. Usa secretos **de prueba** para esta comprobación.

```bash
export APP_ENV=production APP_ORIGIN=https://demo.test APP_SECURE_COOKIES=true
export APP_PASSWORD='solo-pruebas-locales'
export SESSION_SECRET="$(python -c 'import secrets; print(secrets.token_urlsafe(36))')"
export LLM_PROVIDER=openrouter OPENROUTER_MODEL=example/test:free OPENROUTER_API_KEY=prueba-sin-red
export PORT=18765
docker run --rm --name modelador-smoke --network host \
  -e DATABASE_URL -e VALIDATION_DATABASE_URL -e APP_ENV -e APP_ORIGIN \
  -e APP_PASSWORD -e SESSION_SECRET -e APP_SECURE_COOKIES -e PORT \
  -e LLM_PROVIDER -e OPENROUTER_MODEL -e OPENROUTER_API_KEY modelador-3fn:local
```

En otra terminal ejecuta `curl -fsS http://127.0.0.1:18765/healthz`.
Cierra la prueba con `docker stop modelador-smoke`. Para usar Ollama
en el equipo sin autenticación conserva el arranque local por CLI
en `127.0.0.1` y limpia las variables de producción de tu shell.

## 6. Copias, errores y evidencias

Antes del vencimiento de PostgreSQL Free, exporta con el rol de la app
y conserva la copia en un directorio privado. Configura `PGHOST`,
`PGPORT`, `PGDATABASE` y `PGSSLMODE=require` para el acceso externo
autorizado. `-W` solicita la contraseña sin incluirla en la línea de
comandos.

```bash
mkdir -p runs/respaldo-render
(umask 077; PGUSER=modelador_app pg_dump -W -Fc -n modelador_app_data \
  -f "runs/respaldo-render/modelador-$(date +%Y%m%d).dump")
```

| Síntoma | Comprobación |
|---|---|
| Arranque rechaza bases o roles | Ejecuta las cuatro comprobaciones de conexión de la sección 2. Revisa que ningún DSN use el administrador ni la misma base efectiva. |
| Error de sitio al entrar | Abre el origen HTTPS configurado y recarga el formulario para obtener otro token CSRF. Usa el dominio de Render o el origen personalizado configurado. |
| HTTP 429 en el proveedor | Revisa el saldo interno, el código `http_rate_limited` y la guía de OpenRouter. Las cuotas externas se aplican independientemente. |
| Cuota interna agotada | El panel indica el límite y próxima medianoche UTC. Revisa diseños, llamadas y llamadas por diseño. |
| DDL rechazado o base no disponible | Revisa los permisos del validador, que la base exista y los límites de ejecución. |
| La primera visita demora | Abre la demo con antelación. Revisa que el Web Service y el PostgreSQL Free estén disponibles. |
| Docker local da permiso denegado | Verifica el acceso de tu usuario al daemon o usa un entorno Docker autorizado. |
| Desaparecen datos después de un mes | Revisa la expiración del plan. Usa la copia o una base que cubra la duración requerida. |

Guarda capturas del plan Free y estado del servicio, el formulario de
acceso vacío, la salud pública, el diseño autenticado con UUID y
auditoría, el panel de cuotas antes y después, el mismo UUID tras
reiniciar y los logs de arranque. Oculta credenciales, datos privados,
cabeceras de sesión y URLs de conexión. Conserva la revisión del
repositorio junto a las capturas.

## Checklist de aceptación

- [x] Blueprint, imagen y aprovisionamiento PostgreSQL preparados.
- [x] Sesiones, CSRF y rutas protegidas comprobadas localmente.
- [x] Arranque de producción, salud, apagado, persistencia y cuotas comprobados localmente.
- [ ] Imagen construida y ejecutada localmente con acceso a Docker.
- [ ] Render iniciado con dos bases aisladas y salud HTTP 200.
- [ ] Diseño real autorizado en Render, guardado y descargable.
- [ ] Mismo UUID, versiones, auditoría y consumo confirmados después de reiniciar Render.
