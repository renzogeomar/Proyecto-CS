"""Prueba restricciones y datos en la base de evaluación desechable."""
import argparse
import json
from pathlib import Path
from uuid import uuid4

import psycopg
from psycopg import sql

from modelador.adapters.postgres import ddl_statements


def exercise(connection, table, probe):
    try:
        with connection.transaction():
            if probe["operation"] == "insert":
                keys, values = zip(*probe["values"].items())
                statement = sql.SQL("INSERT INTO {} ({}) VALUES ({})").format(
                    sql.Identifier(table), sql.SQL(", ").join(map(sql.Identifier, keys)),
                    sql.SQL(", ").join(sql.Placeholder() for _ in keys),
                )
            elif probe["operation"] == "delete":
                keys, values = zip(*probe["values"].items())
                statement = sql.SQL("DELETE FROM {} WHERE {}").format(
                    sql.Identifier(table), sql.SQL(" AND ").join(
                        sql.SQL("{} = %s").format(sql.Identifier(key)) for key in keys
                    ),
                )
            else:
                raise ValueError(f"Operación de comprobación desconocida: {probe['operation']}")
            count = connection.execute(statement, values).rowcount
    except psycopg.IntegrityError as exc:
        return {"sqlstate": exc.sqlstate, "passed": exc.sqlstate == probe["sqlstate"]}
    return {"sqlstate": None, "affected": count, "passed": probe["sqlstate"] is None and count == 1}


def check(dsn, ddl, probes):
    statements = ddl_statements(ddl)
    with psycopg.connect(dsn) as conn:
        conn.execute("SET LOCAL statement_timeout = '8s'")
        schema = f"checks_{uuid4().hex}"
        conn.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
        conn.execute(sql.SQL("SET LOCAL search_path TO {}, pg_catalog").format(sql.Identifier(schema)))
        for statement in statements:
            conn.execute(statement)
        results = [{"label": probe["label"], **exercise(conn, probe["table"], probe)} for probe in probes]
        conn.rollback()
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dsn")
    parser.add_argument("ddl", type=Path)
    parser.add_argument("probes", type=Path)
    args = parser.parse_args()
    results = check(args.dsn, args.ddl.read_text(), json.loads(args.probes.read_text()))
    print(json.dumps(results, indent=2))
    raise SystemExit(0 if all(result["passed"] for result in results) else 1)
