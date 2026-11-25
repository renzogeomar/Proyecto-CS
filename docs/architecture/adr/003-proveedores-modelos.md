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
cambiar. Las cuotas locales usan SQLite con reserva atómica y persisten en el
archivo configurado; no coordinan instancias con sistemas de archivos distintos
ni sobreviven a la pérdida del disco. La fase de persistencia debe sustituirlas
por PostgreSQL para el despliegue. La compatibilidad real del modelo remoto
requiere credenciales y una prueba antes de la demostración.
