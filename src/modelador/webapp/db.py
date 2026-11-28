"""Migraciones y transacciones de la base de la aplicación."""

from datetime import datetime, timezone
from importlib.metadata import files
from pathlib import Path
from uuid import uuid4

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

CANCELLED = "Ejecución cancelada por el usuario"


def migration_paths():
    source = Path(__file__).resolve().parents[3] / "migrations"
    if (source / "001_init.sql").is_file():
        return sorted(source.glob("[0-9][0-9][0-9]_*.sql"))
    return sorted(
        entry.locate()
        for entry in files("modelador-3fn") or ()
        if "share/modelador/migrations/" in entry.as_posix() and entry.suffix == ".sql"
    )


class DesignStore:
    def __init__(self, dsn):
        self.dsn = dsn

    def connect(self, *, autocommit=False):
        return psycopg.connect(self.dsn, row_factory=dict_row, connect_timeout=5, autocommit=autocommit)

    def migrate(self):
        paths = migration_paths()
        if not paths:
            raise RuntimeError("No se encontraron las migraciones de la aplicación")
        with self.connect(autocommit=True) as db:
            db.execute("SET statement_timeout = '20s'")
            db.execute("SET lock_timeout = '5s'")
            db.execute("SELECT pg_advisory_lock(hashtextextended('modelador/migrations/' || current_schema()::text, 0))")
            db.execute("""CREATE TABLE IF NOT EXISTS schema_migrations (
                name TEXT PRIMARY KEY, applied_at TIMESTAMPTZ NOT NULL DEFAULT now()
            )""")
            for path in paths:
                with db.transaction():
                    if db.execute("SELECT 1 FROM schema_migrations WHERE name = %s", (path.name,)).fetchone():
                        continue
                    db.execute(path.read_text(encoding="utf-8"))
                    db.execute("INSERT INTO schema_migrations (name) VALUES (%s)", (path.name,))

    def recover_interrupted(self):
        with self.connect() as db:
            db.execute("""UPDATE designs
                SET status = 'error', error_code = 'server_interrupted',
                    error = 'El servidor se reinició antes de terminar el diseño'
                WHERE status IN ('queued', 'running')
                  AND pg_try_advisory_xact_lock(hashtextextended(owner_id::text, 0))""")

    def interrupt_queued(self, owner_id):
        with self.connect() as db:
            db.execute("""UPDATE designs SET status = 'error', error_code = 'server_interrupted',
                error = 'El servidor se detuvo antes de iniciar el diseño'
                WHERE owner_id = %s AND status = 'queued'""", (owner_id,))

    def create(self, owner_id, requirements, mode, provider, model):
        design_id = uuid4()
        with self.connect() as db:
            db.execute("""INSERT INTO designs (id, owner_id, requirements, mode, status, provider, model)
                VALUES (%s, %s, %s, %s, 'queued', %s, %s)""",
                       (design_id, owner_id, requirements, mode, provider, model))
        return design_id

    def start(self, design_id):
        with self.connect() as db:
            return db.execute("""UPDATE designs SET status = 'running'
                WHERE id = %s AND status = 'queued' RETURNING id""", (design_id,)).fetchone() is not None

    def request_cancel(self, design_id):
        with self.connect() as db:
            return db.execute("""UPDATE designs
                SET cancel_requested = true,
                    status = CASE WHEN status = 'queued' THEN 'cancelled' ELSE status END,
                    error = CASE WHEN status = 'queued' THEN %s ELSE error END
                WHERE id = %s AND status IN ('queued', 'running') RETURNING status""",
                              (CANCELLED, design_id)).fetchone()

    def is_cancelled(self, design_id):
        with self.connect() as db:
            row = db.execute("SELECT cancel_requested FROM designs WHERE id = %s", (design_id,)).fetchone()
        return row is None or row["cancel_requested"]

    def finish(self, design_id, result):
        option_keys = "ollama_options", "ollama_limits", "ollama_budget_usage", "openrouter_options"
        options = {key: result[key] for key in option_keys if key in result}
        with self.connect() as db:
            row = db.execute("""UPDATE designs
                SET status = CASE WHEN cancel_requested THEN 'cancelled' ELSE %s END,
                    seconds = %s, error = CASE WHEN cancel_requested THEN %s ELSE %s END,
                    error_code = CASE WHEN cancel_requested THEN NULL ELSE %s END, trace = %s, run_options = %s
                WHERE id = %s AND status IN ('queued', 'running') RETURNING status""",
                             (result["status"], result.get("seconds"), CANCELLED, result.get("error"),
                              result.get("error_code"), Jsonb(result.get("trace", [])), Jsonb(options), design_id)).fetchone()
            if row and row["status"] == "ok":
                db.execute("""INSERT INTO design_versions
                    (id, design_id, version, source, artifact, postgres_validation)
                    VALUES (%s, %s, 1, 'llm', %s, %s)""",
                           (uuid4(), design_id, Jsonb(result["artifact"]), Jsonb(result["postgres"])))

    def add_version(self, design_id, base_version, artifact, postgres):
        with self.connect() as db:
            row = db.execute("SELECT status FROM designs WHERE id = %s FOR UPDATE", (design_id,)).fetchone()
            if row is None or row["status"] != "ok":
                return None
            current = db.execute("SELECT max(version) AS version FROM design_versions WHERE design_id = %s",
                                 (design_id,)).fetchone()["version"]
            if current != base_version:
                return None
            version = current + 1
            db.execute("""INSERT INTO design_versions
                (id, design_id, version, source, artifact, postgres_validation)
                VALUES (%s, %s, %s, 'manual_edit', %s, %s)""",
                       (uuid4(), design_id, version, Jsonb(artifact), Jsonb(postgres)))
            return version

    def list_versions(self, design_id):
        with self.connect() as db:
            return db.execute("""SELECT version, source, created_at FROM design_versions
                WHERE design_id = %s ORDER BY version DESC""", (design_id,)).fetchall()

    def get(self, design_id, version=None):
        with self.connect() as db:
            return db.execute("""SELECT d.id, d.created_at, d.requirements, d.mode, d.status,
                       d.provider, d.model, d.seconds, d.error, d.error_code, d.trace, d.run_options, d.cancel_requested,
                       v.version, v.source, v.created_at AS version_created_at, v.artifact,
                       v.postgres_validation AS postgres
                FROM designs d
                LEFT JOIN LATERAL (
                    SELECT version, source, created_at, artifact, postgres_validation FROM design_versions
                    WHERE design_id = d.id AND (%s::integer IS NULL OR version = %s)
                    ORDER BY version DESC LIMIT 1
                ) v ON true
                WHERE d.id = %s""", (version, version, design_id)).fetchone()

    def list_recent(self):
        with self.connect() as db:
            return db.execute("""SELECT id, status, mode, model, created_at FROM designs
                ORDER BY created_at DESC, id DESC LIMIT 50""").fetchall()

    def quota_usage(self, limits):
        day = datetime.now(timezone.utc).date()
        with self.connect() as db:
            counts = {
                row["kind"]: row["count"]
                for row in db.execute("SELECT kind, count FROM quota WHERE day = %s", (day,))
            }
            tokens = db.execute("""SELECT coalesce(sum(input_tokens), 0) AS input_tokens,
                coalesce(sum(output_tokens), 0) AS output_tokens,
                coalesce(sum(reasoning_tokens), 0) AS reasoning_tokens
                FROM usage_ledger""").fetchone()
        balances = {
            key: {"used": counts.get(kind, 0), "limit": limit, "remaining": max(0, limit - counts.get(kind, 0))}
            for key, (kind, limit) in limits.items()
        }
        return {"enabled": True, "utc_day": day, **balances, "tokens": tokens}

    def ping(self):
        with self.connect() as db:
            db.execute("SELECT 1")
