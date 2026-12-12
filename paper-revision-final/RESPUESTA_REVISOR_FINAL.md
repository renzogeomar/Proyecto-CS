# Respuesta al ingeniero Antonio Arroyo Paz

Agradecemos la revisión mayor. La revisión utiliza el archivo experimental existente y precisa el alcance de cada resultado. Las páginas indicadas corresponden al PDF final.

## B-C1 · Parcial

> Con temperatura 0, semilla 42 y los mismos hashes, la salida del modelo es (prácticamente) determinista. El estado cold/warm solo cambia la residencia en memoria, no el texto generado: por eso todas las celdas de la Fig. 2 son 2/2 o 0/2. La "segunda repetición" con la misma semilla reproduce por construcción (las 20 coincidencias no son evidencia de estabilidad). En consecuencia, "12/12" equivale a 6 diseños distintos por configuración, 24 en total, y la diferencia Single/Multi descansa en un único caso (pedidos). A esto se suma que el manuscrito se presenta con 68 de 144 ejecuciones.
>
> Reportar los éxitos sobre diseños distintos (configuración × caso × modo), tratar cold/warm solo para latencia, y sustituir la repetición con la misma semilla por varias semillas (o temperatura > 0) para medir la variabilidad real. Completar la campaña antes de enviar.

Contamos 24 combinaciones históricas y reservamos sus parejas térmicas para latencia. El segundo estudio introduce dos semillas a temperatura 0,3.

**Ubicación y evidencia.** VI–VIII, pp. 4–8; IX-C y X, p. 9. Reanálisis V2, tabla IV y figura 5.

**Alcance pendiente.** La matriz histórica quedó incompleta. En el protocolo externo V2 suspendido, tres adjuntos de terminal y dos transcripciones documentan 13 puestos únicos (4 aceptados, 7 rechazados y 2 cancelados). El primer diagnóstico previo es una ejecución separada.

## B-M1 · Parcial

> Tres casos sintéticos (7, 8 y 11 atributos) cuyos textos "nombran atributos y expresan reglas de determinación de manera explícita": la extracción de DF se reduce casi a transcribir. Text2Schema [2] publica un conjunto de requisitos emparejados con esquemas que permitiría una evaluación con más casos y requisitos menos explícitos.
>
> Usar el conjunto de Text2Schema (o un subconjunto) y añadir casos con DF implícitas o ambiguas.

Incorporamos seis casos externos, los filtros de selección y la autoridad de las DF proyectadas.

**Ubicación y evidencia.** V-B y VIII-E, pp. 3 y 7–8. Manifiesto RSchema de pares y tablas XI–XII.

**Alcance pendiente.** Los seis requisitos constituyen una muestra filtrada. Falta adjudicación por especialistas independientes.

## B-M2 · Parcial

> Las 17 ejecuciones agotan exactamente 1536 tokens de salida en razonamiento (pese a think = false, que el modelo no respeta). La conclusión "0/12" mide que el presupuesto elegido es insuficiente para un modelo de razonamiento, no su capacidad para diseñar esquemas. RQ4 compara un presupuesto inadecuado con un truco de plantilla.
>
> Añadir una condición DeepSeek estándar con presupuesto amplio (p. ej., 8192 tokens y contexto mayor) para separar capacidad de presupuesto, y reportar cuántos tokens necesita realmente.

Separamos el truncamiento de la propuesta que llegó a validación con presupuesto ampliado. Identificamos los cambios simultáneos de plantilla, prefijo y endpoint.

**Ubicación y evidencia.** VII-D y IX-A, pp. 5–6 y 8–9 (tabla XIII). Cuatro JSON Single del piloto de 1800 s: estándar utilizó 1536 y 5218 tokens, raw-prefill 598 y 598. En Multi se conservan cancelaciones y una ejecución estándar aceptada.

**Alcance pendiente.** Los presupuestos ensayados y el caso piloto limitan cualquier generalización sobre capacidad.

## B-M3 · Atendida para los estudios disponibles

> En Multi el modelo solo extrae atributos y DF; las tablas las construye la síntesis de Bernstein. La mejora de Multi en pedidos es, por diseño, la mejora de delegar la descomposición a un algoritmo correcto, lo cual era esperable. El propio texto lo reconoce y propone fijar las DF.
>
> Añadir las líneas base: (a) síntesis determinista desde las DF de referencia (cota superior) y (b) precisión y cobertura de la extracción de DF de cada modelo por separado. Así se aísla la contribución del LLM.

Distinguimos la línea base con DF de referencia del cotejo retrospectivo emparejado de propuestas con las mismas DF inferidas.

**Ubicación y evidencia.** VII-E y VIII-B, pp. 6–8. baseline_referencia.json y figura 4, recalculada con ablation.evaluate.

**Alcance pendiente.** La comparación condiciona a las doce propuestas recuperables.

## B-M4 · Atendida para referencias puntuables

> El éxito integral exige P = C = 1 por coincidencia literal, lo que penaliza conjuntos de DF lógicamente equivalentes (el caso Qwen 9B sustituye dos DF por una compuesta: puede o no ser equivalente). El sistema ya calcula cierres y coberturas mínimas, así que podría comparar F⁺.
>
> Evaluar la equivalencia por cierres (H⁺ = F*⁺) y reportar ambas métricas.

Definimos implicación en ambos sentidos y reportamos equivalencia y cotejo literal. Explicamos la pérdida de implicación en pedidos.

**Ubicación y evidencia.** VI, VII-E y VIII-C, pp. 4, 6–7. Cierres del reanálisis V2, tablas X y XI.

**Alcance pendiente.** Las DF derivadas de claves externas son una referencia parcial.

## B-M5 · Parcial

> El compilador deriva FK por coincidencia con la PK destino, pero el éxito integral no puntúa la lista de FK esperadas. En un esquema relacional, las FK son la mitad del diseño (cardinalidades y relaciones); un esquema en 3FN con FK incorrectas no es usable.
>
> Añadir la precisión y cobertura de FK respecto a la referencia.

Evaluamos las FK por extremos y correspondencia de columnas. Describimos roles y alineación por firma estructural única.

**Ubicación y evidencia.** VI, VIII-C y VIII-G, pp. 4, 7–8. Tablas X y XI y código revision_metrics.py.

**Alcance pendiente.** Pueden existir estructuras alternativas correctas sin una correspondencia nominal verificable.

## B-M6 · Parcial

> El aporte frente a Text2Schema no se cuantifica ni se discute: ¿qué gana la auditoría formal sobre la inspección con agentes de SchemaAgent? Tampoco se compara con el diseño manual (TOAD pendiente).
>
> Una comparación, aunque sea sobre pocos casos, con Text2Schema o con un diseño experto.

Precisamos el aporte de la auditoría y presentamos por separado el agregado congelado de SchemaAgent y el reintento con dos JSON auditables.

**Ubicación y evidencia.** III, VIII-G y X, pp. 2, 8–9. Tabla I, auditoría de fase 09 y figura 4.

**Alcance pendiente.** Sin esquemas puntuables de SchemaAgent y sin evaluación experta independiente, queda abierta la comparación de calidad.

## B-m1 · Parcial

> CPU, RAM y GPU se miden para todo el equipo, con procesos ajenos y caché del sistema; la atribución a cada modelo no es posible (se reconoce).
>
> Medir por proceso (psutil sobre el PID de Ollama; nvidia-smi --query-compute-apps).

Conservamos los máximos globales históricos. En pares utilizamos el desglose por proceso para auditar las exclusiones y sus reemplazos.

**Ubicación y evidencia.** VII-C y VIII-F, pp. 5–6 y 7–8. Tabla VII, nota de limpieza y 495 muestras de los tres reemplazos.

**Alcance pendiente.** Los intentos excluidos no aparecen en el respaldo y los máximos históricos siguen siendo globales.

## B-m2 · Atendida en los casos internos

> PostgreSQL acepta el DDL, pero no se prueba con datos que las restricciones (UNIQUE, FK) se comporten según las reglas del dominio.
>
> Insertar instancias válidas e inválidas por caso y comprobar que se aceptan o rechazan como se espera.

Separamos operaciones, diseños y hashes. Documentamos el conflicto PK/FK en los fixtures iniciales, los SQLSTATE y el rollback.

**Ubicación y evidencia.** VIII-D y IX-B, pp. 7 y 9. 20/22 iniciales, 22/22 corregidas, 16/16 raw y 75/75 complementarias.

**Alcance pendiente.** La cobertura de restricciones depende de las declaraciones efectivas de cada DDL.

## A1 · Atendida

> El resumen y la introducción están cargados de detalle operativo (raw-prefill, presupuesto, "éxitos integrales", repeticiones parciales) y no explican primero por qué importa el problema ni qué aporta el trabajo frente a Text2Schema. La introducción abre con una anécdota de los resultados antes de plantear el problema.
>
> Primer párrafo: problema y brecha; segundo: aporte (auditoría formal + ejecución local); dejar los detalles de configuración para §V.

Reescribimos el resumen desde el problema y presentamos la brecha y el aporte antes de describir configuraciones.

**Ubicación y evidencia.** Resumen e I, p. 1. Resumen, introducción y tabla I.

**Alcance pendiente.** Las conclusiones se limitan a los estudios recuperados.

## A2 · Atendida

> Estilo telegráfico: frases muy cortas encadenadas sin conectores ni justificación ("El orden de ejecución rota… La interrupción manual… se excluyó. Tampoco se incluyeron diagnósticos…"). Términos propios sin definir o definidos tarde ("criterio histórico de referencia", "éxito estructural", "cotejo adicional", "puesto 21"). La densidad dificulta seguir el diseño.
>
> Agrupar en párrafos con una idea y su porqué; un glosario breve o una tabla de criterios (G, E, D, I) con su definición.

Definimos criterios y unidades, con fórmulas y distinción entre intento, diseño, combinación y pareja.

**Ubicación y evidencia.** II y VI, pp. 1–2 y 4. Tabla III y definiciones de cierres.

**Alcance pendiente.** Coexisten dos criterios integrales históricos, identificados por protocolo.

## A3 · Atendida

> "La comparación manual con TOAD sigue pendiente": TOAD no se menciona en ninguna otra parte, ni se cita.
>
> Definir y citar, o eliminar.

Retiramos la comparación pendiente con TOAD. El contraste se apoya en el método de síntesis y en los estudios observados.

**Ubicación y evidencia.** III y X, pp. 2 y 9. Tabla I y discusión comparativa.

**Alcance pendiente.** La comparación frente a un especialista sigue pendiente.

## Formato IEEE y referencias

Adoptamos A4, dos columnas, un resumen y leyendas «Fig.». Las tablas llevan el título encima. Las fuentes bibliográficas sustentan la síntesis, el chase, el modelado conceptual, la generación restringida y los contratos técnicos. La sección III ubica los trabajos próximos por su nivel de análisis. Las referencias numeradas aparecen en la p. 10, con columnas equilibradas.
