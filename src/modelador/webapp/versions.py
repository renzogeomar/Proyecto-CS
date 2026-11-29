"""Reconstrucción determinista y exportación de versiones guardadas."""

from ..agents import name_tables, validate_dictionary
from ..core import audit_model, parse_fds, require_synthesis_audit, synthesize_3nf
from ..export import export_design
from ..sql import compile_ddl


def regenerate(previous, dependencies):
    analysis = previous["analysis"]
    attributes = analysis["attributes"]
    referenced = {name for fd in dependencies for side in ("determinant", "dependent") for name in fd[side]}
    added = sorted(referenced - set(attributes))
    attributes = [*attributes, *added]
    fds = parse_fds(dependencies, attributes)
    entities = [{"name": table["name"], "attributes": table["columns"]} for table in previous["tables"]]
    tables = name_tables(synthesize_3nf(attributes, fds), entities)
    dictionary = validate_dictionary({"columns": [
        *previous["dictionary"],
        *({"name": name, "type": "TEXT", "nullable": True, "description": "Atributo agregado manualmente"} for name in added),
    ]}, attributes)
    before = {table["name"]: table for table in previous["tables"]}
    after = {table["name"]: table for table in tables}
    audit = audit_model(attributes, dependencies, tables)
    require_synthesis_audit(audit)
    return {
        "analysis": {**analysis, "attributes": attributes, "functional_dependencies": dependencies},
        "tables": tables,
        "dictionary": dictionary,
        "audit": audit,
        **compile_ddl(tables, dictionary, audit=audit, relationships=analysis.get("relationships", ())),
        "coder_status": "not_applicable",
        "manual_edit": {
            "attributes_with_default_type": added,
            "tables_added": sorted(after.keys() - before.keys()),
            "tables_removed": sorted(before.keys() - after.keys()),
            "tables_changed": sorted(name for name in before.keys() & after.keys() if before[name] != after[name]),
        },
    }


export_version = export_design
