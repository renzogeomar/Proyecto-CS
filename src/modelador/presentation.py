"""Estados y advertencias para presentar diseños nuevos y versiones guardadas."""

from .adapters.ollama import CONTEXT_LIMIT, JSON_INCOMPLETE, LENGTH_LIMIT, OUTPUT_LIMIT


def present_design(result):
    artifact = result.get("artifact") or {}
    generation = next((entry for entry in reversed(result.get("trace", ())) if entry.get("generation_complete")), {})
    audit = artifact.get("audit") or generation.get("design_audit")
    completed = result["status"] == "ok" or (result["status"] == "error" and bool(generation))
    ddl = (result.get("postgres") or {}).get("status") or "not_run"
    if audit is None:
        normalization = "not_run"
    else:
        approved = (audit["valid_3nf"] and not audit["missing_attributes"] and not audit["unpreserved_dependencies"]
                    and audit.get("contains_candidate_key") is not False)
        normalization = "passed" if approved else "failed"

    output = generation.get("output", {})
    analysis = artifact.get("analysis") or output
    tables = artifact.get("tables") or output.get("tables", [])
    assumptions = analysis.get("assumptions")
    if not isinstance(assumptions, list):
        assumptions = []
    warnings = list(artifact.get("ddl_warnings", ()))
    if result.get("mode") == "single" and result["status"] == "error" and any(
        entry.get("error_code") in (OUTPUT_LIMIT, CONTEXT_LIMIT, JSON_INCOMPLETE, LENGTH_LIMIT)
        for entry in result.get("trace", ())
    ):
        warnings.append("Considera el modo multiagente para repartir la generación. Si el caso supera 30 atributos, divide los requisitos en módulos.")
    if len(tables) > 1 and not analysis.get("relationships"):
        warnings.append("El resultado no documenta cardinalidades explícitas. Revisa cuántos registros pueden vincularse y si el vínculo es obligatorio.")
    if assumptions:
        warnings.append("Confirma los supuestos del agente y las reglas de unicidad antes de usar las restricciones.")
    checks = {
        "generation": "completed" if completed else result["status"],
        "ddl": ddl,
        "normalization": normalization,
    }
    review = {"warnings": warnings, "assumptions": assumptions}
    return {**result, "checks": checks, "requirements_review": review}
