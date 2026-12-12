"""Orquestación de los flujos de diseño relacional."""

import time
from concurrent.futures import CancelledError
from copy import copy
from datetime import datetime, timezone
from functools import partial

from .adapters import default_client
from .adapters.base import LLMError, LLMSchemaError
from .adapters.ollama_structure import ARRAY_LIMIT, DEGENERATE, DUPLICATE_ATTRIBUTES
from .agents import (
    analyst,
    coder_agent,
    dictionary_agent,
    name_tables,
    single_agent,
    validate_coder,
    validate_dictionary,
    validate_single_response,
)
from .core import (
    ModelError,
    ModelLimitError,
    audit_model,
    parse_fds,
    require_coverage,
    require_synthesis_audit,
    synthesize_3nf,
)
from .sql import compile_ddl


def _check_cancel(should_cancel):
    if should_cancel is not None and should_cancel():
        raise CancelledError


COMPACT_JSON_RETRY = (
    "\n\nLa generación anterior no produjo un JSON utilizable. Genera una respuesta nueva y completa. "
    "Usa JSON compacto, sin Markdown ni sangrías, con descripciones breves y todos los campos del esquema."
)
GROUNDED_ATTRIBUTES_RETRY = (
    " Incluye cada atributo una sola vez. Usa solo atributos necesarios y respaldados por el requisito. "
    "Describe las ambigüedades en assumptions y evita variantes del mismo atributo."
)


def _agent(client, trace, role, system, prompt, schema, *, should_cancel=None, recovery=None):
    try:
        return _ask_attempt(client, trace, role, system, prompt, schema, should_cancel=should_cancel)
    except LLMError as exc:
        plan_retry = getattr(client, "retry_structured_output", None)
        if plan_retry is None or recovery is None or role in recovery:
            raise
        retry_client = plan_retry(exc)
        if retry_client is None:
            raise
        recovery.add(role)
        trace[-1]["retry_scheduled"] = True
        if getattr(client, "progress", None):
            client.progress({"event": "retrying", "agent": role, "reason": str(exc)})
        instruction = COMPACT_JSON_RETRY
        if exc.code in (ARRAY_LIMIT, DEGENERATE, DUPLICATE_ATTRIBUTES) and role in ("analyst", "single"):
            instruction += GROUNDED_ATTRIBUTES_RETRY
        return _ask_attempt(
            retry_client, trace, role, system, prompt + instruction, schema,
            should_cancel=should_cancel, retry_of=exc.code,
        )


def _ask_attempt(client, trace, role, system, prompt, schema, *, should_cancel, retry_of=None):
    _check_cancel(should_cancel)
    start = time.perf_counter()
    entry = {"agent": role, "status": "running", "started_at": datetime.now(timezone.utc).isoformat(),
             "attempt": 1 + sum(item.get("agent") == role for item in trace)}
    if retry_of is not None:
        entry["retry_of"] = retry_of
    trace.append(entry)
    try:
        if prepare := getattr(client, "prepare_attempt", None):
            client = prepare(role)
        if (options := getattr(client, "ollama_options", None)) is not None:
            entry["ollama_options"] = options
        if getattr(client, "progress", None):
            client.progress({"event": "started", "agent": role, "attempt": entry["attempt"]})
        answer, usage = client.ask(system, prompt, schema=schema)
    except BaseException as exc:
        entry.update({"status": "error", "seconds": round(time.perf_counter() - start, 3), "error": str(exc)})
        if isinstance(exc, (KeyboardInterrupt, CancelledError)):
            entry["status"] = "cancelled"
        if isinstance(exc, LLMSchemaError):
            entry.update({"status": "rejected", "validation_error": str(exc)})
        if getattr(exc, "code", None):
            entry["error_code"] = exc.code
        if getattr(exc, "partial", ""):
            entry["partial_response"] = exc.partial
        if getattr(exc, "partial_thinking", ""):
            entry["partial_thinking"] = exc.partial_thinking
        if getattr(exc, "usage", None):
            entry["usage"] = exc.usage
        if "ollama_options" not in entry and prepare:
            entry["status"] = "skipped"
        raise
    entry.update({"status": "ok", "seconds": round(time.perf_counter() - start, 3), "usage": usage, "output": answer})
    if getattr(client, "progress", None):
        client.progress({"event": "completed", "agent": role, "seconds": entry["seconds"]})
    return answer


def _reject(trace, role, failure):
    for entry in reversed(trace):
        if entry.get("agent") == role and "output" in entry:
            entry.update({"status": "rejected", "validation_error": str(failure)})
            if getattr(failure, "code", None):
                entry["error_code"] = failure.code
            if isinstance(failure, ModelLimitError):
                entry["error_details"] = failure.details
            break


def _retry_stage(role, operation, trace, client, retries):
    feedback = None
    last_code = None
    for attempt in range(retries + 1):
        try:
            return operation(feedback)
        except (ModelError, KeyError, TypeError, LLMSchemaError) as exc:
            reason = str(exc)
            if not isinstance(exc, LLMSchemaError):
                _reject(trace, role, exc)
            last_code = getattr(exc, "code", None)
            limit_hit = isinstance(exc, ModelLimitError)
            rejection = {"agent": "auditor", "stage": role, "attempt": attempt + 1, "error": reason,
                         "will_retry": not limit_hit and attempt < retries}
            if last_code:
                rejection["error_code"] = last_code
            if limit_hit:
                rejection["error_details"] = exc.details
            trace.append(rejection)
            if getattr(client, "progress", None):
                client.progress({"event": "rejected", "agent": role, "reason": reason})
            if limit_hit:
                raise
            feedback = reason
    failure = ModelError(f"{role}: no se obtuvo una respuesta válida tras {retries + 1} intentos; último error: {feedback}")
    if last_code:
        failure.code = last_code
    raise failure


def _design_multi(client, requirements, trace, retries, should_cancel, recovery, explicit_foreign_keys):
    call = partial(_agent, client, trace, should_cancel=should_cancel, recovery=recovery)

    def analyze_and_audit(feedback):
        analysis = analyst(call, requirements, feedback)
        attrs = analysis["attributes"]
        fds = parse_fds(analysis["functional_dependencies"], attrs)
        tables = name_tables(synthesize_3nf(attrs, fds), analysis["entities"])
        audit = audit_model(attrs, analysis["functional_dependencies"], tables)
        require_synthesis_audit(audit)
        return analysis, tables, audit

    analysis, tables, audit = _retry_stage("analyst", analyze_and_audit, trace, client, retries)
    dictionary = _retry_stage(
        "dictionary",
        lambda feedback: dictionary_agent(call, requirements, tables, analysis["attributes"], feedback),
        trace, client, retries,
    )

    def compile_artifact(coder=None):
        return compile_ddl(tables, dictionary, coder, audit=audit, relationships=analysis["relationships"],
                           foreign_keys=coder["foreign_keys"] if explicit_foreign_keys and coder is not None else None)

    def code_and_render(feedback):
        coder = validate_coder(coder_agent(call, tables, dictionary, feedback,
                        requirements=requirements if explicit_foreign_keys else None), analysis["attributes"])
        return coder, compile_artifact(coder)

    try:
        coder, sql_artifact = _retry_stage("coder", code_and_render, trace, client, retries)
        coder_status, coder_error = "ok", None
    except ModelError as exc:
        coder, sql_artifact = None, compile_artifact()
        coder_status, coder_error = "fallback", str(exc)
        trace.append({"agent": "coder", "status": "fallback", "reason": coder_error})
        if getattr(client, "progress", None):
            client.progress({"event": "fallback", "agent": "coder", "reason": coder_error})
    return {"analysis": analysis, "tables": tables, "dictionary": dictionary, "coder": coder, "coder_status": coder_status,
            "coder_error": coder_error, "audit": audit, **sql_artifact}


def _design_single(client, requirements, trace, should_cancel, recovery, explicit_foreign_keys):
    answer = single_agent(partial(_agent, client, trace, should_cancel=should_cancel, recovery=recovery), requirements,
                          explicit_foreign_keys=explicit_foreign_keys)
    try:
        attrs = validate_single_response(answer)
        dictionary = validate_dictionary({"columns": answer["dictionary"]}, attrs)
        trace[-1]["generation_complete"] = True
        audit = audit_model(attrs, answer["functional_dependencies"], answer["tables"])
        trace[-1]["design_audit"] = audit
        require_coverage(audit)
        sql_artifact = compile_ddl(answer["tables"], dictionary, audit=audit,
                                   foreign_keys=answer["foreign_keys"] if explicit_foreign_keys else None)
        return {"analysis": {k: answer.get(k) for k in ("attributes", "functional_dependencies", "assumptions")}, "tables": answer["tables"], "dictionary": dictionary, "audit": audit, **sql_artifact}
    except (ModelError, KeyError, TypeError) as exc:
        _reject(trace, "single", exc)
        raise


def design(requirements, client=None, mode="multi", retries=2, progress=None, *, should_cancel=None, recover_ollama_json=True, explicit_foreign_keys=False):
    if not isinstance(requirements, str) or not requirements.strip():
        raise ValueError("Los requisitos no pueden estar vacíos")
    if mode not in {"multi", "single"}:
        raise ValueError("mode debe ser multi o single")
    client = client if client is not None else default_client()
    configure_design = getattr(client, "for_design", None)
    if configure_design is not None:
        client = configure_design(should_cancel)
    if progress is not None or hasattr(client, "start_run"):
        client = copy(client)
    if progress is not None:
        client.progress = progress
    trace = []
    recovery = set() if recover_ollama_json else None
    start = time.perf_counter()
    result = {"requirements": requirements, "mode": mode, "model": client.model, "provider": getattr(client, "provider", "unknown"), "started_at": datetime.now(timezone.utc).isoformat(), "trace": trace}
    if (options := getattr(client, "ollama_options", None)) is not None:
        result["ollama_options"] = options
    if configure_design is not None:
        result["ollama_limits"] = client.limits(recovery=recover_ollama_json)
    if (options := getattr(client, "openrouter_options", None)) is not None:
        result["openrouter_options"] = options
    try:
        _check_cancel(should_cancel)
        if hasattr(client, "start_run"):
            client.start_run(requirements)
        artifact = (_design_multi(client, requirements, trace, retries, should_cancel, recovery, explicit_foreign_keys) if mode == "multi"
                    else _design_single(client, requirements, trace, should_cancel, recovery, explicit_foreign_keys))
        _check_cancel(should_cancel)
        result["artifact"] = artifact
        result["status"] = "ok"
    except (LLMError, ModelError, KeyError, TypeError, ValueError) as exc:
        result["status"] = "error"
        result["error"] = str(exc)
        if getattr(exc, "code", None):
            result["error_code"] = exc.code
        if isinstance(exc, ModelLimitError):
            result["error_details"] = exc.details
    except (KeyboardInterrupt, CancelledError):
        result["status"] = "cancelled"
        result["error"] = "Ejecución cancelada por el usuario"
    if configure_design is not None:
        result["ollama_budget_usage"] = client.budget_usage()
    result["seconds"] = round(time.perf_counter() - start, 3)
    return result


def probe_openrouter(client, progress=None):
    """Comprueba una respuesta estructurada sin reservar un diseño."""
    client = copy(client)
    client.progress = progress
    client.max_retries = 0
    schema = {"type": "object", "properties": {"status": {"type": "string", "enum": ["ok"]}},
              "required": ["status"], "additionalProperties": False}
    trace = []
    result = {
        "model": client.model, "provider": client.provider, "trace": trace,
        "started_at": datetime.now(timezone.utc).isoformat(), "openrouter_options": client.openrouter_options,
    }
    try:
        result["output"] = _agent(
            client, trace, "probe", "Devuelve exclusivamente el JSON solicitado.",
            'Devuelve un objeto con el campo status y el valor "ok".', schema,
        )
        result["status"] = "ok"
    except LLMError as exc:
        result.update({"status": "error", "error": str(exc), "error_code": exc.code})
    except KeyboardInterrupt:
        result.update({"status": "cancelled", "error": "Ejecución cancelada por el usuario"})
    return result
