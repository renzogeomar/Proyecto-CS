"""Validación de DDL permitido en un esquema transitorio de PostgreSQL."""

import re
from contextlib import suppress
from time import monotonic
from uuid import uuid4

from ..sql import ALLOWED_TYPES

MAX_DDL_BYTES = 100_000
MAX_DDL_STATEMENTS = 250
TOTAL_VALIDATION_SECONDS = 20
IDENTIFIER = r'(?-i:[a-z][a-z0-9_]{0,62}|"[a-z][a-z0-9_]{0,62}")'
COLUMNS = rf"{IDENTIFIER}(?:\s*,\s*{IDENTIFIER})*"
TYPE = "|".join(sorted(ALLOWED_TYPES))
DEFINITION = rf"(?:{IDENTIFIER} (?:{TYPE})(?: NOT NULL)?|(?:PRIMARY KEY|UNIQUE)\s*\(\s*{COLUMNS}\s*\))"
TABLE = re.compile(rf"CREATE TABLE ({IDENTIFIER})\s*\(\s*{DEFINITION}(?:\s*,\s*{DEFINITION})*\s*\)", re.I | re.ASCII)
REFERENCE = re.compile(
    rf"ALTER TABLE ({IDENTIFIER}) ADD FOREIGN KEY\s*\(\s*{COLUMNS}\s*\) REFERENCES ({IDENTIFIER})\s*"
    rf"\(\s*{COLUMNS}\s*\)(?: ON DELETE RESTRICT)?", re.I | re.ASCII,
)
ALTER_UNIQUE = re.compile(rf"ALTER TABLE ({IDENTIFIER}) ADD UNIQUE\s*\(\s*{COLUMNS}\s*\)", re.I | re.ASCII)
INDEX = re.compile(rf"CREATE INDEX ON ({IDENTIFIER})\s*\(\s*{COLUMNS}\s*\)", re.I | re.ASCII)


def ddl_statements(ddl):
    """Acepta únicamente la gramática que emite el compilador, sin SQL libre."""
    if not isinstance(ddl, str) or len(ddl) > MAX_DDL_BYTES:
        raise ValueError("El DDL supera el límite de tamaño o tiene un formato no admitido.")
    if not ddl.isascii() or ddl.count(";") > MAX_DDL_STATEMENTS:
        raise ValueError("El DDL supera el límite de sentencias o contiene caracteres no admitidos.")
    parts = ddl.rstrip().split(";")
    if len(parts) < 2 or parts[-1]:
        raise ValueError("El DDL requiere sentencias completas terminadas en punto y coma.")
    parsed = []
    tables = set()
    for index, part in enumerate(parts[:-1], 1):
        statement = " ".join(part.split())
        if table := TABLE.fullmatch(statement):
            name = table[1].strip('"')
            if name in tables:
                raise ValueError(f"La sentencia DDL {index} repite una tabla.")
            tables.add(name)
        elif match := REFERENCE.fullmatch(statement) or ALTER_UNIQUE.fullmatch(statement) or INDEX.fullmatch(statement):
            if any(name.strip('"') not in tables for name in match.groups()):
                raise ValueError(f"La sentencia DDL {index} referencia una tabla ajena a esta validación.")
        else:
            raise ValueError(f"La sentencia DDL {index} no pertenece a la gramática autorizada.")
        parsed.append(statement)
    return parsed


def validate_postgres(ddl, dsn=None):
    """Ejecuta DDL en una transacción revertida, después de validar el lote entero."""
    try:
        statements = ddl_statements(ddl)
    except ValueError as exc:
        return {"status": "failed", "detail": str(exc)}
    try:
        import psycopg
        from psycopg import sql
        from psycopg.conninfo import make_conninfo
    except ImportError:
        return {"status": "unavailable", "detail": "Instala el extra web para validar con PostgreSQL."}

    if dsn and "://" not in dsn and "=" not in dsn:
        dsn = make_conninfo(dbname=dsn)
    try:
        db = psycopg.connect(dsn or "", connect_timeout=5)
    except (psycopg.Error, ValueError):
        return {"status": "unavailable", "detail": "No se pudo conectar con la base de validación."}

    schema = sql.Identifier("modelador_test_" + uuid4().hex[:12])
    try:
        db.execute("SET LOCAL statement_timeout = '8s'")
        db.execute("SET LOCAL lock_timeout = '2s'")
        db.execute("SET LOCAL idle_in_transaction_session_timeout = '15s'")
        if db.info.server_version >= 170000:
            db.execute("SET LOCAL transaction_timeout = '20s'")
        deadline = monotonic() + TOTAL_VALIDATION_SECONDS
        db.execute(sql.SQL("CREATE SCHEMA {}").format(schema))
        db.execute(sql.SQL("SET LOCAL search_path TO {}, pg_catalog").format(schema))
        for statement in statements:
            remaining = int((deadline - monotonic()) * 1000)
            if remaining <= 0:
                return {"status": "failed", "detail": "Se agotó el plazo de validación del DDL."}
            db.execute("SELECT set_config('statement_timeout', %s, true)", (str(min(remaining, 8000)),))
            db.execute(statement)
        db.rollback()
    except (psycopg.OperationalError, psycopg.InterfaceError):
        return {"status": "unavailable", "detail": "La conexión de validación se interrumpió."}
    except psycopg.Error as exc:
        return {"status": "failed", "detail": (exc.diag.message_primary or "PostgreSQL rechazó el DDL.")[:500]}
    finally:
        with suppress(psycopg.Error):
            if not db.closed:
                db.rollback()
        db.close()
    return {"status": "passed", "detail": "DDL ejecutado y revertido en PostgreSQL"}
