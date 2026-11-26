"""Cliente de Ollama con streaming, plazo y progreso."""

import json
import os
import selectors
import subprocess
import sys
import time
from contextlib import suppress
from math import isfinite

from .base import LLMError


class OllamaError(LLMError):
    pass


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

    def ask(self, system, user, schema=None):
        payload = {
            "model": self.model, "stream": True, "format": schema or "json", "think": self.think,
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
        try:
            process = subprocess.Popen(
                self.worker_command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            )
            process.stdin.write((json.dumps(config, ensure_ascii=False) + "\n").encode("utf-8"))
            process.stdin.close()
            self._read_stream(process.stdout, started, content, thinking, usage)
            response = "".join(content)
            if thinking and not response.strip():
                reason = usage.get("done_reason") or "desconocido"
                raise OllamaError(f"Ollama terminó tras emitir razonamiento sin respuesta JSON (motivo: {reason})")
            try:
                return json.loads(response), usage
            except ValueError as exc:
                raise OllamaError(f"Ollama no devolvió JSON válido: {exc}") from exc
        except (OllamaError, KeyboardInterrupt) as exc:
            self._attach_stream(exc, content, thinking, usage)
            raise
        except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
            failure = OllamaError(f"No se pudo completar la consulta a Ollama: {exc}")
            self._attach_stream(failure, content, thinking, usage)
            raise failure from exc
        finally:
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

    def _read_stream(self, stdout, started, content, thinking, usage):
        pending = b""
        last_progress = 0
        with selectors.DefaultSelector() as selector:
            selector.register(stdout, selectors.EVENT_READ)
            while True:
                remaining = self.timeout - (time.monotonic() - started)
                if remaining <= 0:
                    raise OllamaError(f"Ollama superó el límite de {self.timeout} s por consulta")
                if selector.select(timeout=min(1.0, remaining)):
                    block = os.read(stdout.fileno(), 65536)
                    if not block:
                        raise OllamaError("Ollama cerró la conexión sin respuesta completa")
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
                            case "done":
                                self._record_usage(event["usage"], usage)
                                return
                            case "error":
                                if "http_status" in event:
                                    usage["http_status"] = event["http_status"]
                                raise OllamaError(f"Error de Ollama: {event['detail']}")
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
