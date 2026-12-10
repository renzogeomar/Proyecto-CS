"""Generación determinista de DDL PostgreSQL."""

from collections import defaultdict

from .core import IDENT, ModelError, audited_candidate_keys, names

ALLOWED_TYPES = {"TEXT", "INTEGER", "BIGINT", "NUMERIC", "BOOLEAN", "DATE", "TIMESTAMP", "UUID"}
MAX_IDENTIFIER_LENGTH = 63
SYSTEM_COLUMNS = {"tableoid", "xmin", "cmin", "xmax", "cmax", "ctid"}


def quote_identifier(name):
    if not isinstance(name, str) or len(name) > MAX_IDENTIFIER_LENGTH or not IDENT.fullmatch(name):
        raise ModelError(f"Identificador PostgreSQL inválido: {name!r}")
    return f'"{name}"'


def _column_list(columns):
    return ", ".join(map(quote_identifier, columns))


def derive_foreign_keys(tables):
    for table in tables:
        quote_identifier(table["name"])
    names(table["name"] for table in tables)
    for table in tables:
        columns, key = names(table["columns"]), names(table["primary_key"])
        if not set(key) <= set(columns):
            raise ModelError(f"Clave primaria inválida en {table['name']}")
    references = []
    for source in tables:
        for target in tables:
            key = target["primary_key"]
            if (source is target or set(key) == set(source["primary_key"])
                    or not set(key) <= set(source["columns"])):
                continue
            references.append({
                "source_table": source["name"], "target_table": target["name"],
                "columns": list(key), "referenced_columns": list(key), "fk_origin": "complete_target_primary_key",
            })
    return references


def declared_foreign_keys(tables, references):
    """Verifica los extremos y conserva el orden de cada par de columnas."""
    by_name = {table["name"]: table for table in tables}
    validated = []
    seen = set()
    for fk in references:
        source = by_name.get(fk["source_table"])
        target = by_name.get(fk["target_table"])
        local = names(fk["columns"])
        remote = names(fk["referenced_columns"])
        if (source is None or target is None or not local or len(local) != len(remote)
                or not set(local) <= set(source["columns"]) or set(remote) != set(target["primary_key"])):
            raise ModelError(f"Clave foránea declarada no coincide con las columnas o la PK de destino: {fk}")
        identity = (source["name"], target["name"], tuple(sorted(zip(local, remote))))
        if identity in seen:
            raise ModelError(f"Clave foránea declarada repetida: {fk}")
        seen.add(identity)
        validated.append({**fk, "columns": local, "referenced_columns": remote, "fk_origin": "explicit_mapping"})
    return validated


def _reference_cycles(references):
    graph = defaultdict(set)
    for fk in references:
        graph[fk["source_table"]].add(fk["target_table"])

    def reachable(start):
        visited, pending = set(), [start]
        while pending:
            node = pending.pop()
            if node not in visited:
                visited.add(node)
                pending.extend(graph.get(node, ()))
        return visited

    cycles, processed = [], set()
    for node in sorted(graph):
        if node in processed:
            continue
        component = sorted(other for other in reachable(node) if node in reachable(other))
        if len(component) > 1:
            cycles.append(component)
        processed.update(component)
    return cycles


def _relationship_warnings(references, relationships, primary_keys, alternate_keys):
    edges = {
        (fk["source_table"], fk["target_table"])
        for fk in references
        if not any(set(key) <= set(fk["columns"])
                   for key in [primary_keys[fk["source_table"]], *alternate_keys[fk["source_table"]]])
    }
    warnings = []
    for relation in relationships:
        left, right = relation["from_entity"], relation["to_entity"]
        cardinality = relation["cardinality"]
        if cardinality == "1:N":
            matches = (right, left) in edges
        else:
            matches = any(target == left and (source, right) in edges for source, target in edges)
        if not matches:
            warnings.append(f"Cardinalidad inferida {left} → {right} ({cardinality}) sin respaldo en las FK derivadas")
    return warnings


def compile_ddl(tables, dictionary, coder=None, *, audit=None, relationships=(), foreign_keys=None):
    catalog = {c["name"]: c for c in dictionary}
    names(c["name"] for c in dictionary)
    proposals = (coder or {}).get("column_types", {})
    for name, value in proposals.items():
        if name not in catalog or value not in ALLOWED_TYPES:
            raise ModelError(f"Tipo propuesto no permitido: {name}={value}")
    for name, column in catalog.items():
        quote_identifier(name)
        if name in SYSTEM_COLUMNS:
            raise ModelError(f"Nombre de columna reservado por PostgreSQL: {name}")
        if column["type"] not in ALLOWED_TYPES:
            raise ModelError(f"Tipo de diccionario no permitido: {name}={column['type']}")

    candidate_keys = audited_candidate_keys(tables, audit) if audit is not None else {}
    references = (derive_foreign_keys(tables) if foreign_keys is None
                  else declared_foreign_keys(tables, foreign_keys))
    cycles = _reference_cycles(references)
    warnings = [f"Ciclo de claves foráneas entre: {', '.join(cycle)}" for cycle in cycles]

    statements = []
    primary_keys = {}
    alternate_keys = {}
    for table in tables:
        table_name = table["name"]
        quoted_table = quote_identifier(table_name)
        primary = table["primary_key"]
        primary_keys[table_name] = primary
        alternatives = [key for key in candidate_keys.get(table_name, ()) if set(key) != set(primary)]
        alternate_keys[table_name] = alternatives
        required_columns = set(primary).union(*alternatives)
        definitions = []
        for name in table["columns"]:
            if name not in catalog:
                raise ModelError(f"Columna sin diccionario en {table_name}: {name}")
            sql_type = proposals.get(name, catalog[name]["type"])
            required = name in required_columns or not catalog[name]["nullable"]
            definitions.append(f"    {quote_identifier(name)} {sql_type}{' NOT NULL' if required else ''}")
        definitions.append(f"    PRIMARY KEY ({_column_list(primary)})")
        definitions.extend(f"    UNIQUE ({_column_list(key)})" for key in alternatives)
        statements.append(f"CREATE TABLE {quoted_table} (\n" + ",\n".join(definitions) + "\n);")

    indexed = set()
    for fk in references:
        source = fk["source_table"]
        table = quote_identifier(source)
        target = quote_identifier(fk["target_table"])
        columns = fk["columns"]
        local, remote = _column_list(columns), _column_list(fk["referenced_columns"])
        statements.append(f"ALTER TABLE {table} ADD FOREIGN KEY ({local}) REFERENCES {target} ({remote}) ON DELETE RESTRICT;")
        index = (source, tuple(columns))
        ordered_keys = [primary_keys[source], *alternate_keys[source]]
        if index not in indexed and all(key[:len(columns)] != columns for key in ordered_keys):
            statements.append(f"CREATE INDEX ON {table} ({local});")
            indexed.add(index)
    warnings.extend(_relationship_warnings(references, relationships, primary_keys, alternate_keys))
    return {"ddl": "\n\n".join(statements) + "\n", "foreign_keys": references,
            "foreign_key_cycles": cycles, "ddl_warnings": warnings}


def render_ddl(tables, dictionary, coder=None):
    return compile_ddl(tables, dictionary, coder)["ddl"]
