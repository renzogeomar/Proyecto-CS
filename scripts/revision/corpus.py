"""Importa los requisitos y conserva la procedencia de RSchema."""
import argparse
import hashlib
import json
import re
import subprocess
import unicodedata
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def identifier(value):
    value = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "_", value.casefold()).strip("_")


def load_jsonl(file):
    rows = [json.loads(line) for line in file.read_text().splitlines() if line.strip()]
    by_id = {row["id"]: row for row in rows}
    if len(rows) != len(by_id):
        raise ValueError(f"Identificadores duplicados en {file}")
    return by_id


def reference(schema):
    tables = []
    fks = []
    issues = []
    for name, table in schema.items():
        if not isinstance(table, dict):
            issues.append(f"tabla ilegible: {name}")
            continue
        columns = table.get("Attributes", [])
        primary = table.get("Primary key", [])
        if not isinstance(columns, list) or not isinstance(primary, list):
            issues.append(f"columnas o PK ilegibles: {name}")
            continue
        table_name = identifier(name)
        columns = [identifier(c) for c in columns]
        key = [identifier(c) for c in primary]
        if not columns or not key or not set(key) <= set(columns):
            issues.append(f"PK ausente o inconsistente: {name}")
        if len(set(columns)) != len(columns) or not all(columns):
            issues.append(f"nombres de columna ambiguos: {name}")
        tables.append({"name": table_name, "columns": columns, "primary_key": key})
        raw_fks = table.get("Foreign key", {})
        if not isinstance(raw_fks, dict):
            issues.append(f"FK ilegibles: {name}")
            continue
        for local, targets in raw_fks.items():
            if not isinstance(targets, dict):
                issues.append(f"FK ilegible: {name}.{local}")
                continue
            for target, remote in targets.items():
                if isinstance(remote, str):
                    remote = [remote]
                if not isinstance(remote, list) or not remote or any(not isinstance(item, str) for item in remote):
                    issues.append(f"FK ilegible: {name}.{local}")
                    continue
                local_columns = local.split(",") if len(remote) > 1 else [local]
                if len(local_columns) != len(remote):
                    issues.append(f"FK con distinta aridad: {name}.{local}")
                    continue
                fks.append({
                    "source_table": table_name, "target_table": identifier(target),
                    "columns": [identifier(item) for item in local_columns],
                    "referenced_columns": [identifier(item) for item in remote],
                })

    by_name = {table["name"]: table for table in tables}
    if len(by_name) != len(tables) or "" in by_name:
        issues.append("nombres de tabla ambiguos")
    valid_fks = []
    for fk in fks:
        source = by_name.get(fk["source_table"], {})
        target = by_name.get(fk["target_table"], {})
        if (set(fk["columns"]) <= set(source.get("columns", []))
                and set(fk["referenced_columns"]) == set(target.get("primary_key", []))):
            valid_fks.append(fk)
        else:
            issues.append(f"FK sin destino verificable: {fk}")
    counts = Counter(column for table in tables for column in table["columns"])
    # Un mismo nombre en varias tablas puede representar columnas distintas.
    # Se conserva la referencia relacional y se evita inferir una identidad global.
    ambiguous = sorted(column for column, count in counts.items() if count > 1)
    fds = [
        {"determinant": table["primary_key"], "dependent": [col for col in table["columns"] if col not in table["primary_key"]]}
        for table in tables if table["primary_key"] and set(table["primary_key"]) <= set(table["columns"])
    ]
    return {
        "tables": tables, "foreign_keys": valid_fks, "foreign_keys_complete": not issues,
        "attributes": sorted(counts), "functional_dependencies": [fd for fd in fds if fd["dependent"]],
        "fd_authority": "keys_projected" if not ambiguous and not issues else "unscored",
        "repeated_column_names": ambiguous, "reference_issues": issues,
    }


def build(upstream):
    folder = upstream / "datasets/RSchema"
    annotations = load_jsonl(folder / "annotation.jsonl")
    sql = load_jsonl(folder / "annotation_ddl.jsonl")
    if len({row["question"] for row in annotations.values()}) != len(annotations):
        raise ValueError("Hay requisitos duplicados en RSchema")
    external = [
        {
            "id": case_id, "corpus": "rschema", "requirements": {"en": row["question"]},
            "has_published_ddl": case_id in sql, "domains": sql.get(case_id, {}).get("domain", []),
            "expected": reference(row["answer"]),
        }
        for case_id, row in sorted(annotations.items())
    ]
    original = []
    for case in json.loads((ROOT / "experiments/cases/reference.json").read_text()):
        original.append({
            **case, "corpus": "original", "requirements": {"es": case["requirements"]},
            "expected": {**case["expected"], "fd_authority": "explicit"},
        })
    return {
        "rschema_commit": subprocess.check_output(["git", "-C", upstream, "rev-parse", "HEAD"], text=True).strip(),
        "inputs": {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(folder.glob("*.jsonl"))},
        "counts": {"annotations": len(annotations), "ddl": len(sql), "joined": len(annotations.keys() & sql.keys())},
        "cases": original + external,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("upstream", type=Path)
    args = parser.parse_args()
    print(json.dumps(build(args.upstream), ensure_ascii=False, indent=2))
