"""Proyección pública de la trazabilidad de producción."""

TRACE_FIELDS = (
    "agent", "stage", "status", "attempt", "seconds", "started_at", "retry_of",
    "retry_scheduled", "will_retry", "error_code", "generation_complete", "design_audit",
)
USAGE_FIELDS = (
    "input_tokens", "output_tokens", "total_tokens", "reasoning_tokens",
    "response_chars", "thinking_chars", "http_status", "retry_after_seconds",
    "first_chunk_seconds", "load_seconds", "prompt_eval_seconds", "generation_seconds",
)
ERRORS = {
    "case_attribute_limit": "Acota los requisitos a un máximo de 30 atributos por caso de síntesis.",
    "table_attribute_limit": "Acota la relación para usar un máximo de 14 atributos por tabla.",
    "quota_exhausted": "Se agotó una cuota interna de la aplicación.",
    "http_rate_limited": "OpenRouter alcanzó un límite externo. Revisa el saldo interno y espera antes de reintentar.",
    "provider_timeout": "El proveedor agotó el tiempo de espera.",
    "ollama_timeout": "El proveedor agotó el tiempo de espera.",
    "schema_mismatch": "La respuesta del proveedor incumplió el esquema.",
    "server_interrupted": "El servidor se reinició antes de terminar el diseño.",
}


def _safe_usage(usage):
    return {key: usage[key] for key in USAGE_FIELDS if type(usage.get(key)) in (int, float)}


def public_result(result):
    row = dict(result)
    trace = []
    for entry in result.get("trace", []):
        shown = {key: entry[key] for key in TRACE_FIELDS if key in entry}
        if usage := entry.get("usage"):
            shown["usage"] = _safe_usage(usage)
            if attempts := usage.get("http_attempts"):
                shown["usage"]["http_attempts"] = [
                    _safe_usage(item) | {key: item[key] for key in ("attempt", "error_code") if key in item}
                    for item in attempts
                ]
        if details := entry.get("error_details"):
            shown["error_details"] = {key: details[key] for key in ("actual_attributes", "max_attributes")
                                      if type(details.get(key)) is int}
        trace.append(shown)
    row["trace"] = trace
    if row.get("error"):
        row["error"] = ERRORS.get(row.get("error_code"), "La ejecución no pudo completarse. Revisa el código de error.")
    if postgres := row.get("postgres"):
        status = postgres.get("status")
        row["postgres"] = {"status": status, "detail": {
            "passed": "DDL ejecutado y revertido en PostgreSQL",
            "failed": "PostgreSQL rechazó el DDL.",
            "unavailable": "La base de validación no está disponible.",
        }.get(status, "Validación sin resultado.")}
    if artifact := row.get("artifact"):
        row["artifact"] = {key: value for key, value in artifact.items() if key != "coder_error"}
    return row


def public_event(event):
    return {key: event[key] for key in ("event", "agent", "attempt", "elapsed", "seconds", "response_chars", "thinking_chars")
            if key in event}
