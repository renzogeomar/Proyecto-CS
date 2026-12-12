# Informe de recuperación de la fase 09

La rama local `recuperacion/fase081` parte de `d91dd55e73ab22ea76b454094fa24f125581c2ee`, punta de `revision-articulo-v2` en la copia y de `main` consultada en GitHub. El commit `6452b21e9936581537322c90de21200ac3032e3e` recupera el evaluador V2, los scripts, las configuraciones, las pruebas y los documentos de las entregas. Su procedencia por archivo está en [PROCEDENCIA_RECUPERACION.json](docs/fase09/PROCEDENCIA_RECUPERACION.json).

## Copias e historial

- Los cuatro ZIP de `Documents/recuperacion-articulo` pasaron CRC y las comprobaciones de rutas. Los nombres `articulo_283_29.zip` y `revision-v2_287_29.zip` se identificaron por su raíz, historial, manifiestos y contenido. Se validó también la CRC de la copia del entorno virtual y se omitió su extracción.
- `git fsck --full` terminó sin errores de integridad en la copia y en el repositorio de trabajo. La copia de artículo contiene las ramas `main`, `revision-articulo-v2`, `fase-0-base` y `fase-1-modelos`. Las ramas de fases 0 y 1 y las puntas de los dos bundles verificados ya son alcanzables desde la base. Las referencias auxiliares de sesiones y los objetos sueltos se conservan dentro del ZIP original. El commit de cuotas `a1722e9` es ancestro de `main`.
- Coincidieron los 68 SHA-256 de [RECUPERACION_SHA256.json](docs/fase09/RECUPERACION_SHA256.json). También coincide el hash del plan candidato de fase 08.1 señalado por ese manifiesto. El commit recuperado conserva los bytes de los 68 archivos. Para las rutas adicionales repetidas se eligió la entrega más reciente disponible de cada fase, según su numeración y la fase de procedencia, con prioridad final del manifiesto de 68 archivos.
- Las fases iniciales se conservan en Git, los bundles, los manuscritos y `articulo/runs`. La copia `revision-v2` contiene entregas de laboratorio, integración, pilotos, fases 05 a 07 y el diagnóstico 08.1. Se verificaron 5 hashes de ZIP de fase 05, 15 hashes de ZIP y 239 de miembros en los paquetes con manifiesto de fases 06 a 08.1, 16 hashes de salidas de los dos reanálisis y 15 hashes del diagnóstico 08.1. La validación identifica los cortes recuperados y deja abierta la posibilidad de trabajo posterior perdido.
- Los 68 intentos del corte histórico están íntegros. Coinciden los 408 hashes de sus archivos y los tres hashes de exclusión. Hay un `estado.json` adicional, puesto 21 de la repetición 2, fuera del corte. El commit del código original es `f6bba9deae2b36911f796329687e200912bf3325`.
- `cuotas-postgresql.patch` queda en custodia privada. Se obtuvo el resumen estructural para el inventario. La revisión de contenido y la decisión de aplicarlo quedan pendientes.

## Campaña V2 suspendida

El investigador reportó 13 puestos, con cuatro aceptados formalmente, siete rechazados y dos cancelados por seguridad. Esa cifra queda como antecedente comunicado y sin atribución por puesto. Entre las copias suministradas se recuperó el diagnóstico anterior del primer puesto externo, con un registro individual y sus acompañantes autenticados por el manifiesto. Ese resultado fue un rechazo formal por un atributo fuera del universo declarado y se obtuvo antes de activar el preflight y el monitor de seguridad. Su pertenencia al corte posterior de 13 es desconocida.

Los resúmenes originales de terminal del corte de 13 no aparecieron en las fuentes revisadas. Si se recuperan, pueden archivarse con su procedencia como evidencia secundaria. El corte de 13 sigue sin trazas individuales identificadas y la matriz original conserva sus 144 puestos.

Consulte los [manifiestos de origen](docs/fase09/SHA256_ARCHIVOS_ORIGEN.txt), [custodia](docs/fase09/SHA256_CUSTODIA.txt) y [entrega](docs/fase09/SHA256_ENTREGA.txt), y la [matriz de evidencias](MATRIZ_EVIDENCIAS_CONSOLIDADA.md).
