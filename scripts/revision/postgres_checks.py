"""Comprueba restricciones reales en los DDL generados por la campaña.

Toma diseños aceptados de matrícula, pedidos y citas, deriva inserciones válidas
e inválidas a partir de su propio DDL y escribe el resultado por ejecución.
No reutiliza resultados de campañas anteriores.
"""
import argparse
import json
import os
import re
from pathlib import Path
from uuid import uuid4

import psycopg
from psycopg import sql

from modelador.adapters.postgres import ddl_statements

IDENTIFIER = r'(?-i:[a-z][a-z0-9_]{0,62}|"[a-z][a-z0-9_]{0,62}")'
COLUMNS = rf"{IDENTIFIER}(?:\s*,\s*{IDENTIFIER})*"
TABLE = re.compile(rf"CREATE TABLE ({IDENTIFIER})\s*\((.*)\)", re.I | re.ASCII)
PRIMARY = re.compile(rf"PRIMARY KEY\s*\(\s*({COLUMNS})\s*\)", re.I | re.ASCII)
UNIQUE = re.compile(rf"UNIQUE\s*\(\s*({COLUMNS})\s*\)", re.I | re.ASCII)
REFERENCE = re.compile(
    rf"ALTER TABLE ({IDENTIFIER}) ADD FOREIGN KEY\s*\(\s*({COLUMNS})\s*\)\s*"
    rf"REFERENCES ({IDENTIFIER})\s*\(\s*({COLUMNS})\s*\)",
    re.I | re.ASCII,
)
TYPES = ("BIGINT", "BOOLEAN", "DATE", "INTEGER", "NUMERIC", "TEXT", "TIMESTAMP", "UUID")


def split_identifiers(text):
    return [item.strip().strip('"') for item in text.split(",")]


def parse(ddl):
    tables = {}
    for statement in ddl_statements(ddl):
        match = TABLE.fullmatch(statement)
        if not match:
            continue
        name = match.group(1).strip('"')
        body = match.group(2)
        parts, depth, current = [], 0, ""
        for character in body:
            if character == "(":
                depth += 1
            elif character == ")":
                depth -= 1
            if character == "," and depth == 0:
                parts.append(current.strip())
                current = ""
            else:
                current += character
        parts.append(current.strip())
        columns = []
        primary = []
        for part in parts:
            upper = part.upper()
            key = PRIMARY.fullmatch(part)
            if key:
                primary = split_identifiers(key.group(1))
                continue
            if upper.startswith(("UNIQUE", "FOREIGN KEY", "CONSTRAINT")):
                continue
            bits = part.split()
            if len(bits) < 2:
                continue
            column = bits[0].strip('"')
            kind = bits[1].upper()
            columns.append({
                "name": column,
                "type": kind if kind in TYPES else "TEXT",
                "nullable": "NOT NULL" not in upper,
                "primary": "PRIMARY KEY" in upper,
            })
            if "PRIMARY KEY" in upper:
                primary = [column]
        tables[name] = {"columns": columns, "primary_key": primary}
    references = [
        {
            "table": match.group(1).strip('"'),
            "columns": split_identifiers(match.group(2)),
            "target": match.group(3).strip('"'),
            "target_columns": split_identifiers(match.group(4)),
        }
        for match in (REFERENCE.fullmatch(statement) for statement in ddl_statements(ddl))
        if match
    ]
    return tables, references


def value(kind, seed):
    kind = kind.upper()
    if kind in ("INTEGER", "BIGINT"):
        return seed
    if kind == "NUMERIC":
        return seed
    if kind == "BOOLEAN":
        return True
    if kind == "DATE":
        return "2026-12-05"
    if kind == "TIMESTAMP":
        return "2026-12-05T10:00:00"
    if kind == "UUID":
        return "00000000-0000-0000-0000-%012d" % seed
    return f"v{seed}"


def base_rows(tables, references, offset=0):
    """Construye una fila válida por tabla, respetando el orden de las FK."""
    parents = {reference["target"] for reference in references}
    ordered = [name for name in tables if name in parents]
    ordered += [name for name in tables if name not in parents]
    rows, seed = {}, 1000 + offset
    for table in ordered:
        row = {column["name"]: value(column["type"], seed) for column in tables[table]["columns"]}
        for reference in references:
            if reference["table"] != table:
                continue
            parent = rows.get(reference["target"], {})
            for local, remote in zip(reference["columns"], reference["target_columns"], strict=True):
                row[local] = parent.get(remote, value("INTEGER", seed))
        rows[table] = row
        seed += 7
    return rows, ordered


def shift(row, table, keys, amount, references=()):
    """Cambia la PK sin romper las columnas que también son claves foráneas."""
    foreign = {
        column
        for reference in references
        if reference["table"] == table
        for column in reference["columns"]
    }
    copy = dict(row)
    for key in keys.get(table, []):
        if key in foreign:
            continue
        current = copy.get(key)
        if isinstance(current, int):
            copy[key] = current + amount
        elif isinstance(current, str) and current.isdigit():
            copy[key] = str(int(current) + amount)
    return copy


def exercise(connection, table, operation, values):
    try:
        with connection.transaction():
            keys = list(values)
            if operation == "insert":
                statement = sql.SQL("INSERT INTO {} ({}) VALUES ({})").format(
                    sql.Identifier(table), sql.SQL(", ").join(map(sql.Identifier, keys)),
                    sql.SQL(", ").join(sql.Placeholder() for _ in keys),
                )
                count = connection.execute(statement, [values[key] for key in keys]).rowcount
            else:
                statement = sql.SQL("DELETE FROM {} WHERE {}").format(
                    sql.Identifier(table),
                    sql.SQL(" AND ").join(sql.SQL("{} = %s").format(sql.Identifier(key)) for key in keys),
                )
                count = connection.execute(statement, [values[key] for key in keys]).rowcount
    except psycopg.IntegrityError as exc:
        return {"sqlstate": exc.sqlstate, "passed": None}
    except psycopg.Error as exc:
        return {"sqlstate": exc.sqlstate, "passed": False, "detail": str(exc)[:200]}
    return {"sqlstate": None, "affected": count, "passed": None}


def probes(ddl):
    """Devuelve inserciones y borrados con el SQLSTATE esperado."""
    tables, references = parse(ddl)
    keys = {name: table["primary_key"] for name, table in tables.items()}
    rows, ordered = base_rows(tables, references)
    plan = []

    for index, table in enumerate(ordered):
        plan.append({
            "label": f"{table}: inserción válida", "table": table, "operation": "insert",
            "values": dict(rows[table]), "expected": None,
        })

    # PK duplicada: repetir la fila que ya quedó insertada por la sonda válida.
    first = ordered[0]
    plan.append({
        "label": f"{first}: PK duplicada", "table": first, "operation": "insert",
        "values": dict(rows[first]), "expected": "23505",
    })

    for reference in references:
        broken, _ = base_rows(tables, references, offset=5000)
        for column in reference["columns"]:
            broken[reference["table"]][column] = 999999
        plan.append({
            "label": f"{reference['table']}: FK huérfana en {','.join(reference['columns'])}",
            "table": reference["table"], "operation": "insert",
            "values": broken[reference["table"]], "expected": "23503",
        })
        restrict = "ON DELETE RESTRICT" in ddl
        plan.append({
            "label": f"{reference['target']}: borrado referenciado",
            "table": reference["target"], "operation": "delete",
            "values": {key: rows[reference["target"]][key] for key in keys.get(reference["target"], [])[:1]},
            "expected": "23001" if restrict else "23503",
        })

    for table in ordered:
        optional = [column for column in tables[table]["columns"] if column["nullable"]]
        if optional:
            row = shift(rows[table], table, keys, 1000, references)
            row[optional[0]["name"]] = None
            plan.append({
                "label": f"{table}: columna opcional nula", "table": table,
                "operation": "insert", "values": row, "expected": None,
            })
        required = [column for column in tables[table]["columns"] if not column["nullable"]]
        if required:
            row = shift(rows[table], table, keys, 2000, references)
            row[required[0]["name"]] = None
            plan.append({
                "label": f"{table}: NOT NULL incumplido en {required[0]['name']}", "table": table,
                "operation": "insert", "values": row, "expected": "23502",
            })
    return plan


def check(dsn, ddl):
    # Todo ocurre dentro de una transacción que se revierte al final: el esquema
    # desechable desaparece con ella y no queda nada en la base de evaluación.
    schema = "checks_" + uuid4().hex[:12]
    results = []
    with psycopg.connect(dsn, connect_timeout=5) as connection:
        connection.execute("SET statement_timeout = '8s'")
        connection.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
        connection.execute(sql.SQL("SET search_path TO {}, pg_catalog").format(sql.Identifier(schema)))
        for statement in ddl_statements(ddl):
            connection.execute(statement)
        for probe in probes(ddl):
            outcome = exercise(connection, probe["table"], probe["operation"], probe["values"])
            passed = outcome["sqlstate"] == probe["expected"]
            results.append({
                "label": probe["label"], "table": probe["table"], "operation": probe["operation"],
                "expected": probe["expected"], "sqlstate": outcome["sqlstate"],
                "affected": outcome.get("affected"), "passed": passed,
            })
        connection.rollback()
    return {"checks": results, "all_passed": all(item["passed"] for item in results)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("revision", type=Path)
    parser.add_argument("--dsn", default=os.getenv("REVISION_PG_DSN"))
    parser.add_argument("--output", type=Path,
                        default=Path("paper/evidencias/pruebas_postgres_revision_corte.json"))
    parser.add_argument("--cases", default="matricula_universitaria,pedidos_tienda,citas_clinica")
    args = parser.parse_args()
    if not args.dsn:
        raise SystemExit("Falta --dsn o REVISION_PG_DSN")
    wanted = [case.strip() for case in args.cases.split(",") if case.strip()]
    selected = {}
    for folder in sorted(args.revision.glob("campan*/runs")):
        for path in sorted(folder.glob("[0-9]*.json")):
            row = json.loads(path.read_text())
            task = row.get("task") or {}
            if task.get("load") != "quality" or task.get("configuration") != "qwen4b":
                continue
            case = task.get("case")
            if case not in wanted or case in selected:
                continue
            ddl = ((row.get("run") or {}).get("artifact") or {}).get("ddl")
            if not ddl or (row.get("postgres") or {}).get("status") != "passed":
                continue
            selected[case] = (path, ddl)
    report = {case: {"source": str(path), **check(args.dsn, ddl)} for case, (path, ddl) in selected.items()}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    total = sum(len(value["checks"]) for value in report.values())
    passed = sum(item["passed"] for value in report.values() for item in value["checks"])
    print(json.dumps({"cases": sorted(report), "checks": total, "passed": passed}, indent=2))
    raise SystemExit(0 if total and passed == total else 1)


if __name__ == "__main__":
    main()