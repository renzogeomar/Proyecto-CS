# Ejemplo sintético V1: pedidos_tienda

**Solo ejemplo de llenado, no revisión experta ni referencia externa.**

Requisito: un pedido tiene ID, cliente y fecha; cada producto tiene ID, nombre y precio; el detalle identifica pedido y producto y guarda cantidad.

| Determinante | Dependiente | Justificación del requisito |
|---|---|---|
| `order_id` | `customer_id`, `order_date` | Un pedido corresponde a un cliente y fecha. |
| `customer_id` | `customer_name` | El ID identifica al cliente. |
| `product_id` | `product_name`, `unit_price` | El ID identifica al producto. |
| `order_id`, `product_id` | `quantity` | La cantidad pertenece al detalle. |

PK compuesta del detalle: (`order_id`, `product_id`). FK del detalle hacia pedido y producto. La cardinalidad exacta de pagos no aparece en este requisito y se deja sin anotar. Revisor 1: ejemplo; revisor 2: pendiente; adjudicación: pendiente.
