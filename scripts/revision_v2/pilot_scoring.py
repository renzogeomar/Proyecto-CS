"""Puntúa propuestas archivadas sin promover rechazos a diseños aceptados."""

from collections import Counter

from modelador.core import ModelError, audit_model
from modelador.evaluation_v2 import (
    audit_tables,
    compare_external_v2,
    compiled_foreign_keys,
    evaluate_fds,
    evaluate_foreign_keys,
    evaluate_foreign_keys_explicit,
    recover_proposal,
)


def score_run(run, expected):
    proposal = recover_proposal(run)
    analysis = proposal.get("analysis") or {}
    artifact = run.get("artifact") or {}
    accepted = run.get("status") == "ok" and proposal["status"] == "accepted"
    attrs = analysis.get("attributes")
    rules = analysis.get("functional_dependencies")
    tables = proposal.get("tables")
    fd = evaluate_fds(expected.get("functional_dependencies"), rules, expected.get("attributes"),
                      predicted_universe=attrs)
    fk_reference = expected.get("expected_foreign_keys")
    fk_evaluator = (evaluate_foreign_keys_explicit if fk_reference and
                    all("source_columns" in item and "target_columns" in item for item in fk_reference)
                    else evaluate_foreign_keys)
    predicted_fk = artifact.get("foreign_keys") if accepted else None
    predicted_tables = artifact.get("tables") if accepted else None
    if fk_evaluator is evaluate_foreign_keys:
        fk = fk_evaluator(fk_reference, predicted_fk, predicted_tables,
                          compiled=compiled_foreign_keys(artifact.get("ddl")) if accepted else None)
    else:
        fk = fk_evaluator(fk_reference, predicted_fk, predicted_tables)
    local = audit_tables(attrs, rules, tables) if attrs is not None and rules is not None else {"status": "prediction_absent"}
    reference = {"status": "reference_absent"}
    if expected.get("functional_dependencies") is not None and tables is not None:
        try:
            reference = audit_model(expected["attributes"], expected["functional_dependencies"], tables)
            reference = {"status": "evaluable", "valid_3nf": reference["valid_3nf"],
                         "lossless_join": reference["lossless_join"],
                         "unpreserved_dependencies": reference["unpreserved_dependencies"],
                         "missing_attributes": reference["missing_attributes"]}
        except (ModelError, KeyError, TypeError, ValueError) as exc:
            reference = {"status": "invalid", "error": str(exc)}
    covered = {column for table in tables or [] for column in table.get("columns", [])}
    wanted = set(expected["attributes"]) if expected.get("attributes") is not None else None
    key_reference = expected.get("expected_primary_keys")
    key_metrics = {"status": "reference_absent"}
    if key_reference is not None and tables is not None:
        reference_keys = Counter(tuple(sorted(key)) for key in key_reference)
        predicted_keys = Counter(tuple(sorted(table["primary_key"])) for table in tables)
        tp = sum((reference_keys & predicted_keys).values())
        key_metrics = {"status": "evaluable", "tp": tp,
                       "fp": sum((predicted_keys - reference_keys).values()),
                       "fn": sum((reference_keys - predicted_keys).values()),
                       "precision": tp / sum(predicted_keys.values()) if predicted_keys else None,
                       "recall": tp / sum(reference_keys.values()) if reference_keys else None,
                       "exact": reference_keys == predicted_keys}
    result = {"generation_status": run.get("status"), "proposal_status": proposal["status"],
            "accepted_design": accepted, "formal_rejection": proposal["status"] == "rejected_trace",
            "extraction_status": "evaluable" if rules is not None else "prediction_absent",
            "fd": fd, "fk": fk, "pk": key_metrics, "local_audit": local, "reference_audit": reference,
            "attribute_precision": None if not tables or not covered or wanted is None else len(covered & wanted) / len(covered),
            "attribute_coverage": None if not tables or not wanted else len(covered & wanted) / len(wanted),
            "table_count": len(tables) if tables is not None else None,
            "reference_table_count": expected.get("expected_table_count"),
            "ddl_compiled": bool(artifact.get("ddl")) if accepted else False,
            "postgres_status": (run.get("postgres") or {}).get("status", "not_run"),
            "sql_data_status": "not_run"}
    if expected.get("reference_level") == "semantic_v2":
        result["external_semantic"] = compare_external_v2(expected, {
            "analysis": analysis, "tables": tables,
            "foreign_keys": predicted_fk}, alignment=None)
    return result
