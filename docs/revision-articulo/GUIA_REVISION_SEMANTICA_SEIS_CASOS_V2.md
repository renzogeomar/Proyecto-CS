# Revisión personal de seis fichas semánticas V2.1

Las fichas nuevas, **privadas y no aprobadas**, están en `runs/revision-v2/referencias-candidatas-semanticas-v4/`. El paquete privado separado contiene seis `.md`, seis `.json`, un manifiesto y una plantilla de decisiones. Los borradores V2.0 siguen conservados. El `annotation.jsonl` original de RSchema no está disponible en la ruta temporal previa; deberás restaurarlo y verificar su hash antes de congelar referencias.

Revisa cada caso en este orden, abriendo el `.md` y el `.json` con el mismo ID:

| ID final | Decisión concreta |
|---|---|
| `a7dc` | Confirmar las dos identidades PK/FK compartidas; conservar la PK publicada de inspección y decidir si `InspectionID` es alternativa necesaria para eventos del mismo día. |
| `a7ee` | Confirmar unicidad textual de `Application Number`; decidir cómo distinguir aprobaciones repetidas de un aprobador en una fecha. |
| `a8ff` | Mantener `Driver ID` y `User ID` como roles; verificar cardinalidades, cascada y PK compuesta de teléfono. |
| `a938` | Decidir identidad del operador, simultaneidad de operaciones y cómo tratar permisos/rol ausentes del esquema publicado. |
| `aaec` | Decidir si una reinscripción al mismo curso es válida y si se necesita periodo o identificador de inscripción. |
| `a7c8` | Mantener productor y vendedor como roles; decidir identificador de evento y tratamiento de `storage time` ausente. |

Para cada ficha, compara las apariciones físicas con el esquema fuente, confirma o modifica `semantic_id`, revisa las DF por procedencia, PK publicada, claves locales y globales, FK y restricciones. Las propiedades matemáticas solo valen para las DF elegidas; registra alternativas y datos válidos/inválidos. No uses el resultado de ningún modelo para decidir la referencia. Completa `researcher_decisions` en **copias** de los seis JSON; las cinco decisiones deben dejar de ser `null`, y `approval` solo puede pasar a `true` tras tu revisión. No agregues firmas ni dictámenes de especialistas inexistentes.

Si modificas identidades o DF, recalcula en un archivo **nuevo**:

```bash
cd /home/renzo/Documents/articulo
export PYTHONPATH="$PWD/src"
.venv/bin/python scripts/revision_v2/recalculate_reference_v2.py \
  --input runs/revision-v2/referencias-revisadas-privadas-v1/67552f0a13602ec03b41a7dc.json \
  --output runs/revision-v2/referencias-recalculadas-privadas-v1/67552f0a13602ec03b41a7dc.json
```

Repite con cada ID que cambies, revisa la salida y forma un directorio final de seis JSON coherentes. El script rechaza una correspondencia física incompleta, PK publicadas alteradas y extremos FK incoherentes. Para una variante que cambia la PK del esquema publicado, conserva la PK original en la referencia estructural y documenta la alternativa por separado; no la conviertas en una supuesta PK publicada.

Para una ejecución externa futura, prepara una alineación privada por diseño. Ejemplo de estructura, **no de respuesta esperada**:

```json
{
  "attributes": {"id_generado": "identidad_semantica_revisada", "atributo_extra": null},
  "tables": {"tabla_generada": "Tabla publicada"}
}
```

Una clave generada ausente del mapa queda pendiente; `null` declara explícitamente un atributo adicional. Pueden mapearse dos apariciones generadas a una identidad global si representan la misma entidad. La tabla y los extremos FK necesitan alineación propia. El resultado se genera **después** de la inferencia, sin poner la referencia en el prompt:

Si dos FK conservan los mismos extremos tras el mapeo pero representan roles distintos, el estado queda pendiente. En ese caso agrega `"fk_roles": ["rol_de_la_primera_fk", "rol_de_la_segunda_fk"]` en el orden de las FK del artefacto generado; la lista debe tener una entrada por FK.

```bash
.venv/bin/python scripts/revision_v2/evaluate_external_v2.py \
  --record runs/revision-v2/CAMPANA_AUTORIZADA/ID_DEL_PUESTO.json \
  --reference runs/revision-v2/REFERENCIAS_CONGELADAS/references/ID_DEL_CASO.json \
  --alignment runs/revision-v2/ALINEACIONES_PRIVADAS/ID_DEL_PUESTO.json \
  --output runs/revision-v2/EVALUACION_DERIVADA_NUEVA/ID_DEL_PUESTO.json
```

Los nombres en mayúsculas son marcadores que debes sustituir. La ruta de campaña aún no existe: **no ejecutes ese comando hasta autorizar la campaña**. La congelación continúa requiriendo tu archivo privado de decisiones, el JSONL original, aprobación del protocolo y hashes finales; su comando sigue en [la guía de revisión previa](GUIA_REVISION_SEIS_CASOS_V2.md), usando ahora las fichas V2.1 revisadas. La aprobación de ejecución es una acción posterior e independiente.
