# Reanálisis V2 del corte histórico

Generado: 2026-12-06T02:11:10.370869+00:00
Evaluador: 2.0.0. Commit V1: f6bba9deae2b36911f796329687e200912bf3325.

Integridad: 68 ID, 408 hashes, 48+20 ejecuciones y 43 éxitos V1.
DF recuperables: 51; sin JSON final: 17; DDL compilado según V1: 43.
R1: 24 celdas de calidad, 16 éxitos, 24 parejas concordantes. Tres casos, no 24 dominios.
R2: 20/20 coincidencias con el puesto de R1.

## Calidad R1 por configuración

| Configuración | Celdas | Éxitos integrales V1 |
|---|---:|---:|
| deepseek-estandar | 6 | 0 |
| deepseek-raw | 6 | 5 |
| qwen4b | 6 | 6 |
| qwen9b | 6 | 5 |

## DF, FK y ablación

DF: 47/51 equivalentes; 4 no equivalentes.
FK: 43/43 coincidencias exactas entre los diseños aceptados; estados: {"evaluable": 43, "prediction_absent": 25}.
Single: 24/32 parejas recuperables; 3FN local original 20/24, síntesis 24/24.
La baseline desde DF de referencia obtuvo:

- matricula_universitaria: 4 tablas, 3 FK, 3FN=True, chase=True; DDL no compilado sin tipos verificados.
- pedidos_tienda: 4 tablas, 3 FK, 3FN=True, chase=True; DDL no compilado sin tipos verificados.
- citas_clinica: 5 tablas, 4 FK, 3FN=True, chase=True; DDL no compilado sin tipos verificados.

Qwen 9B, pedidos Single: equivalencia lógica False; precisión por implicación 1.0, cobertura 0.6666666666666666. Clausura de order_id: referencia ["customer_id", "customer_name", "order_date", "order_id"]; inferida ["order_id"].

## Límites

La equivalencia de DF es relativa al universo y la referencia históricos. Las tasas de implicación dependen de la cubierta de reglas.
Las FK históricas se alinean por PK única; propuestas sin alineación inequívoca quedan pendientes.
La síntesis retrospectiva utiliza DF ya extraídas y no constituye ablación prospectiva controlada.
No se realizaron nuevas inferencias, inserciones SQL ni monitorización por PID.

Estados FK: {"evaluable": 43, "prediction_absent": 25}.
Estados ablación: {"evaluable": 24, "not_evaluable": 8}.
