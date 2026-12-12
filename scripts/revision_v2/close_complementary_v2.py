"""Reanaliza los ocho registros reales sin tocar pilotos ni ejecutar inferencias."""

import argparse
import csv
import hashlib
import json
import statistics
from collections import defaultdict
from pathlib import Path

from complementary_pilot_v2 import ORDER
from pilot_ollama import ROOT, atomic_json
from pilot_scoring import score_run
from reanalyze import verify_v1

FOLDERS = tuple(f"piloto-complementario-real-local-v{x}" for x in range(1, 5))
EXPECTED = {ORDER[0]: "v1", ORDER[1]: "v1", ORDER[2]: "v2", ORDER[3]: "v2",
            ORDER[4]: "v4", ORDER[5]: "v2"}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def classify(record):
    run = record.get("run") or {}
    if record.get("error") == "sustained_swap_pressure":
        return "automatic_monitor_swap"
    if record.get("status") == "interrupted" and run.get("status") == "cancelled":
        return "manual_cancel"
    if run.get("error_code") == "ollama_timeout" or any(
            step.get("error_code") == "ollama_timeout" for step in run.get("trace") or []):
        return "timeout"
    if record.get("status") == "recorded" and run.get("status") == "ok":
        return "accepted"
    return "other_failure"


def resources(path):
    with path.open(newline="") as handle:
        rows = list(csv.DictReader(handle))
    cycles = {row["monotonic_seconds"]: row for row in rows}

    def peak(field, data):
        values = [float(row[field]) for row in data if row.get(field) not in ("", None)]
        return max(values) if values else None

    return {"pid_rows": len(rows), "sampling_instants": len(cycles),
            "ram_global_peak_mib": peak("ram_used_global_mib", cycles.values()),
            "vram_global_peak_mib": peak("vram_used_global_mib", cycles.values()),
            "gpu_global_peak_percent": peak("gpu_utilization_global_percent", cycles.values()),
            "rss_pid_row_peak_mib": peak("rss_mib", rows),
            "gpu_memory_pid_row_peak_mib": peak("gpu_memory_mib", rows),
            "gpu_pid_rows": sum(row.get("gpu_memory_mib") not in ("", None) for row in rows)}


def monitor_stats(cycles, design_seconds):
    times = [x["sample_at_monotonic_seconds"] for x in cycles if "sample_at_monotonic_seconds" in x]
    overhead = [x["overhead_ms"] for x in cycles if isinstance(x.get("overhead_ms"), (int, float))]
    span = max(times) - min(times) if len(times) > 1 else 0
    gaps = [right - left for left, right in zip(times, times[1:])]
    return {"sampling_span_seconds": round(span, 3),
            "sampling_span_over_design_ratio": round(span / design_seconds, 4) if design_seconds else None,
            "maximum_sample_gap_seconds": round(max(gaps), 3) if gaps else None,
            "median_overhead_ms_per_cycle": round(statistics.median(overhead), 3) if overhead else None,
            "total_sample_overhead_seconds": round(sum(overhead) / 1000, 3),
            "sample_overhead_over_design_ratio": round(sum(overhead) / (design_seconds * 1000), 4)
                if design_seconds else None}


def estimate(selected):
    observations = []
    for slot in ORDER:
        item = selected[slot]
        observations.append({"slot": slot, "mode": item["slot_options"]["mode"],
                             "thermal": "warm", "run_status": "ok",
                             "design_seconds": item["design_seconds"],
                             "preparation_seconds": item["preparation_seconds"]})
    for profile in ("standard", "raw-prefill"):
        path = ROOT / "runs/revision-v2/piloto-real-1800" / f"deepseek-{profile}-8192-single.json"
        record = json.loads(path.read_text())
        observations.append({"slot": f"historical-deepseek-{profile}-single", "mode": "single",
                             "thermal": "cold", "run_status": record["run"]["status"],
                             "design_seconds": record["run"]["seconds"],
                             "preparation_seconds": record["preparation_seconds"]})
    design = sum(item["design_seconds"] for item in observations) * 18
    preparation = sum(item["preparation_seconds"] for item in observations) * 18
    return {"method": "earliest_complete_record_per_condition; 18 future slots per profile-mode",
            "observations": observations, "design_hours": round(design / 3600, 4),
            "preparation_hours": round(preparation / 3600, 4),
            "design_plus_preparation_hours": round((design + preparation) / 3600, 4),
            "max_global_design_hours": 72.0, "max_formula": "144*1800/3600",
            "main_designs": 144, "preload_warmup_calls_nominal": 144,
            "llm_design_calls_nominal": 288,
            "postgres_estimate": "unquantified_no_measured_elapsed_times_for_six_ddl",
            "ablation_extra_calls_upper": 144,
            "ablation_estimate": "unquantified_table_only_latency_not_observed",
            "performance_example": {"cases": 3, "profiles": 4, "modes": 2, "thermal_states": 2,
                                    "designs": 48, "max_global_design_hours": 24.0},
            "deepseek_sensitivity_example": {"profiles": 2, "modes": 2, "budgets": 2,
                                             "designs": 8, "max_global_design_hours": 4.0},
            "limitations": ["un único caso por condición", "DeepSeek Single histórico en frío",
                            "estándar Single 8192 fue rechazo formal",
                            "cancelaciones no forman parte del tiempo seleccionado",
                            "latencias de RSchema, SQL, ablación y rendimiento frío desconocidas"]}


def reanalyze(output):
    verify_v1(ROOT)
    output = output.resolve()
    if not output.is_relative_to((ROOT / "runs/revision-v2").resolve()) or output.exists():
        raise ValueError("Destino nuevo bajo V2 obligatorio")
    root = ROOT / "runs/revision-v2"
    ref = next(x["expected"] for x in json.loads((ROOT / "experiments/cases/reference.json").read_text())
               if x["id"] == "matricula_universitaria")
    plan_hashes = {sha(root / folder / "plan.json") for folder in FOLDERS}
    if len(plan_hashes) != 1:
        raise ValueError("Planes distintos entre los cuatro intentos")
    attempts, by_slot, incidents = [], defaultdict(list), []
    for folder in FOLDERS:
        directory = root / folder
        for path in sorted(directory.glob("viabilidad-*.json")):
            if any(part in path.stem for part in ("-started", "-monitor-health", "-incidence")):
                if "-incidence" in path.stem:
                    incidents.append({"source": str(path.relative_to(ROOT)), "sha256": sha(path),
                                      "record": json.loads(path.read_text())})
                continue
            record = json.loads(path.read_text())
            slot = record["slot"]["id"]
            if slot not in ORDER:
                raise ValueError(f"Puesto desconocido: {slot}")
            run = record.get("run") or {}
            score = score_run(run, ref)
            monitor_path = directory / f"{slot}-monitor-health.json"
            monitor = json.loads(monitor_path.read_text())
            item = {"slot": slot, "folder": folder, "source": str(path.relative_to(ROOT)),
                    "sha256": sha(path), "record_status": record["status"],
                    "run_status": run.get("status"), "classification": classify(record),
                    "design_seconds": run.get("seconds"),
                    "preparation_seconds": record.get("preparation_seconds"),
                    "total_seconds": record.get("total_seconds"),
                    "tokens": sum((step.get("usage") or {}).get("eval_count", 0)
                                  for step in run.get("trace") or [] if step.get("agent") in
                                  ("single", "analyst", "dictionary", "coder")),
                    "agent_times": record.get("agent_times"), "score": score,
                    "monitor_cycles": len(monitor["cycles"]), "monitor_errors": monitor["errors"],
                    "monitor_timing": monitor_stats(monitor["cycles"], run.get("seconds")),
                    "minimum_available_ram_mib": record.get("monitor_health", {}).get("minimum_available_ram_mib"),
                    "maximum_swap_used_mib": record.get("monitor_health", {}).get("maximum_swap_used_mib"),
                    "resources": resources(directory / f"{slot}-resources.csv"),
                    "context_effective": [x.get("context_length") for x in
                        record.get("effective", {}).get("residents_after_design", [])],
                    "slot_options": {"mode": record["slot"]["mode"], "profile": record["slot"]["profile"]}}
            attempts.append(item)
            by_slot[slot].append(item)
    if len(attempts) != 8 or len(incidents) != 2 or set(by_slot) != set(ORDER):
        raise ValueError("Se esperaban ocho registros, seis condiciones y dos incidencias externas")
    selected = {}
    for slot in ORDER:
        complete = [x for x in by_slot[slot] if x["classification"] == "accepted" and x["score"]["ddl_compiled"]]
        if not complete:
            raise ValueError(f"Sin diseño completo para {slot}")
        chosen = min(complete, key=lambda x: FOLDERS.index(x["folder"]))
        if chosen["folder"][-2:] != EXPECTED[slot]:
            raise ValueError(f"Selección completa inesperada para {slot}")
        selected[slot] = chosen
    output.mkdir(parents=True)
    atomic_json(output / "registros.json", attempts)
    atomic_json(output / "incidencias.json", incidents)
    atomic_json(output / "seleccion.json", {slot: {"source": x["source"], "sha256": x["sha256"]}
                                             for slot, x in selected.items()})
    atomic_json(output / "estimacion.json", estimate(selected))
    summary = {"plan_sha256": plan_hashes.pop(), "conditions": 6, "attempt_records": 8,
               "complete_selected": len(selected), "manual_cancellations": sum(x["classification"] == "manual_cancel" for x in attempts),
               "automatic_monitor_cancellations": sum(x["classification"] == "automatic_monitor_swap" for x in attempts),
               "incidences_without_inference": len(incidents),
               "selection_rule": "earliest accepted design with compiled DDL per fixed condition, never fastest",
               "pilot_scored_in_quality_campaign": False}
    atomic_json(output / "resumen.json", summary)
    with (output / "registros.csv").open("x", newline="") as handle:
        fields = ("slot", "folder", "record_status", "run_status", "classification", "design_seconds",
                  "preparation_seconds", "total_seconds", "tokens", "monitor_cycles",
                  "minimum_available_ram_mib", "maximum_swap_used_mib")
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows({key: item[key] for key in fields} for item in attempts)
    verify_v1(ROOT)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(reanalyze(args.output), ensure_ascii=False))


if __name__ == "__main__":
    main()
