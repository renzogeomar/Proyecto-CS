"""Cliente de Ollama con streaming, plazo y progreso."""

import json
import os
import selectors
import subprocess
import sys
import time
from concurrent.futures import CancelledError
from contextlib import suppress
from copy import copy
from math import isfinite

from jsonschema.exceptions import SchemaError

from .base import LLMError
from .ollama_budget import (
    DESIGN_DEADLINE,
    ROLES,
    DesignBudget,
    OllamaBudgetError,
    enabled_option,
    positive_option,
)
from .ollama_structure import (
    ARRAY_LIMIT,
    DEGENERATE,
    DUPLICATE_ATTRIBUTES,
    AttributeStream,
    bounded_schema,
)
from .structured import looks_incomplete, reject_constant, schema_validator

OUTPUT_LIMIT = "ollama_output_limit"
CONTEXT_LIMIT = "ollama_context_limit"
LENGTH_LIMIT = "ollama_length_limit"
JSON_INCOMPLETE = "ollama_json_incomplete"
JSON_INVALID = "ollama_json_invalid"
CONTENT_EMPTY = "ollama_content_empty"
SCHEMA_MISMATCH = "ollama_schema_mismatch"
CONTEXT_STOP_REASONS = {"context_length", "context_limit"}
CONTEXT_ERRORS = ("input length exceeds the context length", "prompt is too long", "context length exceeded")
RECOVERABLE_JSON = {
    OUTPUT_LIMIT, LENGTH_LIMIT, JSON_INCOMPLETE, JSON_INVALID, CONTENT_EMPTY, SCHEMA_MISMATCH,
    DEGENERATE, DUPLICATE_ATTRIBUTES, ARRAY_LIMIT,
}

# Espacio para las instrucciones de recuperación y el envoltorio del prompt.
RETRY_CONTEXT_MARGIN = 128


class OllamaError(LLMError):
    def __init__(self, message, code="ollama_error"):
        super().__init__(message)
        self.code = code


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Propiedad JSON duplicada: {key}")
        result[key] = value
    return result


def _length_failure(usage, options):
    reason = usage.get("done_reason")
    if reason in CONTEXT_STOP_REASONS:
        return CONTEXT_LIMIT, "Ollama agotó el contexto (num_ctx)"
    if reason != "length":
        return None, None
    cap, generated = options.get("num_predict"), usage.get("eval_count")
    if cap is not None and type(generated) is int and generated >= cap:
        return OUTPUT_LIMIT, f"Ollama agotó el límite de generación (num_predict={cap})"
    return LENGTH_LIMIT, "Ollama informó un límite de longitud sin identificar el recurso agotado"


def _decode_response(response, usage, options, validator):
    if type(usage.get("prompt_eval_count")) is int and type(usage.get("eval_count")) is int:
        observed = usage["prompt_eval_count"] + usage["eval_count"]
        usage["observed_prompt_and_output_tokens"] = observed
        usage["observed_context_budget_reached"] = observed >= options["num_ctx"]
    code, limit = _length_failure(usage, options)
    if not response.strip():
        reason = usage.get("done_reason") or "desconocido"
        empty = (f"Ollama terminó tras emitir razonamiento sin respuesta JSON (motivo: {reason})"
                 if usage["thinking_chars"] else "Ollama devolvió una respuesta vacía")
        raise OllamaError(f"{empty}. {limit}" if limit else empty, code or CONTENT_EMPTY)
    try:
        answer = json.loads(response, parse_constant=reject_constant, object_pairs_hook=_unique_object)
    except json.JSONDecodeError as exc:
        usage["response_json_error"] = {"line": exc.lineno, "column": exc.colno, "position": exc.pos}
        message = f"Ollama no devolvió JSON válido: {exc}"
        if looks_incomplete(response, exc):
            raise OllamaError(f"{limit}. {message}" if limit else message, code or JSON_INCOMPLETE) from exc
        raise OllamaError(message, JSON_INVALID) from exc
    except ValueError as exc:
        raise OllamaError(f"Ollama no devolvió JSON válido: {exc}", JSON_INVALID) from exc
    if validator is not None and (failure := next(validator.iter_errors(answer), None)) is not None:
        code = {"uniqueItems": DUPLICATE_ATTRIBUTES, "maxItems": ARRAY_LIMIT}.get(failure.validator, SCHEMA_MISMATCH)
        raise OllamaError(f"El JSON de Ollama incumple el esquema en {failure.json_path}: {failure.message[:500]}",
                          code)
    return answer


def _generation_options(context_length):
    options = {
        "num_ctx": int(os.getenv("OLLAMA_CONTEXT_LENGTH", "8192") if context_length is None else context_length),
        "temperature": float(os.getenv("OLLAMA_TEMPERATURE", "0")),
        "seed": int(os.getenv("OLLAMA_SEED", "42")),
    }
    if options["num_ctx"] < 1:
        raise ValueError("OLLAMA_CONTEXT_LENGTH debe ser mayor que cero")
    if not isfinite(options["temperature"]) or options["temperature"] < 0:
        raise ValueError("OLLAMA_TEMPERATURE debe ser un número finito mayor o igual a cero")
    if value := os.getenv("OLLAMA_NUM_PREDICT"):
        options["num_predict"] = int(value)
        if options["num_predict"] < 1:
            raise ValueError("OLLAMA_NUM_PREDICT debe ser mayor que cero")
    if value := os.getenv("OLLAMA_TOP_P"):
        options["top_p"] = float(value)
        if not 0 <= options["top_p"] <= 1:
            raise ValueError("OLLAMA_TOP_P debe estar entre 0 y 1")
    return options


class Ollama:
    def __init__(self, model=None, url=None, timeout=240, progress=None, worker_command=None, context_length=None):
        self.model = model or os.getenv("OLLAMA_MODEL", "qwen3.5:4b")
        self.url = (url or os.getenv("OLLAMA_URL", "http://127.0.0.1:11434")).rstrip("/")
        self.timeout = timeout
        self.progress = progress
        self.worker_command = worker_command or [sys.executable, "-m", "modelador.adapters.ollama_worker"]
        self.options = _generation_options(context_length)
        self.context_length = self.options["num_ctx"]
        retry = os.getenv("OLLAMA_JSON_RETRIES", "1")
        if retry not in ("0", "1"):
            raise ValueError("OLLAMA_JSON_RETRIES debe ser 0 o 1")
        self.json_retry_enabled = retry == "1"
        self.stream_guard = enabled_option("OLLAMA_STREAM_GUARD")
        self.send_array_limits = enabled_option("OLLAMA_SEND_ARRAY_LIMITS")
        self.agent_caps = {
            role: positive_option(f"OLLAMA_{role.upper()}_NUM_PREDICT", self.options.get("num_predict", 4096))
            for role in ROLES
        }
        self.design_limits = {
            "seconds": positive_option("OLLAMA_MAX_DESIGN_SECONDS", 900),
            "calls": positive_option("OLLAMA_MAX_DESIGN_CALLS", 12),
            "output_tokens": positive_option("OLLAMA_MAX_DESIGN_OUTPUT_TOKENS", 24576),
        }
        self._budget = self._cancel = self._retry_cap = None
        budget = os.getenv("OLLAMA_RETRY_NUM_PREDICT")
        self.retry_num_predict = int(budget) if budget else None
        if self.retry_num_predict is not None and self.retry_num_predict < 1:
            raise ValueError("OLLAMA_RETRY_NUM_PREDICT debe ser mayor que cero")
        think = os.getenv("OLLAMA_THINK", "false").strip().lower()
        if think not in ("true", "false"):
            raise ValueError("OLLAMA_THINK debe ser true o false")
        self.think = think == "true"
        self.deepseek_profile = os.getenv("OLLAMA_DEEPSEEK_PROFILE") or None
        if self.deepseek_profile and (
            self.deepseek_profile != "raw-prefill" or self.model != "deepseek-r1:8b" or self.think
        ):
            raise ValueError("OLLAMA_DEEPSEEK_PROFILE=raw-prefill requiere deepseek-r1:8b y OLLAMA_THINK=false")
        self.provider = "ollama"

    @property
    def ollama_options(self):
        settings = {**self.options, "think": self.think, "timeout_seconds": self.timeout}
        if self.deepseek_profile:
            settings["deepseek_profile"] = self.deepseek_profile
        return settings

    def limits(self, *, recovery=True):
        return {**self.design_limits, "agent_output_tokens": self.agent_caps,
                "stream_guard": self.stream_guard, "send_array_limits": self.send_array_limits,
                "json_recovery": self.json_retry_enabled and recovery,
                "retry_num_predict": self.retry_num_predict if self.json_retry_enabled and recovery else None}

    def for_design(self, should_cancel):
        client = copy(self)
        client._budget = DesignBudget(self.design_limits)
        client._cancel = should_cancel
        return client

    def prepare_attempt(self, role):
        if self._budget is None:
            return self
        cap, timeout = self._budget.prepare(self._retry_cap or self.agent_caps[role])
        client = copy(self)
        client.options = {**self.options, "num_predict": cap}
        client.timeout = min(self.timeout, timeout)
        return client

    def budget_usage(self):
        return self._budget.snapshot()

    def retry_structured_output(self, error):
        if not self.json_retry_enabled or not isinstance(error, OllamaError) or error.code not in RECOVERABLE_JSON:
            return None
        client = self
        if error.code == OUTPUT_LIMIT and self.retry_num_predict is not None:
            prompt_tokens = error.usage.get("prompt_eval_count")
            previous_cap = error.usage.get("requested_output_tokens", self.options.get("num_predict"))
            if type(prompt_tokens) is int and previous_cap is not None:
                cap = min(self.retry_num_predict, self.context_length - prompt_tokens - RETRY_CONTEXT_MARGIN)
                if cap > previous_cap:
                    client = copy(self)
                    client._retry_cap = cap
                    if client._budget is None:
                        client.options = {**self.options, "num_predict": cap}
        if not error.partial.strip() and error.partial_thinking and client is self:
            return None
        if error.usage.get("observed_context_budget_reached"):
            return None
        return client

    def ask(self, system, user, schema=None):
        try:
            validator = schema_validator(bounded_schema(schema))
        except SchemaError as exc:
            raise OllamaError("El JSON Schema de la solicitud a Ollama no es válido", "request_schema_invalid") from exc
        payload = {
            "model": self.model, "stream": True,
            "format": bounded_schema(schema, array_limits=self.send_array_limits, unique=False) or "json", "think": self.think,
            "options": self.options,
        }
        if self.deepseek_profile:
            endpoint = "/api/generate"
            payload["raw"] = True
            payload["prompt"] = f"<｜User｜>{system}\n\n{user}<｜Assistant｜><think>\n\n</think>\n\n"
        else:
            endpoint = "/api/chat"
            payload["messages"] = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        config = {"url": self.url, "endpoint": endpoint, "timeout": self.timeout, "payload": payload}
        started = time.monotonic()
        process = None
        content, thinking = [], []
        usage = {
            "headers_seconds": None, "first_frame_seconds": None, "first_chunk_seconds": None,
            "first_response_seconds": None, "first_thinking_seconds": None,
            "response_chars": 0, "thinking_chars": 0, "thinking_with_think_disabled": False,
        }
        attributes_schema = validator.schema.get("properties", {}).get("attributes") if validator is not None else None
        maximum = attributes_schema.get("maxItems") if isinstance(attributes_schema, dict) else None
        guard = AttributeStream(maximum) if maximum is not None and self.stream_guard else None
        if self._budget is not None:
            usage["requested_output_tokens"] = self.options["num_predict"]
            self._budget.calls += 1
        try:
            process = subprocess.Popen(
                self.worker_command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            )
            process.stdin.write((json.dumps(config, ensure_ascii=False) + "\n").encode("utf-8"))
            process.stdin.close()
            self._read_stream(process.stdout, started, content, thinking, usage, guard)
            answer = _decode_response("".join(content), usage, self.options, validator)
            return answer, usage
        except (OllamaError, OllamaBudgetError, KeyboardInterrupt, CancelledError) as exc:
            self._attach_stream(exc, content, thinking, usage)
            raise
        except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
            failure = OllamaError(f"No se pudo completar la consulta a Ollama: {exc}")
            self._attach_stream(failure, content, thinking, usage)
            raise failure from exc
        finally:
            if self._budget is not None:
                self._budget.charge(self.options["num_predict"], usage.get("eval_count"))
            if process is not None:
                if process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=2)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait()
                with suppress(OSError):
                    process.stdin.close()
                process.stdout.close()

    @staticmethod
    def _attach_stream(exc, content, thinking, usage):
        exc.partial = "".join(content)
        exc.partial_thinking = "".join(thinking)
        exc.usage = usage

    def _read_stream(self, stdout, started, content, thinking, usage, guard):
        pending = b""
        last_progress = 0
        next_cancel_check = started
        with selectors.DefaultSelector() as selector:
            selector.register(stdout, selectors.EVENT_READ)
            while True:
                now = time.monotonic()
                if self._cancel is not None and now >= next_cancel_check:
                    if self._cancel():
                        usage["stop_source"] = "client_cancelled"
                        raise CancelledError("El cliente canceló la consulta a Ollama")
                    next_cancel_check = now + 0.5
                if self._budget is not None and self._budget.time_remaining() <= 0:
                    usage["stop_source"] = "design_deadline"
                    raise OllamaBudgetError("Ollama agotó el plazo global del diseño", DESIGN_DEADLINE)
                remaining = self.timeout - (now - started)
                if remaining <= 0:
                    raise OllamaError(f"Ollama superó el límite de {self.timeout} s por consulta", "ollama_timeout")
                if selector.select(timeout=min(1.0, remaining)):
                    block = os.read(stdout.fileno(), 65536)
                    if not block:
                        raise OllamaError("Ollama cerró la conexión sin respuesta completa", "ollama_stream_incomplete")
                    *lines, pending = (pending + block).split(b"\n")
                    for line in lines:
                        event = json.loads(line)
                        elapsed = round(time.monotonic() - started, 3)
                        match event["event"]:
                            case "headers":
                                usage["headers_seconds"] = elapsed
                            case "frame":
                                usage["first_frame_seconds"] = elapsed
                            case "chunk":
                                if self._record_chunk(event, elapsed, content, thinking, usage):
                                    self._report_progress(elapsed, usage)
                                    last_progress = elapsed
                                if guard is not None and (code := guard.feed(event.get("content", ""))):
                                    usage.update(stop_source="stream_guard", attribute_stream=guard.counts)
                                    message = ("Ollama repite atributos durante la generación" if code == DEGENERATE
                                               else "Ollama excedió el límite de atributos durante la generación")
                                    raise OllamaError(message, code)
                            case "done":
                                self._record_usage(event["usage"], usage)
                                return
                            case "error":
                                if "http_status" in event:
                                    usage["http_status"] = event["http_status"]
                                detail = str(event["detail"])
                                code = event.get("error_code", "ollama_error")
                                if any(text in detail.lower() for text in CONTEXT_ERRORS):
                                    code = CONTEXT_LIMIT
                                raise OllamaError(f"Error de Ollama: {detail}", code)
                elapsed = time.monotonic() - started
                if elapsed - last_progress >= 5:
                    self._report_progress(elapsed, usage)
                    last_progress = elapsed

    def _report_progress(self, elapsed, usage):
        if self.progress:
            self.progress({
                "event": "waiting", "elapsed": round(elapsed, 1), "characters": usage["response_chars"],
                "response_chars": usage["response_chars"], "thinking_chars": usage["thinking_chars"],
            })

    def _record_chunk(self, event, elapsed, content, thinking, usage):
        first_text = False
        for field, channel, fragments in (("content", "response", content), ("thinking", "thinking", thinking)):
            fragment = event.get(field)
            if not fragment:
                continue
            fragments.append(fragment)
            usage[f"{channel}_chars"] += len(fragment)
            key = f"first_{channel}_seconds"
            if usage[key] is None:
                usage[key] = elapsed
                first_text = True
        if first_text and usage["first_chunk_seconds"] is None:
            usage["first_chunk_seconds"] = elapsed
        usage["thinking_with_think_disabled"] = not self.think and bool(usage["thinking_chars"])
        return first_text

    @staticmethod
    def _record_usage(final, usage):
        usage.update(final)
        usage["input_tokens"] = usage.get("prompt_eval_count") or 0
        usage["output_tokens"] = usage.get("eval_count") or 0
        for seconds, nanoseconds in (
            ("total_seconds", "total_duration"), ("load_seconds", "load_duration"),
            ("prompt_eval_seconds", "prompt_eval_duration"), ("generation_seconds", "eval_duration"),
        ):
            if (value := usage.get(nanoseconds)) is not None:
                usage[seconds] = value / 1_000_000_000
