"""Reanaliza cuatro puestos cerrados; no escribe en sus JSON ni CSV originales."""

import argparse
import csv
import hashlib
import json
from pathlib import Path

from pilot_scoring import score_run
from reanalyze import verify_v1
from summarize_pilot import summarize

from modelador.core import closure, parse_fds
from modelador.evaluation_v2 import recover_proposal

ROOT = Path(__file__).resolve().parents[2]
SLOTS = ("deepseek-standard-1536-single", "deepseek-standard-8192-single",
         "deepseek-raw-prefill-1536-single", "deepseek-raw-prefill-8192-single")


def reanalyze(input_dir, output):
    verify_v1(ROOT)
    prior = ROOT / "runs/revision-v2/reanalisis-v1/sha256_salida.json"
    hashes = json.loads(prior.read_text())["files"]
    if len(hashes) != 8 or any(hashlib.sha256((prior.parent / name).read_bytes()).hexdigest() != value
                              for name, value in hashes.items()):
        raise ValueError("Reanálisis V2 2.0.0 alterado")
    output = output.resolve()
    if not output.is_relative_to((ROOT / "runs/revision-v2").resolve()) or output.exists():
        raise ValueError("Destino nuevo bajo runs/revision-v2 obligatorio")
    expected = next(x["expected"] for x in json.loads((ROOT / "experiments/cases/reference.json").read_text())
                    if x["id"] == "matricula_universitaria")
    resource = {x["slot"]: x for x in summarize(input_dir)}
    rows, details = [], {}
    for slot in SLOTS:
        path = input_dir / (slot + ".json")
        raw = path.read_bytes()
        record = json.loads(raw)
        run = record["run"]
        score = score_run(run, expected)
        proposal = recover_proposal(run)
        rules = proposal["analysis"].get("functional_dependencies") if proposal["analysis"] else None
        closures = None
        if rules is not None:
            closures = {"reference": sorted(closure({"course_id"}, parse_fds(expected["functional_dependencies"], expected["attributes"]))),
                        "inferred": sorted(closure({"course_id"}, parse_fds(rules, expected["attributes"]))) }
        details[slot] = {"source": str(path.resolve().relative_to(ROOT)), "source_sha256": hashlib.sha256(raw).hexdigest(),
                         "score": score, "course_id_closures": closures, "resources": resource[slot]}
        rows.append({"slot": slot, "record_status": record["status"], "run_status": run["status"],
                     "proposal_status": score["proposal_status"], "accepted_design": score["accepted_design"],
                     "formal_rejection": score["formal_rejection"], "fd_status": score["fd"]["status"],
                     "fd_literal_precision": score["fd"].get("literal_precision"),
                     "fd_literal_recall": score["fd"].get("literal_recall"),
                     "fd_entailment_precision": score["fd"].get("entailment_precision"),
                     "fd_entailment_recall": score["fd"].get("entailment_recall"),
                     "fd_equivalent": score["fd"].get("equivalent"),
                     "local_3nf": score["local_audit"].get("valid_3nf"),
                     "local_lossless": score["local_audit"].get("lossless_join"),
                     "ddl_compiled": score["ddl_compiled"], "source_sha256": details[slot]["source_sha256"]})
    raw_a = json.loads((input_dir / (SLOTS[2] + ".json")).read_text())["run"]["artifact"]
    raw_b = json.loads((input_dir / (SLOTS[3] + ".json")).read_text())["run"]["artifact"]
    summary = {"slots": len(rows), "accepted": sum(x["accepted_design"] for x in rows),
               "formal_rejections": sum(x["formal_rejection"] for x in rows),
               "generation_failures": sum(x["proposal_status"] == "absent" for x in rows),
               "raw_artifacts_identical": raw_a == raw_b,
               "raw_artifact_sha256": hashlib.sha256(json.dumps(raw_a, sort_keys=True).encode()).hexdigest(),
               "source_sha256": {slot: details[slot]["source_sha256"] for slot in SLOTS}}
    output.mkdir(parents=True)
    (output / "detalle.json").write_text(json.dumps(details, indent=2, ensure_ascii=False) + "\n")
    (output / "resumen.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n")
    with (output / "puestos.csv").open("x", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    verify_v1(ROOT)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=ROOT / "runs/revision-v2/piloto-real-1800")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(reanalyze(args.input, args.output), ensure_ascii=False))


if __name__ == "__main__":
    main()
