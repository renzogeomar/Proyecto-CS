# Fase 06.1 — Corrección de referencias semánticas

**Fecha:** 9 de diciembre de 2026. No se realizaron inferencias, SQL ni cambios en V1, pilotos, Render o artículo. Las fichas de fase 06 en `referencias-candidatas-privadas-v1/` se conservan. Los nuevos borradores privados están en `runs/revision-v2/referencias-candidatas-semanticas-v4/`; intentos intermedios v1–v3 se conservaron, sin aprobarlos.

## Problema y corrección

La ficha anterior asignaba una identidad global diferente a cada columna física. En construcción, las FK `Project ID` e `Inspector ID` repetían las PK y producían 17 atributos globales y una cuarta relación de clave. El borrador nuevo conserva **17 apariciones físicas reversibles y 15 identidades semánticas candidatas**. Las FK del mismo identificador comparten identidad; su igualdad de valores y entidad destino quedan registradas por separado. La síntesis global ahora produce **tres tablas**, con 3FN, preservación y unión sin pérdida respecto de las DF estructurales candidatas. Esa auditoría no certifica que las DF sean verdades del dominio.

| Caso | Apariciones | Identidades candidatas | Síntesis global | Baseline local por entidad |
|---|---:|---:|---:|---:|
| Construcción `…a7dc` | 17 | 15 | 3 | 3 |
| Finanzas `…a7ee` | 18 | 15 | 4 | 4 |
| Transporte `…a8ff` | 19 | 17 | 5 | 5 |
| Software `…a938` | 16 | 15 | 4 | 3 |
| Educación `…aaec` | 21 | 18 | 5 | 4 |
| Manufactura `…a7c8` | 25 | 22 | 6 | 5 |

En software, educación y manufactura la síntesis de un **universo único** agrega una relación puente de clave global. Ese universo no representa necesariamente una relación universal del dominio. El baseline prospectivo usa síntesis y auditoría **por entidad**, conserva los nombres de entidad y no reclama unión sin pérdida global. Los alias `Driver ID`/`User ID` y `Producer Employee ID`/`Salesperson Employee ID` permanecen distintos aun cuando sus FK apuntan a la misma entidad. Igualar valores por FK no crea una DF ni justifica fusionar roles. La correspondencia física `{tabla, columna} → identidad` permite reconstruir el esquema publicado.

Las PK publicadas, claves candidatas locales calculadas por proyección y claves candidatas del universo global se almacenan por separado. La variante de construcción conserva la PK estructural `{Project ID, Inspector ID, Inspection Date}` y propone `InspectionID` solo como **alternativa pendiente** para múltiples inspecciones el mismo día. Los otros cinco casos tienen variantes de evento o rol explícitas en sus fichas. `recalculate_reference_v2.py` recalcula clausuras, cobertura mínima, claves, síntesis y auditorías en una copia nueva; la congelación rechaza resultados matemáticos obsoletos y extremos FK incoherentes. No se aprueba ninguna referencia automáticamente.

## Evaluación posterior a la generación

`score_run()` mantiene métricas literales y agrega `external_semantic` cuando la referencia es V2.1. El informe literal incluye el chequeo de universo y un recuento sobre la unión de nombres; los ceros literales no son veredictos semánticos. Sin mapa, el estado semántico es `pending_alignment`, sin ceros ni éxitos semánticos automáticos. `campaign_v2.py` escribe un artefacto derivado `*-semantic.json` tras cada registro, con hashes de ejecución y referencia; `evaluate_external_v2.py` admite una alineación revisada posteriormente, sin reejecutar el modelo. El mapeo admite varias apariciones generadas para una identidad, valores `null` explícitos para atributos adicionales y ausencias de claves de mapeo como **pendientes**. Informa faltantes, adicionales, repeticiones, DF por implicación, alineación de tablas, PK y extremos FK con origen/destino; una variación de atributos deja la auditoría formal pendiente de revisión. La validez de diseños alternativos nunca se concede solo por un nombre diferente. PostgreSQL y restricciones con datos son estados separados.

La generación recibe únicamente el requisito original. La referencia se pasa al evaluador después y se mantiene en el árbol privado `runs/`, ignorado por Git. Los cinco alias FK con nombres diferentes requieren correspondencia de columnas y roles; el compilador actual no puede asumir que dos nombres diferentes designan la misma identidad ni derivar automáticamente todas esas FK. Las métricas semánticas son V2.1; las métricas históricas V2.0 y V1 no se reescribieron.

## Bloque secuencial

La campaña candidata marca cada puesto con `allow_resident_transition=true`. Durante **preparación**, `prepare_model` descarga el residente anterior cuando cambia el digest, registra cada descarga y realiza calentamiento; la medición del diseño comienza después. Los pilotos existentes conservan la política previa por defecto. La prueba con un modelo residente distinto confirma que el bloque no falla por esa condición prevista; un fallo real de descarga, contexto o monitor sigue creando incidencia. El plan de 144 puestos permanece bloqueado hasta revisión personal, congelación y autorización separada.
