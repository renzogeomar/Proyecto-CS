"""Reconstrucción determinista y exportación de versiones guardadas."""

import csv
import json
from html import escape
from io import StringIO

from ..agents import name_tables, validate_dictionary
from ..core import audit_model, parse_fds, synthesize_3nf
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


def export_version(result, kind):
    artifact = result["artifact"]
    if kind == "json":
        return json.dumps(result, ensure_ascii=False, indent=2, default=str), "application/json"
    if kind == "ddl":
        return artifact["ddl"], "text/plain"

    headers = ["Atributo", "Tipo", "Admite nulos", "Descripción"]
    rows = [
        [item["name"], item["type"], "Sí" if item["nullable"] else "No", item["description"]]
        for item in artifact["dictionary"]
    ]
    if kind == "dictionary.csv":
        output = StringIO(newline="")
        csv.writer(output).writerows([headers, *rows])
        return output.getvalue(), "text/csv"
    lines = [headers, ["---"] * len(headers), *rows]
    table = "\n".join(
        "| " + " | ".join(escape(" ".join(cell.splitlines())).replace("|", "&#124;") for cell in row) + " |"
        for row in lines
    )
    return table + "\n", "text/markdown"
