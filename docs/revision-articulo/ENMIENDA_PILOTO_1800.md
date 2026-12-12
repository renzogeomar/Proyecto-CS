# Propuesta de enmienda del piloto DeepSeek

**Estado:** preparada, pendiente de decisión del investigador. Los puestos estándar de 1536 y 8192 del plan anterior permanecen como evidencia independiente y no se reetiquetan.

Motivo: 1536 tokens agotaron la salida en 247.756 s sin JSON. El puesto de 8192 agotó 600 s y emitió solo una respuesta parcial al final. La extrapolación lineal desde 1536 sugiere alrededor de 912 s para 8192 tokens de generación, con incertidumbre por carga y velocidad variable.

Cambio propuesto: nuevo plan de cuatro puestos (estándar/raw-prefill × 1536/8192), contexto 16384, T=0.2, `top_p=0.9`, semilla 42 y Single constantes; `timeout_seconds=1800` por consulta y límite global de diseño 3600 s. El código acepta `--timeout 1800` solo al crear **un plan nuevo**. No hay inferencia ni aprobación de factibilidad de memoria en esta enmienda.

Para interpretar el efecto del presupuesto, ejecutar los cuatro puestos de la serie en un directorio nuevo bajo el mismo timeout, una vez aprobado. Si 16k produce OOM o swap excesivo, detener la serie y redactar otra enmienda antes de cambiar contexto. El tratamiento 8192/1800 no se compara causalmente con 1536/600 como si el timeout fuese idéntico.
