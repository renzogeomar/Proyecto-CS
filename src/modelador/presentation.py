"""Estados y advertencias para presentar diseños nuevos y versiones guardadas."""

from .adapters.ollama import CONTEXT_LIMIT, JSON_INCOMPLETE, LENGTH_LIMIT, OUTPUT_LIMIT
from .core import ModelError
from .sql import derive_foreign_keys

SCHEMA_CODES = {"schema_mismatch", "ollama_schema_mismatch"}
JSON_CODES = {
    OUTPUT_LIMIT, CONTEXT_LIMIT, JSON_INCOMPLETE, LENGTH_LIMIT, "ollama_json_invalid", "ollama_content_empty",
    "content_truncated", "content_invalid_json", "content_empty", "ollama_degenerate_output",
}
STRUCTURAL_CODES = SCHEMA_CODES | {
    "case_attribute_limit", "table_attribute_limit", "inconsistent_primary_key",
    "attributes_duplicate", "attributes_outside_universe",
}


def _state(value):
    return "passed" if value is True else "failed" if value is False else "unverified"


def present_design(result):
    artifact = result.get("artifact") or {}
    trace = result.get("trace", ())
    generation = next((entry for entry in reversed(trace) if entry.get("generation_complete")), {})
    audit = artifact.get("audit") or generation.get("design_audit")
    status, code = result["status"], result.get("error_code")
    completed = status == "ok" or (status == "error" and bool(generation))
    ddl = (result.get("postgres") or {}).get("status") or "not_run"
    stop_source = (trace[-1].get("usage") or {}).get("stop_source") if trace else None
    structural_failure = code in STRUCTURAL_CODES or code == "ollama_array_limit"
    if result.get("source") == "manual_edit":
        json_state = "not_applicable"
    elif code in JSON_CODES or (code == "ollama_array_limit" and stop_source == "stream_guard"):
        json_state = "failed"
    elif structural_failure or completed:
        json_state = "passed"
    else:
        json_state = "unverified"

    checks = {
        "generation": "completed" if completed else status,
        "json": json_state,
        "structure": "failed" if structural_failure else "unverified",
        "normalization": "not_run",
        "attributes": "unverified",
        "dependencies": "unverified",
        "lossless_join": "unverified",
        "ddl": ddl,
    }
    if audit is not None:
        tables_audit = audit["tables"]
        keys_valid = all(table["primary_key_is_candidate"] for table in tables_audit)
        checks.update({
            "structure": _state(keys_valid),
            "normalization": _state(all(table["valid"] for table in tables_audit)),
            "attributes": _state(not audit["missing_attributes"]),
            "dependencies": _state(not audit["unpreserved_dependencies"]),
            "lossless_join": _state(audit.get("lossless_join")),
        })

    output = generation.get("output", {})
    analysis = artifact.get("analysis") or output
    tables = artifact.get("tables") or output.get("tables", [])
    assumptions = analysis.get("assumptions")
    if not isinstance(assumptions, list):
        assumptions = []
    warnings = list(artifact.get("ddl_warnings", ()))
    if result.get("mode") == "single" and status == "error" and any(
        entry.get("error_code") in (OUTPUT_LIMIT, CONTEXT_LIMIT, JSON_INCOMPLETE, LENGTH_LIMIT)
        for entry in trace
    ):
        warnings.append("Considera el modo multiagente para repartir la generación. Si el caso supera 30 atributos, divide los requisitos en módulos.")
    if len(tables) > 1 and not analysis.get("relationships"):
        warnings.append("El resultado no documenta cardinalidades explícitas. Revisa cuántos registros pueden vincularse y si el vínculo es obligatorio.")
    if assumptions:
        warnings.append("Confirma los supuestos del agente y las reglas de unicidad antes de usar las restricciones.")
    if audit is not None and checks["lossless_join"] == "unverified":
        reason = audit.get("lossless_join_reason")
        warnings.append({
            "work_limit": "El chase alcanzó su presupuesto de cálculo. La unión sin pérdida queda sin verificar.",
            "missing_attributes": "La unión sin pérdida queda sin verificar porque el esquema omite atributos.",
        }.get(reason, "La versión guardada carece de una comprobación de unión sin pérdida."))
    references = artifact.get("foreign_keys")
    reference_source = "stored"
    if references is None:
        reference_source = "inferred"
        try:
            references = derive_foreign_keys(tables) if artifact and tables else []
        except (ModelError, KeyError, TypeError):
            references = []
    review = {"warnings": warnings, "assumptions": assumptions}
    return {**result, "checks": checks, "requirements_review": review,
            "references": {"source": reference_source, "foreign_keys": references}}
