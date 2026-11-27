"""Exportaciones de artefactos y diseños versionados."""

import csv
import json
from collections import defaultdict
from html import escape
from io import StringIO

from .sql import derive_foreign_keys, quote_identifier


def mermaid_er(artifact):
    tables = artifact["tables"]
    references = artifact.get("foreign_keys")
    if references is None:
        references = derive_foreign_keys(tables)
    foreign_columns = defaultdict(set)
    for fk in references:
        foreign_columns[fk["source_table"]].update(fk["columns"])

    entities = {table["name"]: f"entity_{index}" for index, table in enumerate(tables, 1)}
    primary = {table["name"]: set(table["primary_key"]) for table in tables}
    keys = {name: [key] for name, key in primary.items()}
    for check in artifact.get("audit", {}).get("tables", []):
        keys[check["table"]].extend(map(set, check["candidate_keys"]))
    catalog = {column["name"]: column for column in artifact["dictionary"]}
    types = (artifact.get("coder") or {}).get("column_types", {})
    lines = ["erDiagram"]
    for table in tables:
        name = table["name"]
        lines.append(f"    {entities[name]}[{quote_identifier(name)}] {{")
        for column in table["columns"]:
            markers = [
                marker for marker, columns in (("PK", primary[name]), ("FK", foreign_columns[name]))
                if column in columns
            ]
            if markers:
                label = " " + ", ".join(markers)
            else:
                label = ""
            lines.append(f"        {types.get(column, catalog[column]['type'])} {column}{label}")
        lines.append("    }")
    for fk in references:
        source, target = fk["source_table"], fk["target_table"]
        columns = set(fk["columns"])
        required = set().union(*keys[source])
        optional = any(column not in required and catalog[column]["nullable"] for column in columns)
        parent = "|o" if optional else "||"
        child = "o|" if any(key <= columns for key in keys[source]) else "o{"
        line = "--" if columns <= primary[source] else ".."
        label = ", ".join(fk["columns"])
        lines.append(f'    {entities[target]} {parent}{line}{child} {entities[source]} : "{label}"')
    return "\n".join(lines) + "\n"


def export_design(result, kind):
    artifact = result["artifact"]
    if kind == "json":
        return json.dumps(result, ensure_ascii=False, indent=2, default=str), "application/json"
    if kind == "ddl":
        return artifact["ddl"], "text/plain"
    if kind == "er":
        return mermaid_er(artifact), "text/plain"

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
