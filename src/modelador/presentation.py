"""Estados y advertencias para presentar diseños nuevos y versiones guardadas."""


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
