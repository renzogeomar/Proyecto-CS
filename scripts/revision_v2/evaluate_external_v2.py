"""Puntúa diseños externos archivados tras generación; nunca llama al proveedor."""

import argparse
import hashlib
import json
from pathlib import Path

from pilot_ollama import ROOT, atomic_json
from pilot_scoring import score_run

from modelador.evaluation_v2 import (
    SEMANTIC_VERSION,
    compare_external_v2,
    recover_proposal,
)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def evaluate(record_path, reference_path, alignment_path=None):
    record = json.loads(record_path.read_text())
    reference = json.loads(reference_path.read_text())
    if reference.get("reference_level") != "semantic_v2":
        raise ValueError("Se requiere referencia semántica V2")
    slot = record["slot"]
    if slot["case"] != reference["case"]:
        raise ValueError("Referencia de otro caso")
    if slot["input_sha256"] != reference["question_sha256"]:
        raise ValueError("Requisito del puesto distinto de referencia")
    run = record.get("run") or {}
    proposal = recover_proposal(run)
    artifact = run.get("artifact") or {}
    alignment = None
    if alignment_path:
        alignment = json.loads(alignment_path.read_text())
        if (alignment.get("version") != SEMANTIC_VERSION or
                alignment.get("run_sha256") != sha(record_path) or
                alignment.get("reference_sha256") != sha(reference_path) or
                not alignment.get("reviewer") or not alignment.get("rationale")):
            raise ValueError("Alineación sin versión, procedencia, hashes o justificación vigente")
        if any(field in alignment for field in ("model", "mode", "seed", "seconds", "formal_acceptance")):
            raise ValueError("La alineación incorpora metadatos experimentales ocultables")
    semantic = compare_external_v2(reference, {**proposal,
        "foreign_keys": artifact.get("foreign_keys") if run.get("status") == "ok" else None},
        alignment)
    return {"status": "derived_no_inference", "slot": slot["id"],
            "run_sha256": sha(record_path), "reference_sha256": sha(reference_path),
            "reference_approval_status": reference["adjudication_status"],
            "alignment_sha256": sha(alignment_path) if alignment_path else None,
            "generation_status": run.get("status"), "formal_acceptance": run.get("status") == "ok",
            "literal_metrics": score_run(run, reference), "semantic_metrics": semantic,
            "postgres_status": (run.get("postgres") or {}).get("status", "not_run"),
            "sql_data_status": "not_run"}


def write(record_path, reference_path, output, alignment_path=None):
    output = output.resolve()
    if output.exists() or not output.is_relative_to((ROOT / "runs/revision-v2").resolve()):
        raise ValueError("Salida derivada nueva bajo V2 requerida")
    result = evaluate(record_path, reference_path, alignment_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    atomic_json(output, result)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--record", type=Path, required=True)
    parser.add_argument("--reference", type=Path, required=True)
    parser.add_argument("--alignment", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = write(args.record, args.reference, args.output, args.alignment)
    print(json.dumps({"status": result["semantic_metrics"]["status"], "output": str(args.output)}))
