"""Proceso aislado para leer el stream de Ollama; el padre aplica el plazo real."""

import json
import sys
from urllib import error, request


def emit(data):
    print(json.dumps(data, ensure_ascii=False), flush=True)


def http_error_detail(exc):
    body = exc.read(16384).decode("utf-8", errors="replace").strip()
    try:
        detail = json.loads(body)
        if isinstance(detail, dict):
            body = detail.get("error") or body
    except ValueError:
        pass
    return f"HTTP {exc.code}: {body or exc.reason}"


def main():
    config = json.loads(sys.stdin.readline())
    payload = config["payload"]
    endpoint = config.get("endpoint", "/api/chat")
    req = request.Request(
        config["url"] + endpoint,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    try:
        with request.urlopen(req, timeout=config["timeout"]) as response:
            emit({"event": "headers"})
            first_frame = True
            for line in response:
                if not line.strip():
                    continue
                if first_frame:
                    emit({"event": "frame"})
                    first_frame = False
                item = json.loads(line)
                if not isinstance(item, dict):
                    raise ValueError("Ollama devolvió una línea que no es un objeto JSON")
                if item.get("error"):
                    emit({"event": "error", "detail": item["error"]})
                    return 1
                message = item if endpoint == "/api/generate" else item.get("message") or {}
                if not isinstance(message, dict):
                    raise ValueError("Ollama devolvió un mensaje que no es un objeto JSON")
                content = message.get("response" if endpoint == "/api/generate" else "content") or ""
                thinking = message.get("thinking") or ""
                if not isinstance(content, str) or not isinstance(thinking, str):
                    raise ValueError("Ollama devolvió un canal de texto con tipo inválido")
                if content or thinking:
                    emit({"event": "chunk", "content": content, "thinking": thinking})
                if item.get("done"):
                    usage_keys = (
                        "done_reason", "total_duration", "load_duration", "prompt_eval_count",
                        "prompt_eval_cached_count", "prompt_eval_duration", "eval_count", "eval_duration",
                    )
                    emit({"event": "done", "usage": {key: item[key] for key in usage_keys if key in item}})
                    return 0
        emit({"event": "error", "detail": "Ollama cerró el stream antes de completar la respuesta"})
    except error.HTTPError as exc:
        with exc:
            try:
                detail = http_error_detail(exc)
            except OSError:
                detail = str(exc)
        emit({"event": "error", "detail": detail, "http_status": exc.code})
    except (error.URLError, OSError, ValueError) as exc:
        event = {"event": "error", "detail": str(exc)}
        if isinstance(exc, TimeoutError) or isinstance(getattr(exc, "reason", None), TimeoutError):
            event["error_code"] = "ollama_timeout"
        emit(event)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
