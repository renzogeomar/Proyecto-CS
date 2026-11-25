"""Cliente OpenRouter limitado a variantes gratuitas explícitas."""

import json
import os
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib import error, request

from .base import LLMError


class OpenRouterError(LLMError):
    """Error seguro de configuración, cuota o consulta remota."""


class OpenRouter:
    provider = "openrouter"

    def __init__(self, model, api_key, timeout=60, progress=None, ledger_path="runs/usage.sqlite3",
                 max_calls_per_run=12, max_calls_per_day=40, max_runs_per_day=10,
                 max_requirements_chars=6000, max_output_tokens=2000, database_url=None):
        if not model or not model.endswith(":free"):
            raise OpenRouterError("Configura OPENROUTER_MODEL con un identificador que termine en :free")
        if not api_key:
            raise OpenRouterError("Falta configurar OPENROUTER_API_KEY")
        values = (timeout, max_calls_per_run, max_calls_per_day, max_runs_per_day,
                  max_requirements_chars, max_output_tokens)
        if any(value <= 0 for value in values):
            raise OpenRouterError("Los límites y el tiempo de espera deben ser mayores que cero")
        self.model, self.api_key, self.timeout, self.progress = model, api_key, timeout, progress
        self.ledger_path = str(ledger_path)
        self.database_url = database_url
        self.max_calls_per_run, self.max_calls_per_day = max_calls_per_run, max_calls_per_day
        self.max_runs_per_day, self.max_requirements_chars = max_runs_per_day, max_requirements_chars
        self.max_output_tokens = max_output_tokens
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
                       database_url=os.getenv("DATABASE_URL") or None)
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
                row = db.execute(
                    """INSERT INTO quota (day, kind, count) VALUES (%s, %s, 1)
                       ON CONFLICT (day, kind) DO UPDATE SET count = quota.count + 1
                       WHERE quota.count < %s RETURNING count""",
                    (day, kind, limit),
                ).fetchone()
                if row is None:
                    raise OpenRouterError(f"Se alcanzó el límite diario de {kind} ({limit})")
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
            with sqlite3.connect(self.ledger_path, timeout=10, isolation_level=None) as db:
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

    def _record_usage(self, model, usage):
        if self.database_url:
            psycopg = self._postgres_connection()
            try:
                with psycopg.connect(self.database_url, connect_timeout=10) as db:
                    db.execute(
                        "INSERT INTO usage_ledger (ts, model, input_tokens, output_tokens) VALUES (%s, %s, %s, %s)",
                        (datetime.now(timezone.utc), model, usage.get("prompt_tokens"), usage.get("completion_tokens")),
                    )
            except psycopg.Error:
                raise OpenRouterError("No se pudo guardar el uso en PostgreSQL") from None
            return
        try:
            with sqlite3.connect(self.ledger_path, timeout=10) as db:
                db.execute("CREATE TABLE IF NOT EXISTS usage_ledger (ts TEXT NOT NULL, model TEXT NOT NULL, input_tokens INTEGER, output_tokens INTEGER)")
                db.execute("INSERT INTO usage_ledger VALUES (?, ?, ?, ?)",
                           (datetime.now(timezone.utc).isoformat(), model, usage.get("prompt_tokens"), usage.get("completion_tokens")))
        except (OSError, sqlite3.Error) as exc:
            raise OpenRouterError("No se pudo guardar el uso de OpenRouter") from exc

    def ask(self, system, user, schema=None):
        payload = {"model": self.model, "messages": [{"role": "system", "content": system},
                   {"role": "user", "content": user}], "max_tokens": self.max_output_tokens,
                   "provider": {"require_parameters": True, "max_price": {"prompt": 0, "completion": 0}}}
        if schema is not None:
            payload["response_format"] = {"type": "json_schema", "json_schema": {"name": "modelador", "strict": True, "schema": schema}}
        req = request.Request("https://openrouter.ai/api/v1/chat/completions",
                              data=json.dumps(payload).encode(), headers={"Authorization": f"Bearer {self.api_key}",
                              "Content-Type": "application/json"})
        for attempt in range(3):
            if self._calls >= self.max_calls_per_run:
                raise OpenRouterError(f"Se alcanzó el límite de {self.max_calls_per_run} llamadas por diseño")
            self._reserve("llamadas", self.max_calls_per_day)
            self._calls += 1
            try:
                with request.urlopen(req, timeout=self.timeout) as response:
                    data = json.load(response)
                message = data["choices"][0]["message"]
                if message.get("refusal"):
                    raise OpenRouterError("El proveedor rechazó la solicitud")
                result = json.loads(message["content"])
                usage = data.get("usage") or {}
                self._record_usage(data.get("model") or self.model, usage)
                return result, {"input_tokens": usage.get("prompt_tokens", 0),
                                "output_tokens": usage.get("completion_tokens", 0),
                                "response_model": data.get("model")}
            except error.HTTPError as exc:
                if (exc.code == 429 or 500 <= exc.code <= 599) and attempt < 2:
                    time.sleep(2 ** attempt)
                    continue
                raise OpenRouterError(f"OpenRouter respondió con HTTP {exc.code}") from None
            except (error.URLError, TimeoutError, OSError):
                raise OpenRouterError("No se pudo conectar con OpenRouter") from None
            except (ValueError, KeyError, IndexError, TypeError):
                raise OpenRouterError("OpenRouter no devolvió una respuesta JSON válida") from None
        raise OpenRouterError("No se pudo completar la consulta a OpenRouter")
