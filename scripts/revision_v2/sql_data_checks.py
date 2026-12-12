"""Pruebas sintéticas de restricciones SQL en transacción revertida."""

import argparse
import getpass
import json
import os
import re
from pathlib import Path
from uuid import uuid4

from modelador.adapters.postgres import ddl_statements
from modelador.core import IDENT

ALLOWED_DB = "modelador_revision_v2_lab"
SAFE_URI = "postgresql:///modelador_revision_v2_lab"


def validate_dsn(dsn):
    if not dsn:
        raise ValueError("Se requiere DSN explícito")
    if dsn not in (ALLOWED_DB, SAFE_URI):
        raise ValueError("Solo se admite el DSN local exacto de la base dedicada, sin opciones")
    return ALLOWED_DB


def connection_kwargs(dsn):
    validate_dsn(dsn)
    if any(os.getenv(name) for name in ("PGSERVICE", "PGSERVICEFILE", "PGHOST", "PGHOSTADDR", "PGPORT", "PGDATABASE", "PGOPTIONS")):
        raise ValueError("Limpia variables PG* de conexión antes del laboratorio")
    return {"dbname": ALLOWED_DB, "host": "/run/postgresql", "port": 5432,
            "user": getpass.getuser(), "connect_timeout": 5, "options": "-c search_path=pg_catalog"}


def run_checks(dsn, ddl, operations):
    validate_dsn(dsn)
    statements = ddl_statements(ddl)
    import psycopg
    from psycopg import sql

    schema_name = "revision_v2_" + uuid4().hex[:12]
    tables = set(re.findall(r'^CREATE TABLE\s+"?([a-z][a-z0-9_]*)"?', ddl, re.M | re.I))
    results = []
    with psycopg.connect(**connection_kwargs(dsn)) as db:
        destination = db.execute("SELECT current_database(), inet_server_addr()").fetchone()
        if destination[0] != ALLOWED_DB or destination[1] is not None:
            raise ValueError("El destino PostgreSQL efectivo no es la base/socket autorizado")
        db.execute("SET LOCAL statement_timeout = '8s'")
        db.execute("SET LOCAL lock_timeout = '2s'")
        db.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema_name)))
        db.execute(sql.SQL("SET LOCAL search_path TO {}, pg_catalog").format(sql.Identifier(schema_name)))
        for statement in statements:
            db.execute(statement)
        for index, op in enumerate(operations):
            table, values = op["table"], op["values"]
            if table not in tables or not isinstance(values, dict) or not values or any(not IDENT.fullmatch(k) for k in values):
                raise ValueError("Operación fuera de las tablas/columnas permitidas")
            expected = op.get("expected_sqlstate")
            if expected not in (None, "23505", "23503", "23502", "23514"):
                raise ValueError("SQLSTATE no permitido")
            query = sql.SQL("INSERT INTO {} ({}) VALUES ({})").format(
                sql.Identifier(table), sql.SQL(", ").join(map(sql.Identifier, values)),
                sql.SQL(", ").join(sql.Placeholder() for _ in values))
            db.execute(sql.SQL("SAVEPOINT {}").format(sql.Identifier(f"v2_{index}")))
            observed = None
            try:
                cursor = db.execute(query + sql.SQL(" RETURNING *"), tuple(values.values()))
                if expected is None:
                    if cursor.fetchone() is None:
                        raise AssertionError("INSERT sin fila devuelta")
                    checks = sql.SQL(" AND ").join(sql.SQL("{} IS NOT DISTINCT FROM {}").format(
                        sql.Identifier(key), sql.Placeholder()) for key in values)
                    readback = sql.SQL("SELECT EXISTS (SELECT 1 FROM {} WHERE {})").format(
                        sql.Identifier(table), checks)
                    if not db.execute(readback, tuple(values.values())).fetchone()[0]:
                        raise AssertionError("La fila válida no coincide con los valores insertados")
            except psycopg.Error as exc:
                observed = exc.sqlstate
                db.execute(sql.SQL("ROLLBACK TO SAVEPOINT {}").format(sql.Identifier(f"v2_{index}")))
            if expected is not None and observed is None:
                db.execute(sql.SQL("ROLLBACK TO SAVEPOINT {}").format(sql.Identifier(f"v2_{index}")))
            results.append({"operation": index, "table": table, "expected_sqlstate": expected,
                            "observed_sqlstate": observed, "passed": expected == observed})
        version = db.execute("SHOW server_version").fetchone()[0]
        db.rollback()
    with psycopg.connect(**connection_kwargs(dsn)) as check:
        cleaned = check.execute("SELECT NOT EXISTS (SELECT 1 FROM pg_namespace WHERE nspname=%s)", (schema_name,)).fetchone()[0]
    return {"server_version": version, "schema": schema_name, "rolled_back": True, "schema_absent_after": cleaned,
            "operations": results,
            "passed": cleaned and all(x["passed"] for x in results)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dsn", required=True)
    parser.add_argument("--ddl", type=Path, required=True)
    parser.add_argument("--operations", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    output = args.output.resolve()
    if not output.is_relative_to(Path("runs/revision-v2").resolve()):
        parser.error("La salida debe quedar bajo runs/revision-v2")
    result = run_checks(args.dsn, args.ddl.read_text(), json.loads(args.operations.read_text()))
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
