"""Prepara paquete privado de alineación sin perfil, modo, semilla ni aceptación."""

import argparse
import hashlib
import json
from pathlib import Path

from pilot_ollama import ROOT, atomic_json

from modelador.evaluation_v2 import SEMANTIC_VERSION, recover_proposal


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def packet(record_path, reference_path):
    record = json.loads(record_path.read_text())
    reference = json.loads(reference_path.read_text())
    if record["slot"]["case"] != reference["case"] or record["slot"]["input_sha256"] != reference["question_sha256"]:
        raise ValueError("Registro y referencia de casos distintos")
    run = record.get("run") or {}
    proposal = recover_proposal(run)
    artifact = run.get("artifact") or {}
    return {"version": SEMANTIC_VERSION, "blind_id": sha(record_path)[:16],
            "run_sha256": sha(record_path), "reference_sha256": sha(reference_path),
            "requirement": reference["question"], "reference_attributes": reference["attributes"],
            "published_tables": list(reference["published_schema"]),
            "reference_fk_roles": [{"source_table": x["source_table_original"],
                                    "source_columns": x["source_columns"],
                                    "target_table": x["target_table_original"],
                                    "target_columns": x["target_columns"], "role": x["role"]}
                                   for x in reference["expected_foreign_keys"]],
            "generated_attributes": (proposal.get("analysis") or {}).get("attributes"),
            "generated_fds": (proposal.get("analysis") or {}).get("functional_dependencies"),
            "generated_tables": proposal.get("tables"),
            "generated_fks": artifact.get("foreign_keys") if run.get("status") == "ok" else None,
            "reviewer": None, "rationale": None,
            "attributes": {}, "tables": {}, "fk_roles": None, "additional_support": {}}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--record", type=Path, required=True)
    parser.add_argument("--reference", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    output = args.output.resolve()
    if output.exists() or not output.is_relative_to((ROOT / "runs/revision-v2").resolve()):
        parser.error("Salida privada nueva bajo V2 obligatoria")
    output.parent.mkdir(parents=True, exist_ok=True)
    atomic_json(output, packet(args.record, args.reference))
    print(json.dumps({"blind_id": sha(args.record)[:16], "output": str(output)}))
