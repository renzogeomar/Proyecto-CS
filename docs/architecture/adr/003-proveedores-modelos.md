# ADR-003. Modelos locales y proveedor gratuito

**Estado**: aceptado.  
**Fecha**: 2026-11-24.

## Contexto

Se quiere comparar tres modelos locales y ofrecer una demostración web sin
cargos por inferencia. La disponibilidad de modelos gratuitos puede cambiar.

## Decisión

Ollama ejecuta `qwen3.5:4b`, `qwen3.5:9b` y `deepseek-r1:8b`, con contexto
configurable de 8192 tokens por defecto. OpenRouter exige un identificador
explícito terminado en `:free`, precio máximo cero y salida JSON estructurada.
No usamos selección aleatoria de modelo en los experimentos. Se registran el
proveedor, el modelo y los tokens devueltos por el servicio.

## Consecuencias

El catálogo gratuito puede no contener los modelos locales elegidos y puede
cambiar. SQLite sirve para la ejecución local. PostgreSQL coordina las
reservas entre procesos y es la opción prevista para el despliegue. La
compatibilidad real del modelo remoto requiere credenciales y una prueba
antes de la demostración.

## Registro de uso y diagnóstico

La cuota usa PostgreSQL cuando se configura `DATABASE_URL` y SQLite para
corridas locales. La reserva representa un intento HTTP. El libro de uso
representa una generación y se actualiza antes de validar el contenido.
Un identificador repetido completa los datos de la misma fila. Si el
proveedor omite el identificador, se registra el uso reportado por esa
respuesta. Las trazas exponen metadatos de la respuesta y un fragmento
acotado y saneado del contenido en fallos.

Se exige JSON Schema al proveedor y se verifica el mismo esquema
localmente antes de pasar al validador de dominio. Los errores HTTP
transitorios pueden reintentarse con espera acotada. Una respuesta
estructuralmente inválida conserva la trazabilidad y pasa al mecanismo
de reintentos de etapa existente.
