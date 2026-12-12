# Revisión propia de seis casos externos

Las fichas y JSON **privados** están en `runs/revision-v2/referencias-candidatas-privadas-v1/`; el ZIP privado se entrega por separado. Cada ficha incluye el requisito original, procedencia y hashes, universo reversible, claves, DF con procedencia, FK con roles, ambigüedades, síntesis, auditoría y plan de datos. Los resultados matemáticos se refieren solo a las DF estructurales candidatas. Ninguna ficha está aprobada.

| ID abreviado | Sector / tablas | Decisión prioritaria del investigador |
|---|---|---|
| `…a7dc` | Construcción / 3 | Si proyecto + inspector + fecha distingue realmente cada inspección. |
| `…a7ee` | Finanzas / 4 | Si aprobador + solicitud + fecha distingue etapas múltiples; `Application Number` sí es único en el texto. |
| `…a8ff` | Transporte / 5 | Roles `Driver ID` y `User ID` hacia `Personnel ID`; clave compuesta del teléfono respaldada por texto. |
| `…a938` | Software / 3 | Permisos y rol requeridos pero ausentes del esquema publicado; posible colisión de operaciones simultáneas. |
| `…aaec` | Educación / 4 | Reinscripción frente a PK estudiante + curso; semántica de `Registration Time`. |
| `…a7c8` | Manufactura / 5 | `storage time` requerido pero ausente; productor y vendedor como roles distintos de Employee. |

## Secuencia de revisión

1. Abrir el `.md` y su `.json` para el mismo ID. Corroborar manualmente requisito y esquema publicado con la fuente privada y hashes. Registrar explícitamente qué DF se desprenden de frases del requisito, cuáles solo de PK publicada y cuáles son supuestos.
2. Verificar el mapeo reversible `attribute_mapping`; revisar los cinco alias de FK con origen y destino de nombre distinto. Confirmar cardinalidades, PK, claves candidatas y restricciones de negocio. No fusionar `Driver ID`, `User ID`, `Producer Employee ID` o `Salesperson Employee ID` sin decidir sus roles.
3. Revisar `minimal_cover`, `key_closures`, `deterministic_synthesis` y `deterministic_audit`; recalcularlos si cambia alguna DF. Anotar variantes de sensibilidad para reglas ambiguas. Proponer datos válidos e inválidos específicos, con tipos solo cuando estén justificados.
4. Conservar el borrador original y editar una **copia** de cada JSON. Completar las cinco decisiones `textual_fds`, `schema_pk_as_domain_rule`, `role_aliases`, `ambiguities`, `alternatives`; dejar `approval=false` mientras haya incertidumbre material. Una decisión puede indicar “rechazada” o “no aplicable” con motivo; no debe quedar en `null`.
5. Aprobar personalmente cada copia y después el protocolo. Usar el template privado `decision-template.json`, actualizado con el SHA-256 **final** de cada copia y una justificación individual. No usar nombres de revisores ficticios ni lenguaje de consenso experto.

Para preparar un borrador nuevo sin alterar el actual:

```bash
cd /home/renzo/Documents/articulo
PYTHONPATH=src .venv/bin/python scripts/revision_v2/draft_references_v2.py --output runs/revision-v2/referencias-candidatas-privadas-v2
```

El `annotation.jsonl` original no se encuentra ahora en la ruta temporal usada antes. Cuando lo restaures localmente, comprueba su hash antes de congelar. El comando de congelación **no ejecuta inferencia** y fallará mientras falte una sola decisión o hash:

```bash
cd /home/renzo/Documents/articulo
PYTHONPATH=src .venv/bin/python scripts/revision_v2/freeze_references_v2.py \
  --approve \
  --candidates runs/revision-v2/referencias-revisadas-privadas-v1 \
  --decisions runs/revision-v2/referencias-revisadas-privadas-v1/decisiones.json \
  --schemas /RUTA/PRIVADA/annotation.jsonl \
  --output runs/revision-v2/referencias-congeladas-v1
```

`/RUTA/PRIVADA/annotation.jsonl` es un marcador que debes sustituir por la ruta real del archivo íntegro con el hash congelado en el manifiesto de selección. `referencias-revisadas-privadas-v1` debe contener tus copias editadas de los seis JSON; no edites `referencias-candidatas-privadas-v1`. El comando no crea una autorización de ejecución. La campaña continúa bloqueada hasta tu decisión posterior y un archivo de autorización separado.

Al revisar cada caso conmigo, puedes compartir únicamente la ficha privada del caso en la sesión y registrar tus decisiones en tu copia local. No adjuntes el paquete privado a un repositorio público.
