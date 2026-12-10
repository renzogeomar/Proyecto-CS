"""Contrasta tablas de Single y síntesis con las mismas DF inferidas."""
import argparse
import json
from pathlib import Path

from modelador.core import ModelError, audit_model, parse_fds, synthesize_3nf


def properties(audit):
    if not audit:
        return None
    return {
        "3nf_and_candidate_pk": audit["valid_3nf"],
        "coverage": not audit["missing_attributes"],
        "preservation": not audit["unpreserved_dependencies"],
        "lossless": audit["lossless_join"],
    }


def evaluate(row):
    run = row["run"]
    single = next((
        step for step in reversed(run["trace"])
        if step["agent"] == "single" and isinstance(step.get("output"), dict)
    ), None)
    if single is None:
        return {"status": "no_structured_output"}
    answer = single["output"]
    direct_tables = answer.get("tables", [])
    attrs = answer.get("attributes", [])
    dependencies = answer.get("functional_dependencies", [])
    stored_audit = single.get("design_audit")
    if stored_audit is None:
        try:
            stored_audit = audit_model(attrs, dependencies, direct_tables)
        except (ModelError, KeyError, TypeError):
            pass
    try:
        synthetic_tables = synthesize_3nf(attrs, parse_fds(dependencies, attrs))
        synthetic_audit = audit_model(attrs, dependencies, synthetic_tables)
    except (ModelError, KeyError, TypeError) as exc:
        return {"status": "synthesis_rejected", "direct": properties(stored_audit), "cause": str(exc)}
    return {
        "status": "compared", "direct": properties(stored_audit),
        "synthetic": properties(synthetic_audit),
        "direct_tables": len(direct_tables), "synthetic_tables": len(synthetic_tables),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("campaign", type=Path)
    args = parser.parse_args()
    output = []
    for path in sorted((args.campaign / "runs").glob("*.json")):
        row = json.loads(path.read_text())
        if row["task"]["method"] == "single" and row["task"]["load"] == "quality":
            output.append({"task": row["task"], **evaluate(row)})
    print(json.dumps(output, ensure_ascii=False, indent=2))
