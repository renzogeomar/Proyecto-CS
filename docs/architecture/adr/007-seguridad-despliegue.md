# ADR-007. Acceso a la demo y aislamiento de PostgreSQL

**Estado**: aceptado.

**Fecha**: 2026-11-26.

## Contexto

La demostración pública consume cuota de OpenRouter y valida DDL a partir
de diseños generados. Los diseños y cuotas deben persistir entre procesos.

## Alternativas

- Identidad individual con un proveedor externo y dos instancias de bases.
- Acceso compartido con sesión firmada y dos bases lógicas con roles separados.

## Decisión

La demo usa una contraseña compartida, cookies firmadas sobre HTTPS y
protección CSRF. La aplicación y el validador usan roles sin permisos
cruzados y bases lógicas dedicadas. Una lista de sentencias permitidas y
una transacción que se revierte protegen el entorno de validación. El
servicio contenedorizado arranca con OpenRouter gratuito y un solo proceso
de FastAPI. Ollama se conserva como opción local.

## Consecuencias

Los visitantes autenticados comparten historial y cuota. Los dos roles y
bases se aprovisionan antes de iniciar FastAPI. Una sola instancia Free de
Render puede alojar las dos bases lógicas y tiene un plazo de expiración.
Los reinicios marcan los trabajos interrumpidos y conservan los resultados
persistidos. [Detalles de seguridad](../../seguridad.md) ·
[Guía de despliegue](../../despliegue-render.md).
