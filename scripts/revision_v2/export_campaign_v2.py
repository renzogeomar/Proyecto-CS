"""Exporta registros V2 sin seleccionar retrospectivamente el mejor intento."""

import argparse
import csv
import hashlib
import json
from collections import Counter
from pathlib import Path

from pilot_ollama import ROOT, atomic_json

FIELDS = ("slot", "case", "configuration", "mode", "seed", "source", "sha256", "record_status",
          "generation_status", "accepted_design", "semantic_status", "fd_status", "fk_status",
          "postgres_status", "sql_data_status", "design_seconds", "monitor_errors")


def export(plan_path, inputs, output):
    output = output.resolve()
    if output.exists() or not output.is_relative_to((ROOT / "runs/revision-v2").resolve()):
        raise ValueError("Destino nuevo bajo V2 obligatorio")
    plan = json.loads(plan_path.read_text())
    wanted = {slot["id"]: slot for slot in plan["slots"]}
    rows = []
    for folder in inputs:
        for path in sorted(folder.rglob("*.json")):
            record = json.loads(path.read_text())
            slot = record.get("slot")
            if not isinstance(slot, dict) or slot.get("id") not in wanted or path.stem != slot["id"]:
                continue
            if slot != wanted[slot["id"]]:
                raise ValueError(f"Puesto alterado en {path}")
            run = record.get("run") or {}
            metrics = record.get("metrics_v2") or {}
            semantic_path = path.with_name(path.stem + "-semantic.json")
            semantic = json.loads(semantic_path.read_text()) if semantic_path.exists() else {}
            semantic_metrics = semantic.get("semantic_metrics") or metrics.get("external_semantic") or {}
            sql_path = path.with_name(path.stem + "-sql.json")
            sql_result = json.loads(sql_path.read_text()) if sql_path.exists() else {}
            rows.append({"slot": slot["id"], "case": slot["case"],
                         "configuration": slot["configuration"], "mode": slot["mode"],
                         "seed": slot["seed"], "source": str(path.relative_to(ROOT)),
                         "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                         "record_status": record.get("status"), "generation_status": run.get("status"),
                         "accepted_design": metrics.get("accepted_design"),
                         "semantic_status": semantic_metrics.get("status", "not_evaluated"),
                         "fd_status": (metrics.get("fd") or {}).get("status"),
                         "fk_status": (metrics.get("fk") or {}).get("status"),
                         "postgres_status": sql_result.get("passed", "not_run"),
                         "sql_data_status": sql_result.get("data_status", "not_run"),
                         "design_seconds": run.get("seconds"),
                         "monitor_errors": ";".join((record.get("monitor_health") or {}).get("errors") or [])})
    output.mkdir(parents=True)
    with (output / "attempts.csv").open("x", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    counts = Counter(row["slot"] for row in rows)
    summary = {"planned_slots": len(wanted), "recorded_attempts": len(rows),
               "distinct_slots_with_records": len(counts),
               "slots_without_records": sorted(set(wanted) - set(counts)),
               "slots_with_multiple_records": {slot: n for slot, n in counts.items() if n > 1},
               "accepted_records": sum(row["accepted_design"] is True for row in rows),
               "semantic_pending_records": sum(str(row["semantic_status"]).startswith("pending") for row in rows),
               "status": "descriptive_attempt_export_not_quality_conclusion"}
    atomic_json(output / "summary.json", summary)
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--inputs", type=Path, nargs="+", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(export(args.plan, args.inputs, args.output)))
