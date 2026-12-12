"""Línea base de síntesis desde dependencias de referencia identificables."""
import argparse
import json
from pathlib import Path

from modelador.core import ModelError, audit_model, parse_fds, synthesize_3nf
from modelador.revision_metrics import compare_fks
from modelador.sql import derive_foreign_keys


def evaluate(case):
    expected = case["expected"]
    row = {"case": case["id"], "corpus": case["corpus"], "fd_authority": expected["fd_authority"]}
    if expected["fd_authority"] == "unscored":
        return {**row, "status": "no_unambiguous_reference"}
    attributes = expected["attributes"]
    dependencies = expected["functional_dependencies"]
    try:
        tables = synthesize_3nf(attributes, parse_fds(dependencies, attributes))
        audit = audit_model(attributes, dependencies, tables)
        keys = compare_fks(tables, derive_foreign_keys(tables), expected)
    except ModelError as exc:
        return {**row, "status": "unsupported", "reason": str(exc)}
    return {**row, "status": "ok", "tables": tables, "audit": audit, "foreign_keys": keys}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("corpus", type=Path)
    args = parser.parse_args()
    cases = json.loads(args.corpus.read_text())["cases"]
    print(json.dumps([evaluate(case) for case in cases], ensure_ascii=False, indent=2))
