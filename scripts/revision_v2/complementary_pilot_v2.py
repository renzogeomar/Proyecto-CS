"""Piloto complementario V2: un puesto explícito por invocación, sin campaña."""

import argparse
import fcntl
import hashlib
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from campaign_v2 import MODELS, code_hashes
from monitor_process import global_resources
from orchestrate import validate_plan
from pilot_ollama import (
    CASES,
    MONITOR_POLICY,
    ROOT,
    _memory_pressure,
    atomic_json,
    local_json,
    ollama_pid,
    run_slot,
)

POLICY = MONITOR_POLICY
ORDER = ("viabilidad-qwen4b-single-42", "viabilidad-qwen4b-multi-42",
         "viabilidad-qwen9b-single-42", "viabilidad-qwen9b-multi-42",
         "viabilidad-deepseek-standard-multi-42", "viabilidad-deepseek-raw-multi-42")


def make_plan():
    case = next(x for x in json.loads(CASES.read_text()) if x["id"] == "matricula_universitaria")
    requirement = case["requirements"]
    slots = []
    for configuration in MODELS:
        modes = ("multi",) if configuration.startswith("deepseek") else ("single", "multi")
        model, profile, digest = MODELS[configuration]
        for mode in modes:
            slots.append({"id": f"viabilidad-{configuration}-{mode}-42", "case": case["id"],
                          "model": model, "model_digest": digest, "profile": profile, "mode": mode,
                          "thermal": "warm", "seed": 42,
                          "input_sha256": hashlib.sha256(requirement.encode()).hexdigest(),
                          "prompt_tokens": (len(requirement.encode()) + 2) // 3 + 1024,
                          "margin_tokens": 512, "run_output_budget": 8192 * (3 if mode == "multi" else 1),
                          "options": {"num_ctx": 16384, "num_predict": 8192, "temperature": 0.2,
                                      "top_p": 0.9, "seed": 42, "timeout_seconds": 1800,
                                      "think": False, "json_retries": 0}})
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True,
                          text=True, check=True).stdout.strip()
    return {"kind": "feasibility_pilot", "status": "requires_execute_and_slot",
            "purpose": "comprobar Qwen4B/Qwen9B Single/Multi y DeepSeek estándar/raw Multi",
            "scored_in_main_campaign": False, "git_head": head,
            "code_sha256": code_hashes(), "case_file_sha256": hashlib.sha256(CASES.read_bytes()).hexdigest(),
            "monitor_policy": POLICY, "slots": slots, "design_count": len(slots),
            "nominal_design_calls": sum(1 if x["mode"] == "single" else 3 for x in slots),
            "nominal_warmup_calls": len(slots)}


def check_plan(plan):
    validate_plan(plan)
    canonical = make_plan()
    if plan != canonical or [x["id"] for x in plan["slots"]] != list(ORDER):
        raise ValueError("Plan complementario distinto del código, caso o configuración vigentes")
    return {"status": "verified_static_no_inference", "slots": list(ORDER),
            "nominal_design_calls": 14, "nominal_warmup_calls": 6,
            "code_files": len(plan["code_sha256"]), "git_head": plan["git_head"]}


def check_live(plan, slot_id=None):
    """Solo GET de Ollama y /proc; no descarga, precarga ni inferencia."""
    check_plan(plan)
    tags = {row["name"]: row["digest"] for row in local_json("/api/tags").get("models", [])}
    wanted = {slot["model"]: slot["model_digest"] for slot in plan["slots"]}
    if any(tags.get(model) != digest for model, digest in wanted.items()):
        raise ValueError("Digest local ausente o distinto del plan")
    residents = local_json("/api/ps").get("models", [])
    if slot_id:
        selected = next((x for x in plan["slots"] if x["id"] == slot_id), None)
        if selected is None:
            raise ValueError("ID de puesto desconocido")
        if any(row.get("digest") != selected["model_digest"] for row in residents):
            raise ValueError("Otro modelo está residente; descárgalo antes de medir este puesto")
    memory = _memory_pressure()
    resources = global_resources()
    if memory["available_ram_mib"] < plan["monitor_policy"]["min_available_ram_mib"]:
        raise ValueError("RAM disponible insuficiente antes de la precarga")
    if resources["vram_used_global_mib"] is None or resources["gpu_utilization_global_percent"] is None:
        raise ValueError("Monitor GPU/VRAM no disponible antes de la precarga")
    return {"status": "verified_live_no_inference", "ollama_version": local_json("/api/version")["version"],
            "ollama_server_pid": ollama_pid(), "digests": wanted,
            "residents_before_setup": residents, "memory_before_setup": memory,
            "global_resources_before_setup": resources,
            "context_effective": "se verifica después de la precarga con /api/ps"}


def _incident(output, slot_id, exc):
    path = output / f"{slot_id}-incidence-{uuid4().hex}.json"
    atomic_json(path, {"slot": slot_id, "utc": datetime.now(timezone.utc).isoformat(),
                       "error_type": type(exc).__name__, "error": str(exc),
                       "status": "interrupted" if isinstance(exc, KeyboardInterrupt) else "incidence"})
    return path


def execute_slot(plan, slot_id, output, *, authorized=False, verify_live=True, runner=run_slot):
    if not authorized or not slot_id:
        raise ValueError("Se requiere autorización explícita --execute y --slot")
    check_plan(plan)
    slot = next((x for x in plan["slots"] if x["id"] == slot_id), None)
    if slot is None:
        raise ValueError("ID fuera de los seis puestos del piloto complementario")
    output = output.resolve()
    allowed = (ROOT / "runs/revision-v2").resolve()
    if not output.is_relative_to(allowed) or not output.name.startswith("piloto-complementario-real-"):
        raise ValueError("La salida debe ser una carpeta nueva piloto-complementario-real-* bajo V2")
    if output.exists() and not (output / "plan.json").exists():
        raise ValueError("Carpeta existente sin plan congelado; elige una nueva")
    output.mkdir(parents=True, exist_ok=True)
    with (output / ".lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        plan_target = output / "plan.json"
        if plan_target.exists() and json.loads(plan_target.read_text()) != plan:
            raise ValueError("Plan congelado distinto; no reanudar ni sobrescribir")
        if not plan_target.exists():
            atomic_json(plan_target, plan)
        target = output / f"{slot_id}.json"
        if target.exists():
            record = json.loads(target.read_text())
            if record.get("slot") != slot:
                raise ValueError("Resultado existente incompatible")
            return {"slot": slot_id, "status": "existing", "record_status": record.get("status")}
        if any(output.glob(f"{slot_id}-incidence-*.json")):
            raise ValueError("Puesto con incidencia previa sin resultado; conserva la evidencia y usa otra carpeta")
        if (output / f"{slot_id}-started.json").exists():
            raise ValueError("Puesto interrumpido sin resultado; conserva la evidencia y usa otra carpeta")
        try:
            live = check_live(plan, slot_id) if verify_live else {"status": "test_without_live_ollama"}
            status = runner(slot, output, monitor_policy=plan["monitor_policy"])
            return {"slot": slot_id, "status": status, "live_check": live["status"]}
        except BaseException as exc:
            path = _incident(output, slot_id, exc)
            if isinstance(exc, KeyboardInterrupt):
                return {"slot": slot_id, "status": "interrupted", "incident": str(path)}
            raise


def estimate_duration(output):
    """Extrapolación descriptiva: 18 diseños por configuración/arquitectura."""
    observations = []
    slots = {slot["id"]: slot for slot in make_plan()["slots"]}
    for slot_id in ORDER:
        path = output / f"{slot_id}.json"
        if not path.exists():
            continue
        record = json.loads(path.read_text())
        run = record.get("run") or {}
        observations.append({"slot": slot_id, "model": slots[slot_id]["model"],
                             "profile": slots[slot_id]["profile"], "architecture": slots[slot_id]["mode"],
                             "thermal": "warm", "record_status": record.get("status"),
                             "run_status": run.get("status"), "design_seconds": run.get("seconds"),
                             "preparation_seconds": record.get("preparation_seconds"),
                             "agent_seconds": record.get("agent_times", []),
                             "projected_18_design_seconds": round(run["seconds"] * 18, 3)
                                 if isinstance(run.get("seconds"), (int, float)) else None})
    for profile in ("standard", "raw-prefill"):
        path = ROOT / "runs/revision-v2/piloto-real-1800" / f"deepseek-{profile}-8192-single.json"
        if path.exists():
            record = json.loads(path.read_text())
            run = record["run"]
            observations.append({"slot": f"historical-deepseek-{profile}-single",
                                 "model": "deepseek-r1:8b", "profile": profile,
                                 "architecture": "single", "thermal": "cold",
                                 "record_status": record.get("status"), "run_status": run.get("status"),
                                 "design_seconds": run.get("seconds"),
                                 "preparation_seconds": record.get("preparation_seconds"),
                                 "agent_seconds": [], "projected_18_design_seconds": round(run["seconds"] * 18, 3)})
    complete = all(any(x["slot"] == slot_id for x in observations) for slot_id in ORDER)
    numeric = [x["projected_18_design_seconds"] for x in observations if x["projected_18_design_seconds"] is not None]
    status = ("partial_missing_complementary_slots" if not complete else
              "insufficient_durations" if len(numeric) != 8 else "complete_descriptive_only")
    return {"status": status,
            "quality_campaign_slots": 144, "not_quality_results": True,
            "observations": observations,
            "naive_total_design_seconds": round(sum(numeric), 3) if len(numeric) == 8 and complete else None,
            "limitations": ["un caso histórico por configuración y arquitectura",
                            "DeepSeek Single observado en frío y los seis complementarios en caliente",
                            "fallos y rechazos son tiempos censurados, no latencia de éxito",
                            "excluye cargas, warmups, PostgreSQL, pausas y variación de casos externos"]}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--make-plan", type=Path)
    parser.add_argument("--plan", type=Path)
    parser.add_argument("--check", action="store_true", help="Comprueba Ollama con solicitudes GET, sin inferir")
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--slot")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--estimate", type=Path, help="Lee resultados existentes; no infiere")
    parser.add_argument("--estimate-output", type=Path)
    args = parser.parse_args(argv)
    if args.make_plan:
        target = args.make_plan.resolve()
        if not target.is_relative_to((ROOT / "runs/revision-v2").resolve()) or target.exists():
            parser.error("El plan debe tener destino nuevo bajo V2")
        target.parent.mkdir(parents=True, exist_ok=True)
        plan = make_plan()
        atomic_json(target, plan)
        print(json.dumps({"plan": str(target), "slots": len(plan["slots"]),
                          "nominal_design_calls": plan["nominal_design_calls"],
                          "nominal_warmup_calls": plan["nominal_warmup_calls"]}))
        return
    if args.estimate:
        summary = estimate_duration(args.estimate)
        if args.estimate_output:
            target = args.estimate_output.resolve()
            if not target.is_relative_to((ROOT / "runs/revision-v2").resolve()) or target.exists():
                parser.error("Estimación a archivo nuevo bajo V2")
            target.parent.mkdir(parents=True, exist_ok=True)
            atomic_json(target, summary)
        print(json.dumps(summary, ensure_ascii=False))
        return
    if args.plan is None:
        parser.error("Se requiere --plan")
    plan = json.loads(args.plan.read_text())
    if not args.execute:
        try:
            result = check_live(plan, args.slot) if args.check else check_plan(plan)
        except (OSError, RuntimeError, ValueError) as exc:
            parser.exit(1, json.dumps({"status": "blocked", "error": f"{type(exc).__name__}: {exc}"},
                                      ensure_ascii=False) + "\n")
        print(json.dumps(result, ensure_ascii=False))
        return
    if not args.slot or not args.output:
        parser.error("--execute requiere exactamente --slot y --output")
    try:
        result = execute_slot(plan, args.slot, args.output, authorized=True)
    except (OSError, RuntimeError, ValueError) as exc:
        parser.exit(1, json.dumps({"status": "blocked", "slot": args.slot,
                                  "error": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False) + "\n")
    print(json.dumps(result, ensure_ascii=False))
    if result["status"] == "interrupted":
        raise SystemExit(130)


if __name__ == "__main__":
    main()
