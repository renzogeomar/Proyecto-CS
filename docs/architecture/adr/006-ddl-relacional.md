# ADR 006. Identificadores y restricciones del DDL relacional

**Estado** Aceptado

El compilador conserva los nombres `snake_case` y los entrecomilla en todas
las posiciones de identificador. Valida un máximo de 63 caracteres ASCII,
rechaza los nombres de columnas de sistema y admite únicamente los ocho
tipos del catálogo. Las descripciones del diccionario se exportan por
separado. Con esta decisión `order`, `user` y `group` siguen siendo nombres de
dominio y PostgreSQL los interpreta como identificadores.
[Vocabulario SQL](https://www.postgresql.org/docs/current/sql-syntax-lexical.html)
y [columnas de sistema](https://www.postgresql.org/docs/current/ddl-system-columns.html).

Una referencia requiere la clave primaria completa de otra tabla en las
columnas de origen, con una clave primaria de origen distinta. El compilador
registra el origen de cada FK. Las cardinalidades que el analista puede
inferir de los requisitos sirven para emitir avisos de discrepancia. Un
ciclo también produce un aviso. Las tablas se crean antes de vincularlas
con `ALTER TABLE`. Las eliminaciones tienen política `ON DELETE RESTRICT`.

Las claves candidatas alternativas se declaran `UNIQUE` y `NOT NULL`. Una
referencia recibe un índice cuando sus columnas no son prefijo de un índice
de clave primaria o alternativa de la tabla que referencia. Los índices y
restricciones con nombres automáticos quedan a cargo de PostgreSQL.
[Restricciones e índices](https://www.postgresql.org/docs/current/ddl-constraints.html).

El auditor comprueba cobertura de atributos y preservación de dependencias
declaradas. En modo single, un fallo de cobertura conserva la respuesta y la
auditoría en la traza. El comparador experimental puede detectar omisiones
adicionales mediante los casos de referencia. El generador recibe los
requisitos del diseño y las salidas de sus propios agentes.

La exportación ER usa alias de entidad para conservar los nombres de tablas
y representa las PK y FK del artefacto. Para versiones antiguas deriva las
referencias desde las tablas guardadas al exportar. La prueba de matrícula
comprueba el subconjunto emitido de la gramática `erDiagram` y contrasta
todas las relaciones con las FK compiladas.
[Sintaxis de Mermaid ER](https://mermaid.js.org/syntax/entityRelationshipDiagram.html).
