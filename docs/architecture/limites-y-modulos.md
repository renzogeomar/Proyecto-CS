# Límites de cálculo e integración de dominios

## Evidencia del restaurante

| Ejecución | Arquitectura | Resultado |
|---|---|---|
| `2cfe9561-ebbe-4b68-aa6f-3f36bc4357f2` | `single` | Diccionario truncado con `done_reason=length`, 574 tokens de entrada y 1536 de salida. La revisión actual clasifica esa respuesta como `ollama_output_limit`. |
| `3901f9e6-9fdd-461b-9eed-1fa107cd82c9` | `multi` | Tres respuestas completas del analista con `done_reason=stop`, 37, 39 y 39 atributos, y 1791, 1752 y 1752 tokens de salida. Con 8192 de contexto y 4096 de salida, las tres llegaron al control interno de síntesis. |

En multi, `analyst` es una llamada al modelo. `auditor` es la
validación determinista del pipeline. La traza histórica se detuvo
antes del diccionario y el codificador. El primer análisis expresa
cardinalidades para pagos y órdenes, pero su DF de pagos no incluye
`orden_id`. La DF de detalles tampoco determina `orden_id` ni
`platillo_id`. Son datos que deben aclararse y quedar representados
explícitamente antes de certificar un esquema. El control de tamaño
ocurre antes de esa comprobación global.
[Traza single](../../runs/prueba-restaurante/restaurante_detallado_error.json) y
[traza multi](../../runs/prueba-restaurante/restaurante_ampliado.json).

## Presupuesto del núcleo

`synthesize_3nf` aplica `MAX_CASE_ATTRIBUTES=30` antes de obtener la
cobertura canónica. Las operaciones exactas de proyección y claves
usan `MAX_TABLE_ATTRIBUTES=14`. Una síntesis de hasta 30 atributos
todavía puede producir una tabla que supere el segundo límite. El modo
single entrega relaciones propuestas a la auditoría y aplica el
límite por tabla. Los valores ya estaban en `9424f9c`. Acotan el
trabajo de la síntesis y de la auditoría interactiva. El historial
disponible carece de una calibración que justifique 30 como valor óptimo.

Sea `n` el número de atributos del dominio, `m` el total de DF con
un único atributo a la derecha y `L` la suma de longitudes de sus
determinantes. `C = O(n + m + L)` acota un cierre usando el índice
de apariciones. Sea `k` el ancho de una tabla, `t ≤ k` el número de
atributos de esa tabla que aparecen en determinantes, `o ≤ k` la
cantidad opcional para buscar claves y `p` la cantidad de claves candidatas.

| Operación | Trabajo de la implementación |
|---|---|
| Cierre | Una cola de atributos activa reglas indexadas cuando se satisface todo su determinante. Su coste es polinómico y el índice se reutiliza. |
| Cobertura canónica | Hasta `L` pruebas de reducción y `m` pruebas de redundancia. Cada reducción conserva la teoría y puede usar el mismo índice. La fase de redundancia reconstruye el índice al excluir cada regla de prueba. Incluye ordenación para resultados deterministas. |
| Claves candidatas | Se enumeran hasta `2^o` subconjuntos. Cada prueba de dominancia puede comparar hasta `p` claves de ancho `k`. En el peor caso tanto la búsqueda como la salida siguen siendo exponenciales. |
| Proyección | Se visitan hasta `2^t` subconjuntos y se unen los cierres de sus subconjuntos inmediatos. Por subconjunto se puede hacer un cierre global y se guarda un conjunto de hasta `k` atributos. La memoria de los cierres y de la base local se acota por `O(k · 2^t)` además del índice. |
| Síntesis | Agrupa la cobertura por determinante y compara pares de relaciones para descartar las contenidas. Hasta 14 atributos enumera claves del universo. Por encima de 14 encuentra una clave candidata por reducción codiciosa con hasta `n` cierres y audita las relaciones dentro de su límite. |
| Auditoría | Calcula una base proyectada por tabla y la reutiliza para claves, 3FN y preservación. Las pruebas de superclave usan el cierre global y se comparten para cada determinante. La preservación aplica cierres a la unión de las bases locales. |

La proyección emite cada DF con un determinante mínimo para su
atributo dependiente. Los atributos que no aparecen en ningún
determinante global no pueden aportar a nuevas consecuencias.
Si un atributo dependiente ya pertenece al cierre de un subconjunto
propio, la regla del subconjunto basta. El conjunto resultante
genera la misma proyección, incluidas las dependencias que pasan por
atributos externos. Para cada violación 3FN de un determinante no
mínimo existe una violación con un subconjunto determinante. Ese
subconjunto tampoco puede ser superclave, por monotonía del cierre.
Las pruebas cruzan la implementación con cierres y claves enumerados
exhaustivamente en universos pequeños.
[Síntesis 3FN de Bernstein](https://doi.org/10.1145/320493.320489) y
[complejidad de DF de Beeri y Bernstein](https://cris.huji.ac.il/en/publications/computational-problems-related-to-the-design-of-normal-form-relat/).

Un ciclo de 14 atributos produce 182 reglas con determinantes
mínimos frente a 114 674 DF no triviales en la enumeración anterior.
La optimización mantiene las cotas operativas. En cinco ejecuciones
locales por perfil, la mediana del ciclo de ocho atributos pasó
de 0,127736 s en `e7ebd43` a 0,000587 s. Con diez pasó de 3,651928 s
a 0,002802 s. Un perfil independiente del núcleo actual auditó el
ciclo de 14 en 0,071842 s de mediana. La cadena sintética de 30
se sintetizó y auditó en 0,002151 s de mediana. Son mediciones del
núcleo en casos sintéticos. El CSV incluye el SHA-256 de `core.py`
para identificar la revisión.

## Arquitectura modular propuesta

La aplicación actual detiene un caso fuera de límite, guarda el
análisis que lo provocó y pide reducir el alcance o aclarar las
relaciones. La integración modular queda pendiente de estas etapas.

1. Registrar entidades, atributos y DF con identificadores canónicos,
   procedencia textual y supuestos revisables. Mantener explícitos los
   roles de cada identificador, incluso cuando varias columnas referencien
   a la misma entidad.
2. Delimitar módulos por responsabilidades y DF, con propietarios de
   entidades e interfaces que declaren claves, cardinalidad, nulabilidad
   y referencias entre módulos. Pedir aclaraciones cuando la propiedad o
   dirección de una referencia sean ambiguas.
3. Normalizar cada módulo con el núcleo y conservar sus pruebas y
   correcciones. Resolver entidades compartidas y tipos incompatibles
   antes de consolidar una única definición.
4. Integrar PK y claves candidatas con respaldo formal. Resolver FK
   entre columnas de origen y claves del destino en orden explícito.
   Verificar tipos, obligatoriedad, unicidad y referencias compuestas.
   Mantener un registro de ciclos y decisiones sobre restricciones.
5. Construir la teoría global y proyectarla sobre **todas** las
   relaciones finales. Verificar cobertura de atributos, claves y 3FN
   respecto de esa teoría. Probar preservación con el cierre de cada DF
   global bajo la unión de las bases proyectadas. Una descomposición
   propuesta por módulos necesita además demostrar unión sin pérdida
   cuando represente una relación universal, mediante un método como
   el chase. Conservar una relación con clave candidata, por sí sola,
   es insuficiente como certificación general de una descomposición
   arbitraria.
6. Tras aprobar esas comprobaciones, compilar un DDL único y validarlo
   en una transacción revertida de PostgreSQL. Conservar decisiones
   manuales, procedencia, pendientes y fallos por módulo y para el
   esquema integrado.
   [Fundamentos de descomposición y dependencias](https://www.microsoft.com/en-us/research/wp-content/uploads/2020/12/Sophisticates-VLDB1978.pdf).

La regresión global usa `R1(a,b,c)` y `R2(b,d)`. Bajo las DF locales
`a → b,c` y `b → d` ambas pasan 3FN. Al agregar la DF intermodular
`d → c`, la proyección global sobre R1 induce `b → c`, que viola
3FN. La unión de proyecciones tampoco preserva `d → c`. La prueba
de restaurante de alcance acotado verifica las referencias de
detalle y pago y la ejecución del DDL. Su auditoría marca la
ausencia de una relación que contenga una clave global.

## Validación manual

Desde la raíz, con el entorno virtual activo y las bases de la
aplicación ya configuradas:

```bash
source .venv/bin/activate
export PYTHONPATH="$PWD/src"
python scripts/benchmark_core.py --repetitions 5

export TEST_QUOTA_DATABASE_URL=postgresql:///modelador_quota_test
python -m pytest -q tests/test_core_limits.py tests/test_restaurant_limit.py tests/test_ollama_recovery.py
```

Para reproducir las dos condiciones con Ollama, ejecuta las llamadas
de forma secuencial. Se extraen únicamente los requisitos de las
evidencias. Cada ejecución escribe en un directorio dedicado a la
revisión actual.

```bash
mkdir -p runs/prueba-restaurante-post-limites
salida=$(mktemp -d runs/prueba-restaurante-post-limites/run.XXXXXX)
git rev-parse HEAD > "$salida/commit.txt"
python -c 'import json,sys; from pathlib import Path; f=Path("runs/prueba-restaurante/restaurante_ampliado.json"); Path(sys.argv[1]).write_text(json.loads(f.read_text())["result"]["requirements"], encoding="utf-8")' "$salida/requisitos.txt"
export OLLAMA_TEMPERATURE=0 OLLAMA_SEED=42 OLLAMA_THINK=false OLLAMA_JSON_RETRIES=0
unset OLLAMA_TOP_P OLLAMA_DEEPSEEK_PROFILE OLLAMA_RETRY_NUM_PREDICT

OLLAMA_CONTEXT_LENGTH=4096 OLLAMA_NUM_PREDICT=1536 \
  python -m modelador --provider ollama --model qwen3.5:4b design "$salida/requisitos.txt" \
  --mode single --timeout 240 --postgres-dsn modelador_lab --output "$salida" || test "$?" -eq 1

OLLAMA_CONTEXT_LENGTH=8192 OLLAMA_NUM_PREDICT=4096 \
  python -m modelador --provider ollama --model qwen3.5:4b design "$salida/requisitos.txt" \
  --mode multi --timeout 240 --postgres-dsn modelador_lab --output "$salida" || test "$?" -eq 1

python -c 'import json,sys; from pathlib import Path; rows=[json.loads(p.read_text()) for p in sorted(Path(sys.argv[1]).glob("design_*.json"))]; print(json.dumps([{k:r.get(k) for k in ("mode","error_code","error_details","status")} | {"attempts":[{k:t.get(k) for k in ("agent","attempt","error_code","will_retry","usage")} for t in r["trace"]]} for r in rows], ensure_ascii=False, indent=2))' "$salida"
```

Si la salida single alcanza el presupuesto y queda incompleta, el código
esperado es `ollama_output_limit`. Si el analista vuelve a declarar
más de 30 atributos, el código esperado es `case_attribute_limit`
con un intento del analista y un registro del auditor.
