# Anotación independiente de seis casos externos V2

El manifiesto `runs/revision-v2/rschema-candidatos-v2/manifest.json` fijó seis ID de seis sectores y tamaños 2/2/2 antes de ver resultados de inferencia. Los archivos fuente de RSchema permanecen en `/tmp/rschema-v2-locked/`; no se añaden al repositorio ni al ZIP. El paquete privado `runs/revision-v2/rschema-anotacion-privada-v2/` contiene **12 fichas independientes**, seis formularios de desacuerdos/adjudicación y seis fichas de diseño experto. Son borradores de apoyo sin firma ni validación humana. Cada revisor debe trabajar sin ver la ficha del otro ni salidas de nuestros modelos.

Para cada caso, los dos revisores deben registrar por separado: requisito original, universo semántico de atributos, correspondencia reversible con cada tabla/columna fuente, DF con frase de evidencia o supuesto explícito, PK y **todas** las claves candidatas justificadas por clausuras, FK con columnas ordenadas de ambos extremos y rol, cardinalidades y restricciones de negocio, ambigüedades, y operaciones sintéticas válidas e inválidas con SQLSTATE previsto. Una referencia RSchema es apoyo técnico, no una anotación humana de DF ni prueba de equivalencia semántica. El campo `tabla__columna` normalizado identifica la aparición de una columna, no un atributo del dominio.

Tras cerrar las fichas individuales, un adjudicador registra cada discrepancia, resolución y evidencia, mantiene el historial de las dos propuestas y firma una referencia congelada con SHA-256. El diseño experto se realiza por separado, antes de consultar resultados del modelador. La base de datos de prueba debe usar tipos y nombres del DDL efectivo de cada diseño; las inserciones ajenas al diseño no cuentan. No marcar `approved_by_two_reviewers` por disponer de dos plantillas vacías.

## Cinco referencias con alias de rol en los seis casos

| Caso | Origen | Destino | Observación pendiente |
|---|---|---|---|
| `...a7c8` | `Production Record.Producer Employee ID` | `Employee.Employee ID` | Rol productor |
| `...a7c8` | `Sales Record.Salesperson Employee ID` | `Employee.Employee ID` | Rol vendedor; misma tabla destino, rol distinto |
| `...a8ff` | `Vehicle.Driver ID` | `Personnel.Personnel ID` | Conductor |
| `...a8ff` | `User Phone Table.User ID` | `Personnel.Personnel ID` | Usuario; mismo destino que conductor |
| `...a938` | `Operation Log.User ID` | `Operator.ID` | Usuario u operador |

El compilador actual deriva FK cuando la tabla origen contiene el **mismo nombre** de la PK destino; estos cinco pares con nombres distintos no quedan representados de manera fiable por esa regla. El evaluador FK V2 histórico alinea tablas por PK y presume columnas homónimas; puede devolver `adjudication_required` en casos externos. Una misma tabla destino puede recibir varias FK con roles diferentes. No colapsar roles, no cambiar la referencia para hacer coincidir el compilador y no excluir estos casos según éxitos previstos. Antes de puntuar FK externas hace falta un contrato de mapeo de extremos adjudicado y un evaluador que preserve origen, destino, orden y rol.

## Acciones personales y especializadas

1. Investigador: entregar las fichas privadas a dos revisores independientes, confirmar autorización para uso privado de RSchema y custodiar textos originales fuera de Git/ZIP.
2. Revisores: verificar semántica, DF, claves, FK, restricciones y datos; dejar evidencia textual y supuestos. El segundo revisor no ve las respuestas del primero.
3. Adjudicador: resolver desacuerdos, revisar especialmente los cinco alias de rol, firmar referencia congelada y diseño experto separado.
4. Codex, después de recibir las referencias adjudicadas: validar formato, hashes y métricas reproducibles. No sustituye la validación semántica humana.

Comando para reproducir **solo las plantillas en un destino nuevo**, sin inferencias:

```bash
cd /home/renzo/Documents/articulo
export PYTHONPATH="$PWD/src"
.venv/bin/python scripts/revision_v2/expert_packet_v2.py \
  --schemas /tmp/rschema-v2-locked/annotation.jsonl \
  --manifest runs/revision-v2/rschema-candidatos-v2/manifest.json \
  --catalog runs/revision-v2/rschema-candidatos-v2/catalog_local.json \
  --output runs/revision-v2/rschema-anotacion-privada-v2-nueva
```
