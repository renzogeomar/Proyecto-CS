# Comprobación del paquete independiente

La prueba del 30 de noviembre de 2026 extrajo el ZIP en una carpeta nueva bajo `output/verificacion_paquete/`. Se comprobó la integridad CRC de sus entradas y se ejecutó `make all` desde la carpeta extraída. La resolución de evidencias utilizó las copias incluidas en `supplementary/evidencias/`.

La reconstrucción completó la consolidación de 68 ejecuciones, el análisis descriptivo, las doce figuras, BibTeX, la compilación PDF y el verificador. El conjunto consolidado, el resumen estadístico, las macros y las tablas se cotejaron byte a byte con la edición entregada. El texto extraído de los dos PDF coincide. Ambos documentos tienen ocho páginas, veinte referencias citadas, tres figuras y cinco tablas en el cuerpo.

La verificación cotejó 408 hashes de evidencias y recalculó las auditorías formales de los 43 diseños aceptados. La suite del análisis aprobó sus nueve pruebas. Los resultados completos de la verificación se incluyen en [verificacion.json](../output/verificacion.json).

El entorno de prueba utilizó la instalación local de TeX Live, Python, Matplotlib, NumPy y Graphviz. TeX necesitó autorización para generar su formato temporal fuera del aislamiento de ejecución. La prueba compartió únicamente la caché de formatos TeX mediante `TEXMFVAR`. Los datos, las figuras y las fuentes del documento procedieron del paquete extraído.

La compatibilidad con Overleaf se preparó mediante `main.tex` en la raíz, las clases y el estilo BibTeX incluidos y las figuras PDF disponibles. La prueba de compilación se realizó localmente con pdfLaTeX.
