"""Cliente OpenRouter limitado a variantes gratuitas explícitas."""

import json
import os
import re
import sqlite3
import time
from contextlib import closing
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from http.client import HTTPException
from pathlib import Path
from urllib import error, request

from .base import LLMError, LLMSchemaError

LEDGER_UPSERT = """
INSERT INTO usage_ledger (ts, model, generation_id, input_tokens, output_tokens, total_tokens, reasoning_tokens)
VALUES ({params})
ON CONFLICT (generation_id) DO UPDATE SET
    input_tokens = COALESCE(usage_ledger.input_tokens, excluded.input_tokens),
    output_tokens = COALESCE(usage_ledger.output_tokens, excluded.output_tokens),
    total_tokens = COALESCE(usage_ledger.total_tokens, excluded.total_tokens),
    reasoning_tokens = COALESCE(usage_ledger.reasoning_tokens, excluded.reasoning_tokens)
"""
TOKEN_FIELDS = ("input_tokens", "output_tokens", "total_tokens", "reasoning_tokens")
REASONING_EFFORTS = {"max", "xhigh", "high", "medium", "low", "minimal", "none"}


class OpenRouterError(LLMError):
    """Error seguro de configuración, cuota o consulta remota."""

    def __init__(self, message, code="configuration_or_quota", usage=None, partial=""):
        super().__init__(message)
        self.code = code
        self.usage = usage or {}
        self.partial = partial


class OpenRouterSchemaError(OpenRouterError, LLMSchemaError):
    """El contenido es JSON, pero incumple el esquema solicitado."""


def _retry_after_seconds(value):
    if not value:
        return None
    try:
        return max(0, int(value))
    except ValueError:
        try:
            date = parsedate_to_datetime(value)
            if date.tzinfo is None:
                date = date.replace(tzinfo=timezone.utc)
            return max(0, (date - datetime.now(timezone.utc)).total_seconds())
        except (ValueError, TypeError, OverflowError):
            return None


def _reject_constant(value):
    raise ValueError(f"Constante fuera de JSON: {value}")


def _looks_incomplete(source, failure):
    tail = source[failure.pos:].strip()
    return (
        not tail or failure.msg.startswith("Unterminated string")
        or (failure.msg == "Expecting value" and any(token.startswith(tail) for token in ("true", "false", "null")))
    )


def _object(value):
    return value if isinstance(value, dict) else {}


def _schema_validator(schema):
    if schema is None:
        return None
    try:
        from jsonschema import Draft202012Validator
        from jsonschema.exceptions import SchemaError
    except ImportError:
        raise OpenRouterError("Instala el extra web para validar el JSON Schema de OpenRouter") from None
    try:
        Draft202012Validator.check_schema(schema)
    except SchemaError:
        raise OpenRouterError("El JSON Schema de la solicitud no es válido", "request_schema_invalid") from None
    return Draft202012Validator(schema)


class OpenRouter:
    provider = "openrouter"

    def __init__(self, model, api_key, timeout=60, progress=None, ledger_path="runs/usage.sqlite3",
                 max_calls_per_run=12, max_calls_per_day=40, max_runs_per_day=10,
                 max_requirements_chars=6000, max_output_tokens=2000, database_url=None,
                 reasoning_effort=None, max_retries=2, max_retry_wait=60):
        if not model or not model.endswith(":free"):
            raise OpenRouterError("Configura OPENROUTER_MODEL con un identificador que termine en :free")
        if not api_key:
            raise OpenRouterError("Falta configurar OPENROUTER_API_KEY")
        values = (timeout, max_calls_per_run, max_calls_per_day, max_runs_per_day,
                  max_requirements_chars, max_output_tokens)
        if any(value <= 0 for value in values):
            raise OpenRouterError("Los límites y el tiempo de espera deben ser mayores que cero")
        if not 0 <= max_retries <= 2 or max_retry_wait < 0:
            raise OpenRouterError("OpenRouter admite de 0 a 2 reintentos y un tiempo de espera no negativo")
        if reasoning_effort is not None and reasoning_effort not in REASONING_EFFORTS:
            raise OpenRouterError("OPENROUTER_REASONING_EFFORT no es un nivel reconocido")
        self.model, self.api_key, self.timeout, self.progress = model, api_key, timeout, progress
        self.ledger_path = str(ledger_path)
        self.database_url = database_url
        self.max_calls_per_run, self.max_calls_per_day = max_calls_per_run, max_calls_per_day
        self.max_runs_per_day, self.max_requirements_chars = max_runs_per_day, max_requirements_chars
        self.max_output_tokens = max_output_tokens
        self.reasoning_effort = reasoning_effort
        self.max_retries, self.max_retry_wait = max_retries, max_retry_wait
        self._calls = 0

    @classmethod
    def from_env(cls, model=None, timeout=60):
        try:
            return cls(model or os.getenv("OPENROUTER_MODEL"), os.getenv("OPENROUTER_API_KEY"), timeout,
                       ledger_path=os.getenv("USAGE_LEDGER_PATH", "runs/usage.sqlite3"),
                       max_calls_per_run=int(os.getenv("MAX_CALLS_PER_RUN", "12")),
                       max_calls_per_day=int(os.getenv("MAX_CALLS_PER_DAY", "40")),
                       max_runs_per_day=int(os.getenv("MAX_RUNS_PER_DAY", "10")),
                       max_requirements_chars=int(os.getenv("MAX_REQUIREMENTS_CHARS", "6000")),
                       max_output_tokens=int(os.getenv("MAX_OUTPUT_TOKENS", "2000")),
                       database_url=os.getenv("DATABASE_URL") or None,
                       reasoning_effort=os.getenv("OPENROUTER_REASONING_EFFORT") or None,
                       max_retries=int(os.getenv("OPENROUTER_MAX_RETRIES", "2")),
                       max_retry_wait=int(os.getenv("OPENROUTER_MAX_RETRY_WAIT_SECONDS", "60")))
        except ValueError as exc:
            raise OpenRouterError("Los límites de OpenRouter deben ser números enteros válidos") from exc

    def _postgres_connection(self):
        try:
            import psycopg
        except ImportError:
            raise OpenRouterError("Instala psycopg para usar DATABASE_URL") from None
        return psycopg

    def _reserve_postgres(self, day, kind, limit):
        psycopg = self._postgres_connection()
        try:
            with psycopg.connect(self.database_url, connect_timeout=10) as db:
                if kind == "llamadas" and self._calls == 0:
                    db.execute("SELECT generation_id, total_tokens, reasoning_tokens FROM usage_ledger LIMIT 0")
                row = db.execute(
                    """INSERT INTO quota (day, kind, count) VALUES (%s, %s, 1)
                       ON CONFLICT (day, kind) DO UPDATE SET count = quota.count + 1
                       WHERE quota.count < %s RETURNING count""",
                    (day, kind, limit),
                ).fetchone()
                if row is None:
                    raise OpenRouterError(f"Se alcanzó el límite diario de {kind} ({limit})")
        except (psycopg.errors.UndefinedColumn, psycopg.errors.UndefinedTable):
            raise OpenRouterError("Aplica las migraciones 002 y 003 de cuotas y uso en PostgreSQL",
                                  "usage_ledger_migration_required") from None
        except psycopg.Error:
            raise OpenRouterError("No se pudo reservar la cuota en PostgreSQL") from None

    def _reserve(self, kind, limit):
        """Reserva atómica; cada intento HTTP consume una solicitud."""
        day = datetime.now(timezone.utc).date()
        if self.database_url:
            return self._reserve_postgres(day, kind, limit)
        day = day.isoformat()
        try:
            Path(self.ledger_path).parent.mkdir(parents=True, exist_ok=True)
            with closing(sqlite3.connect(self.ledger_path, timeout=10, isolation_level=None)) as db, db:
                db.execute("CREATE TABLE IF NOT EXISTS quota (day TEXT, kind TEXT, count INTEGER NOT NULL, PRIMARY KEY(day, kind))")
                db.execute("BEGIN IMMEDIATE")
                row = db.execute("SELECT count FROM quota WHERE day=? AND kind=?", (day, kind)).fetchone()
                if row and row[0] >= limit:
                    raise OpenRouterError(f"Se alcanzó el límite diario de {kind} ({limit})")
                db.execute("INSERT INTO quota VALUES (?, ?, 1) ON CONFLICT(day, kind) DO UPDATE SET count=count+1", (day, kind))
                db.execute("COMMIT")
        except (OSError, sqlite3.Error) as exc:
            raise OpenRouterError("No se pudo guardar la cuota local de OpenRouter") from exc

    def start_run(self, requirements):
        if len(requirements) > self.max_requirements_chars:
            raise OpenRouterError(f"Los requisitos superan {self.max_requirements_chars} caracteres")
        self._reserve("diseños", self.max_runs_per_day)
        self._calls = 0

    @property
    def openrouter_options(self):
        return {
            "max_output_tokens": self.max_output_tokens, "reasoning_effort": self.reasoning_effort,
            "max_retries": self.max_retries, "max_retry_wait_seconds": self.max_retry_wait,
            "timeout_seconds": self.timeout,
        }

    def _record_usage(self, usage):
        values = (usage.get("response_model") or self.model, usage.get("generation_id"),
                  *(usage.get(field) for field in TOKEN_FIELDS))
        timestamp = datetime.now(timezone.utc)
        if self.database_url:
            psycopg = self._postgres_connection()
            try:
                with psycopg.connect(self.database_url, connect_timeout=10) as db:
                    db.execute(LEDGER_UPSERT.format(params=", ".join(["%s"] * 7)), (timestamp, *values))
            except psycopg.errors.UndefinedColumn:
                raise OpenRouterError("Aplica migrations/003_openrouter_usage_metadata.sql en PostgreSQL") from None
            except psycopg.Error:
                raise OpenRouterError("No se pudo guardar el uso en PostgreSQL") from None
            return
        try:
            with closing(sqlite3.connect(self.ledger_path, timeout=10)) as db, db:
                db.execute("BEGIN IMMEDIATE")
                db.execute("""CREATE TABLE IF NOT EXISTS usage_ledger (
                    ts TEXT NOT NULL, model TEXT NOT NULL, input_tokens INTEGER, output_tokens INTEGER,
                    generation_id TEXT, total_tokens INTEGER, reasoning_tokens INTEGER
                )""")
                columns = {row[1] for row in db.execute("PRAGMA table_info(usage_ledger)")}
                for name, kind in (("generation_id", "TEXT"), ("total_tokens", "INTEGER"), ("reasoning_tokens", "INTEGER")):
                    if name not in columns:
                        db.execute(f"ALTER TABLE usage_ledger ADD COLUMN {name} {kind}")
                db.execute("CREATE UNIQUE INDEX IF NOT EXISTS usage_ledger_generation_id_idx ON usage_ledger (generation_id)")
                db.execute(LEDGER_UPSERT.format(params=", ".join(["?"] * 7)), (timestamp.isoformat(), *values))
        except (OSError, sqlite3.Error):
            raise OpenRouterError("No se pudo guardar el uso de OpenRouter") from None

    def _redact(self, text):
        for secret in (self.api_key, self.database_url):
            if secret:
                text = text.replace(secret, "[oculto]")
        text = re.sub(r"sk-or-[A-Za-z0-9_-]+", "[oculto]", text)
        return re.sub(r"postgres(?:ql)?://[^\s\"'/@]+:[^\s\"'@]+@[^\s\"']+", "[oculto]", text)

    def _response_usage(self, data, status, choice):
        usage = {"http_status": status, "max_output_tokens": self.max_output_tokens}
        raw = _object(data.get("usage"))
        details = _object(raw.get("completion_tokens_details"))
        for name, value in zip(TOKEN_FIELDS, (
            raw.get("prompt_tokens"), raw.get("completion_tokens"), raw.get("total_tokens"),
            details.get("reasoning_tokens", raw.get("reasoning_tokens")),
        )):
            if type(value) is int and value >= 0:
                usage[name] = value
        provider_error = _object(data.get("error")) or _object(choice.get("error"))
        error_metadata = _object(provider_error.get("metadata"))
        for name, value in {
            "generation_id": data.get("id"),
            "response_model": data.get("model"),
            "response_provider": data.get("provider") or error_metadata.get("provider_name"),
            "finish_reason": choice.get("finish_reason"),
            "native_finish_reason": choice.get("native_finish_reason"),
            "provider_error_code": provider_error.get("code"),
            "provider_error_type": provider_error.get("error_type") or error_metadata.get("error_type"),
            "limit_source": error_metadata.get("limit_source"),
            "provider_error_message": provider_error.get("message"),
        }.items():
            if isinstance(value, str) and value:
                usage[name] = self._redact(value)[:500]
            elif type(value) is int:
                usage[name] = value
        if any(field in usage for field in TOKEN_FIELDS):
            try:
                self._record_usage(usage)
            except OpenRouterError as exc:
                exc.code = "usage_ledger_error"
                exc.usage = usage
                raise
        return usage

    def _http_failure(self, exc):
        with exc:
            try:
                data = _object(json.loads(exc.read(32768)))
            except (OSError, ValueError, HTTPException):
                data = {}
        usage = self._response_usage(data, exc.code, {})
        headers = exc.headers or {}
        if (wait := _retry_after_seconds(headers.get("Retry-After"))) is not None:
            usage["retry_after_seconds"] = wait
        for header in ("X-RateLimit-Limit", "X-RateLimit-Remaining", "X-RateLimit-Reset"):
            if value := headers.get(header):
                usage[header.lower().replace("-", "_")] = self._redact(value)[:120]
        if exc.code == 429:
            return OpenRouterError("OpenRouter respondió con HTTP 429 (límite de solicitudes)", "http_rate_limited", usage)
        return OpenRouterError(f"OpenRouter respondió con HTTP {exc.code}", "http_error", usage)

    def _ask_once(self, req, validator):
        try:
            response = request.urlopen(req, timeout=self.timeout)
        except error.HTTPError as exc:
            raise self._http_failure(exc) from None
        except (OSError, HTTPException):
            raise OpenRouterError("No se pudo conectar con OpenRouter", "transport_error") from None

        status = getattr(response, "status", 200)
        try:
            with response:
                data = json.load(response, parse_constant=_reject_constant)
        except (OSError, HTTPException):
            raise OpenRouterError("No se pudo leer el cuerpo HTTP de OpenRouter", "http_body_read_error",
                                  {"http_status": status}) from None
        except ValueError as exc:
            details = {"http_status": status}
            if isinstance(exc, json.JSONDecodeError):
                details.update({"http_json_line": exc.lineno, "http_json_column": exc.colno})
            raise OpenRouterError("El cuerpo HTTP de OpenRouter no contiene JSON válido", "http_invalid_json",
                                  details) from None
        if not isinstance(data, dict):
            raise OpenRouterError("El cuerpo JSON de OpenRouter no es un objeto", "http_invalid_envelope",
                                  {"http_status": status})

        choices = data.get("choices")
        choice = _object(choices[0]) if isinstance(choices, list) and choices else {}
        usage = self._response_usage(data, status, choice)
        message = _object(choice.get("message"))
        content = message.get("content")
        safe_content = self._redact(content) if isinstance(content, str) else ""
        partial = safe_content[:8000]
        if len(safe_content) > len(partial):
            usage["partial_response_limited"] = True
        reason = usage.get("finish_reason")
        if data.get("error") or choice.get("error") or message.get("refusal") or reason in ("content_filter", "error"):
            raise OpenRouterError("OpenRouter o su proveedor rechazó la respuesta", "provider_refusal", usage, partial)
        if not choice:
            raise OpenRouterError("OpenRouter devolvió una respuesta sin choices utilizables", "missing_choices", usage)
        if content is None or isinstance(content, str) and not content.strip():
            raise OpenRouterError("OpenRouter devolvió message.content vacío", "content_empty", usage, partial)
        if not isinstance(content, str):
            raise OpenRouterError("OpenRouter devolvió message.content con un tipo inesperado", "content_type", usage)
        if safe_content != content:
            raise OpenRouterError("La respuesta contenía datos sensibles", "sensitive_content", usage, partial)

        try:
            answer = json.loads(content, parse_constant=_reject_constant)
        except json.JSONDecodeError as exc:
            if reason == "length" or _looks_incomplete(content, exc):
                raise OpenRouterError("OpenRouter devolvió JSON incompleto", "content_truncated", usage, partial) from None
            raise OpenRouterError("OpenRouter devolvió JSON inválido en message.content", "content_invalid_json",
                                  usage, partial) from None
        except ValueError:
            raise OpenRouterError("OpenRouter devolvió JSON inválido en message.content", "content_invalid_json",
                                  usage, partial) from None
        decoded = json.dumps(answer, ensure_ascii=False)
        if self._redact(decoded) != decoded:
            raise OpenRouterError("La respuesta contenía datos sensibles", "sensitive_content", usage)
        if validator is not None and (failure := next(validator.iter_errors(answer), None)) is not None:
            path = self._redact(failure.json_path)[:250]
            detail = self._redact(failure.message)[:500]
            raise OpenRouterSchemaError(f"El JSON de OpenRouter incumple el esquema en {path}: {detail}",
                                        "schema_mismatch", usage, partial)
        usage.pop("partial_response_limited", None)
        return answer, usage

    def ask(self, system, user, schema=None):
        validator = _schema_validator(schema)
        payload = {"model": self.model, "stream": False, "messages": [{"role": "system", "content": system},
                   {"role": "user", "content": user}], "max_tokens": self.max_output_tokens,
                   "provider": {"require_parameters": True, "max_price": {"prompt": 0, "completion": 0}}}
        if schema is not None:
            payload["response_format"] = {"type": "json_schema", "json_schema": {"name": "modelador", "strict": True, "schema": schema}}
        if self.reasoning_effort is not None:
            payload["reasoning"] = {"effort": self.reasoning_effort}
        req = request.Request("https://openrouter.ai/api/v1/chat/completions",
                              data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"})
        req.add_unredirected_header("Authorization", f"Bearer {self.api_key}")
        history = []
        for attempt in range(1, self.max_retries + 2):
            try:
                if self._calls >= self.max_calls_per_run:
                    raise OpenRouterError(f"Se alcanzó el límite de {self.max_calls_per_run} llamadas por diseño")
                self._reserve("llamadas", self.max_calls_per_day)
            except OpenRouterError as exc:
                if history:
                    exc.usage = {"http_attempts": history}
                raise
            self._calls += 1
            try:
                answer, usage = self._ask_once(req, validator)
            except OpenRouterError as exc:
                details = {"attempt": attempt, "error_code": exc.code, **exc.usage}
                history.append(details)
                status = exc.usage.get("http_status", 0)
                if exc.code in ("http_error", "http_rate_limited") and (status == 429 or 500 <= status <= 599):
                    if attempt <= self.max_retries:
                        delay = exc.usage.get("retry_after_seconds", 2 ** (attempt - 1))
                        if delay <= self.max_retry_wait:
                            if self._calls < self.max_calls_per_run:
                                details["retry_wait_seconds"] = delay
                                time.sleep(delay)
                            continue
                        details["retry_skipped"] = "wait_limit"
                exc.usage = {**exc.usage, "http_attempts": history}
                raise
            history.append({"attempt": attempt, **usage})
            return answer, {**usage, "http_attempts": history}
