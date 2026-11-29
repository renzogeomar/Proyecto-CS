# ADR-004. Diagnóstico de consultas locales a Ollama

**Estado:** aceptado.

**Fecha:** 2026-11-25.

## Contexto

El progreso contaba únicamente `message.content`. En los casos donde
DeepSeek ocupaba el tiempo en `message.thinking`, la consola informaba cero
caracteres y el JSON de error carecía de esa evidencia.

## Decisión

Registrar ambos canales y sus primeras llegadas por separado. Analizar
únicamente `message.content` con los mismos esquemas y el mismo flujo de
validación. Guardar el texto parcial de cada canal ante un error o una
cancelación. Combinar las mediciones de llegada del cliente con los tiempos
y los tokens del mensaje final de Ollama cuando esté disponible.

Usar el benchmark existente con filtros de caso y modo para que el
diagnóstico evalúe la misma entrada y aplique las mismas métricas que la
comparación completa. El muestreo de recursos es externo al cliente y se
guarda junto a los resultados del benchmark.

## Consecuencias

Un límite de tiempo puede dejar tiempos de llegada y caracteres observados
sin tiempos internos de Ollama. Las muestras de CPU, RAM y GPU representan
el equipo durante la prueba. El contexto y las opciones de generación se
registran por corrida para comparar configuraciones.

## Comparación controlada y perfil de DeepSeek

El monitor permite preparar cada caso y modo en frío o con un calentamiento
separado. Verifica la residencia en Ollama y registra la versión del
servidor, el digest del modelo y las opciones. El primer agente de una
corrida en frío incluye la carga inicial. Las etapas siguientes pueden
reutilizar el modelo residente.

Para `deepseek-r1:8b`, el perfil explícito `raw-prefill` usa el endpoint
`/api/generate` y un prefijo que cierra el bloque de razonamiento antes de
la generación. El prompt conserva las instrucciones de los agentes y
envía el esquema original. El perfil predeterminado sigue usando
`/api/chat`. Las corridas del perfil experimental llevan su identificador
en el JSON y el CSV y se comparan en una serie propia.
