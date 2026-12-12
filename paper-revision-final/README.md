# Artículo final del Modelador 3FN

Abra articulo_ieee_final.pdf. La respuesta y las matrices identifican observaciones del revisor, páginas, fuentes y límites de la evidencia.

Desde este directorio, ejecute «make» con Tectonic para compilar las fuentes suministradas. También puede ejecutar pdflatex main, bibtex main y dos pasadas adicionales de pdflatex con una instalación de TeX Live que incluya babel español. Las fuentes IEEEtran se incluyen para reproducir el formato.

«make figuras» regenera cuatro gráficos vectoriales, las tablas de resultados externos y los recuentos a partir de generated/indicadores.json. Requiere Python con matplotlib y numpy. La compilación por sí sola usa los gráficos entregados. Las figuras de arquitectura y del archivo histórico se preservan de paper-cinco-modelos/figures y paper/figures en la integración c8d3609. Las tablas históricas y las de extracción, latencia y resultados del piloto proceden de los archivos generados en esos mismos manuscritos.

Para volver a extraer los indicadores desde la copia privada, ejecute «python scripts/auditar.py /ruta/al/repositorio /ruta/a/.revision» en un entorno con las dependencias del Modelador. Para el corte histórico, use scripts/revision_v2/reanalyze.py con PYTHONPATH=src, --root apuntando a un clon de prueba con los archivos recuperados y --output apuntando a un directorio nuevo bajo runs/revision-v2. Ambos procedimientos procesan resultados ya registrados.

La revisión 10.1 incorpora CONFIGURACIONES_SUPLEMENTARIAS.md. La tabla XIII y el corte secundario de trece puestos se documentan en la matriz de trazabilidad.
