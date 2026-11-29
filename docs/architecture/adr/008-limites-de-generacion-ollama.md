# ADR-008. Límites y recuperación de salidas de Ollama

**Estado**: aceptado.

**Fecha**: 2026-11-27.

## Contexto

El analista agotó dos veces su presupuesto de generación en el
restaurante. La respuesta ya se repetía antes de que el núcleo recibiera
un objeto JSON. Aumentar el presupuesto prolongaría ese patrón.

## Alternativas

- Ajustar la gramática del proveedor y validar la respuesta completa.
- Añadir al límite de formato un detector del arreglo raíz y topes
  compartidos entre los intentos de un diseño.

## Decisión

Se conserva el JSON Schema estricto. El proveedor recibe los límites
de longitud y el backend verifica también la unicidad. El detector
lee el arreglo raíz de atributos durante el streaming. Si se excede
su tamaño o aparecen cuatro repeticiones adicionales, cierra la
consulta y guarda el texto recibido. Se admite un intento interactivo
de recuperación por agente. Los topes por diseño incluyen todos los
agentes y reintentos de Ollama.

## Consecuencias

Una cancelación temprana puede carecer de métricas finales. El
presupuesto carga el máximo solicitado cuando faltan esos datos.
La política de streaming y los límites enviados al proveedor se pueden
variar por separado en un ensayo controlado. El backend conserva sus
validaciones y las corridas registran el perfil efectivo. La auditoría
del dominio sigue siendo necesaria para juzgar la pertinencia de
atributos que el modelo declara y usa de forma coherente.
[Comprobaciones y comandos](../../estabilizacion.md).
