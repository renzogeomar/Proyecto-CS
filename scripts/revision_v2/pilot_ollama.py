"""Proveedor Ollama local para un piloto explícitamente autorizado por --execute."""

import argparse
import csv
import fcntl
import hashlib
import json
import os
import re
import subprocess
import sys
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import urlopen

from monitor_process import FIELDS, sample
from orchestrate import validate_plan
from pilot_scoring import score_run

from modelador.adapters.ollama import Ollama
from modelador.pipeline import design

ROOT = Path(__file__).resolve().parents[2]
CASES = ROOT / "experiments/cases/reference.json"
MONITOR_POLICY = {"min_available_ram_mib": 1024, "max_swap_growth_mib": 512,
                  "consecutive_cycles": 3}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def local_json(path):
    with urlopen("http://127.0.0.1:11434" + path, timeout=5) as response:
        return json.load(response)


def provenance():
    paths = [ROOT / "scripts/revision_v2/pilot_ollama.py", ROOT / "scripts/revision_v2/orchestrate.py",
             ROOT / "src/modelador/evaluation_v2.py", ROOT / "src/modelador/pipeline.py",
             ROOT / "src/modelador/agents.py", CASES]
    status = subprocess.run(["git", "status", "--porcelain"], cwd=ROOT, capture_output=True, text=True, check=True)
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=True)
    return {"files_sha256": {str(p.relative_to(ROOT)): sha(p) for p in paths}, "head": head.stdout.strip(),
            "dirty": bool(status.stdout), "evaluator_version": "2.0.0"}


def cases():
    return {x["id"]: x["requirements"] for x in json.loads(CASES.read_text())}


def build_plan(*, model="deepseek-r1:8b", digest=None, timeout_seconds=600):
    if timeout_seconds not in (600, 1800):
        raise ValueError("Solo se admiten los plazos piloto predefinidos 600 o 1800 s")
    if digest is None:
        tags = local_json("/api/tags").get("models", [])
        matches = [x for x in tags if x["name"] == model]
        if len(matches) != 1:
            raise ValueError("Modelo local ausente o ambiguo")
        digest = matches[0]["digest"]
    if not isinstance(digest, str) or not re.fullmatch(r"(?:sha256:)?[0-9a-f]{64}", digest):
        raise ValueError("Se requiere digest completo")
    requirements = cases()["matricula_universitaria"]
    estimate = (len(requirements.encode()) + 2) // 3 + 1024
    slots = []
    for profile in ("standard", "raw-prefill"):
        for budget in (1536, 8192):
            slots.append({"id": f"deepseek-{profile}-{budget}-single", "case": "matricula_universitaria",
                "model": model, "model_digest": digest, "mode": "single", "profile": profile,
                "thermal": "cold", "input_sha256": hashlib.sha256(requirements.encode()).hexdigest(),
                "prompt_tokens": estimate, "prompt_tokens_method": "utf8_bytes_divided_by_3_plus_1024_estimate",
                "margin_tokens": 512, "run_output_budget": budget * 2,
                "options": {"num_ctx": 16384, "num_predict": budget, "temperature": 0.2,
                            "top_p": 0.9, "seed": 42, "timeout_seconds": timeout_seconds,
                            "think": False, "json_retries": 0}})
    return {"kind": "deepseek_pilot", "status": "pilot_not_scored", "ollama_version": local_json("/api/version")["version"],
            "provenance": provenance(), "slots": slots}


def check_plan(plan):
    validate_plan(plan)
    if plan.get("status") != "pilot_not_scored" or plan.get("provenance") != provenance():
        raise ValueError("Plan de ejemplo, procedencia distinta o código modificado")
    tags = local_json("/api/tags").get("models", [])
    available = {x["name"]: x["digest"] for x in tags}
    if local_json("/api/version")["version"] != plan["ollama_version"]:
        raise ValueError("Versión Ollama distinta del plan")
    for slot in plan["slots"]:
        if available.get(slot["model"]) != slot["model_digest"] or "EXAMPLE" in slot["model_digest"]:
            raise ValueError("Digest local distinto del plan")
        text = cases().get(slot["case"])
        if text is None or hashlib.sha256(text.encode()).hexdigest() != slot["input_sha256"]:
            raise ValueError("Hash de requisito distinto")
        if slot["model"] != "deepseek-r1:8b" or slot["mode"] != "single" or slot["profile"] not in ("standard", "raw-prefill"):
            raise ValueError("Puesto fuera del piloto aprobado")
        if slot["options"]["num_ctx"] != 16384 or slot["options"]["num_predict"] not in (1536, 8192):
            raise ValueError("Presupuesto/contexto fuera del piloto")
        if slot["options"].get("timeout_seconds") not in (600, 1800):
            raise ValueError("Timeout fuera de los plazos piloto definidos")
    if len({slot["options"]["timeout_seconds"] for slot in plan["slots"]}) != 1:
        raise ValueError("Todos los puestos de un plan requieren el mismo timeout")


def ollama_pid():
    values = []
    for path in Path("/proc").iterdir():
        if not path.name.isdigit():
            continue
        try:
            command = (path / "cmdline").read_bytes().split(b"\0")
        except (FileNotFoundError, PermissionError):
            continue
        if len(command) > 1 and Path(command[0].decode(errors="replace")).name == "ollama" and command[1] == b"serve":
            values.append(int(path.name))
    if len(values) != 1:
        raise ValueError("Se requiere un único proceso servidor Ollama")
    return values[0]


@contextmanager
def settings(slot):
    options = slot["options"]
    mode = slot.get("mode", "single")
    values = {"OLLAMA_MODEL": slot["model"], "OLLAMA_CONTEXT_LENGTH": str(options["num_ctx"]),
              "OLLAMA_NUM_PREDICT": str(options["num_predict"]), "OLLAMA_TEMPERATURE": str(options["temperature"]),
              "OLLAMA_TOP_P": str(options["top_p"]), "OLLAMA_SEED": str(options["seed"]),
              "OLLAMA_THINK": "false", "OLLAMA_JSON_RETRIES": str(options["json_retries"]),
              "OLLAMA_MAX_DESIGN_OUTPUT_TOKENS": str(slot["run_output_budget"]),
              "OLLAMA_MAX_DESIGN_SECONDS": str(slot.get("design_timeout_seconds",
                  options["timeout_seconds"] * (4 if mode == "multi" else 2))),
              "OLLAMA_MAX_DESIGN_CALLS": "3" if mode == "multi" else "1",
              "OLLAMA_ANALYST_NUM_PREDICT": str(options["num_predict"]),
              "OLLAMA_DICTIONARY_NUM_PREDICT": str(options["num_predict"]),
              "OLLAMA_CODER_NUM_PREDICT": str(options["num_predict"]),
              "OLLAMA_SINGLE_NUM_PREDICT": str(options["num_predict"]),
              "OLLAMA_DEEPSEEK_PROFILE": "raw-prefill" if slot["profile"] == "raw-prefill" else ""}
    original = {key: os.environ.get(key) for key in values}
    os.environ.update(values)
    try:
        yield
    finally:
        for key, value in original.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def atomic_json(path, value):
    temp = path.with_name(path.name + ".tmp")
    with temp.open("x") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2)
        handle.flush()
        os.fsync(handle.fileno())
    temp.replace(path)


def _memory_pressure():
    values = {}
    for line in Path("/proc/meminfo").read_text().splitlines():
        if line.startswith(("MemAvailable:", "SwapTotal:", "SwapFree:")):
            key, raw = line.split(":", 1)
            values[key] = int(raw.split()[0]) / 1024
    return {"available_ram_mib": values["MemAvailable"],
            "swap_used_mib": values["SwapTotal"] - values["SwapFree"]}


def run_slot(slot, output, *, provider=None, requirements=None, expected=None, monitor_policy=None):
    target = output / (slot["id"] + ".json")
    monitor_path = output / (slot["id"] + "-resources.csv")
    monitor_health_path = output / (slot["id"] + "-monitor-health.json")
    started_path = output / (slot["id"] + "-started.json")
    if target.exists():
        existing = json.loads(target.read_text())
        if existing.get("slot") != slot:
            raise ValueError("Resultado existente incompatible")
        return "existing"
    if started_path.exists() or monitor_path.exists() or monitor_health_path.exists():
        raise ValueError("Puesto previo incompleto: conserva la evidencia y usa otra carpeta")
    atomic_json(started_path, {"slot": slot, "started_utc": datetime.now(timezone.utc).isoformat(),
                               "status": "started_no_result_yet"})
    total_start = time.monotonic()
    with settings(slot):
        client = Ollama(model=slot["model"], url="http://127.0.0.1:11434", timeout=slot["options"]["timeout_seconds"])
        effective = {"ollama_options": getattr(client, "ollama_options", None),
                     "ollama_limits": client.limits(recovery=False) if hasattr(client, "limits") else None}
        if monitor_policy:
            if not isinstance(effective["ollama_options"], dict) or not isinstance(effective["ollama_limits"], dict):
                raise ValueError("El proveedor no expone configuración efectiva")
            budget = effective["ollama_limits"]
            nominal = 1 if slot["mode"] == "single" else 3
            wanted_options = {"num_ctx": slot["options"]["num_ctx"],
                              "num_predict": slot["options"]["num_predict"],
                              "temperature": slot["options"]["temperature"],
                              "top_p": slot["options"]["top_p"], "seed": slot["options"]["seed"],
                              "think": False, "timeout_seconds": slot["options"]["timeout_seconds"]}
            design_seconds = slot.get("design_timeout_seconds",
                                      slot["options"]["timeout_seconds"] * (4 if slot["mode"] == "multi" else 2))
            if (budget["seconds"] != design_seconds or
                    budget["output_tokens"] != slot["run_output_budget"] or
                    budget["agent_output_tokens"] != {role: slot["options"]["num_predict"]
                                                       for role in ("analyst", "dictionary", "coder", "single")} or
                    budget["calls"] != nominal or budget["json_recovery"] or
                    any(effective["ollama_options"].get(key) != value for key, value in wanted_options.items())):
                raise ValueError("Presupuestos efectivos de Ollama distintos del plan")
        pid = ollama_pid()
        stop, cancel, ready = threading.Event(), threading.Event(), threading.Event()
        samples, monitor_info, monitor_errors = [], [], []
        swap_baseline = _memory_pressure()["swap_used_mib"] if monitor_policy else None
        def monitor():
            previous = None
            swap_cycles = missing_cycles = 0
            try:
                while not stop.is_set():
                    batch, previous, info = sample(pid, previous)
                    samples.extend(batch)
                    info["sample_at_monotonic_seconds"] = time.monotonic()
                    monitor_info.append(info)
                    if monitor_policy:
                        memory = _memory_pressure()
                        info["memory_pressure"] = memory
                        missing = (not batch or info.get("processes", 0) < 1 or
                                   any(batch[0].get(field) is None for field in (
                                       "ram_used_global_mib", "vram_used_global_mib",
                                       "gpu_utilization_global_percent", "rss_mib")))
                        missing_cycles = missing_cycles + 1 if missing else 0
                        swap_growth = memory["swap_used_mib"] - swap_baseline
                        swap_cycles = swap_cycles + 1 if swap_growth > monitor_policy["max_swap_growth_mib"] else 0
                        if memory["available_ram_mib"] < monitor_policy["min_available_ram_mib"]:
                            monitor_errors.append("ram_available_below_threshold")
                            cancel.set()
                        if missing and (len(monitor_info) == 1 or missing_cycles >= monitor_policy["consecutive_cycles"]):
                            monitor_errors.append("monitor_coverage_lost")
                            cancel.set()
                        if swap_cycles >= monitor_policy["consecutive_cycles"]:
                            monitor_errors.append("sustained_swap_pressure")
                            cancel.set()
                    ready.set()
                    if cancel.is_set():
                        return
                    stop.wait(0.5)
            except Exception as exc:
                monitor_errors.append(f"monitor_exception:{type(exc).__name__}:{exc}")
                cancel.set()
                ready.set()
        # La preparación (descarga/precarga) se registra aparte del intervalo medido.
        sys.path.insert(0, str(ROOT / "scripts"))
        from measure_ollama import prepare_model
        preparation = {}
        before = time.monotonic()
        try:
            if slot.get("allow_resident_transition"):
                prepare_model(client, slot["thermal"], preparation, allow_transition=True)
            else:
                prepare_model(client, slot["thermal"], preparation)
        except BaseException as exc:
            if monitor_policy:
                atomic_json(target, {"slot": slot, "status": "interrupted" if isinstance(exc, KeyboardInterrupt)
                                      else "incidence", "stage": "preparation", "preparation": preparation,
                                      "preparation_seconds": round(time.monotonic() - before, 3),
                                      "total_seconds": round(time.monotonic() - total_start, 3),
                                      "error": f"{type(exc).__name__}: {exc}", "effective": effective})
            raise
        preparation_seconds = time.monotonic() - before
        effective["residents_before_design"] = preparation.get("residents_before_benchmark")
        effective["warmup_llm_calls"] = int("warmup" in preparation)
        effective["unload_api_calls"] = len(preparation.get("unload", [])) if isinstance(
            preparation.get("unload"), list) else int("unload" in preparation)
        warmup = preparation.get("warmup") or {}
        effective["warmup_total_seconds_reported"] = (
            warmup["total_duration"] / 1_000_000_000 if isinstance(warmup.get("total_duration"), int) else None)
        effective["warmup_load_seconds_reported"] = (
            warmup["load_duration"] / 1_000_000_000 if isinstance(warmup.get("load_duration"), int) else None)
        thread = threading.Thread(target=monitor, daemon=True)
        thread.start()
        started = datetime.now(timezone.utc).isoformat()
        failure = None
        try:
            if monitor_policy and (not ready.wait(10) or cancel.is_set()):
                failure = monitor_errors[0] if monitor_errors else "monitor_no_first_sample"
                result = None
            else:
                result = provider(slot, client) if provider else design(
                    requirements or cases()[slot["case"]], client=client, mode=slot["mode"],
                    retries=0, recover_ollama_json=False, should_cancel=cancel.is_set)
        except KeyboardInterrupt:
            result = None
            failure = "interrupted"
        except Exception as exc:
            result = None
            failure = f"{type(exc).__name__}: {exc}"
        finally:
            stop.set()
            thread.join(timeout=6)
        if thread.is_alive():
            monitor_errors.append("monitor_thread_not_stopped")
        if monitor_errors and failure is None:
            failure = monitor_errors[0]
        cancellation_origin = ("monitor" if monitor_errors else "manual" if failure == "interrupted" or
                               (result or {}).get("status") == "cancelled" else None)
        if cancellation_origin == "monitor" and isinstance(result, dict) and result.get("status") == "cancelled":
            result["cancellation_origin"] = "monitor"
            result["cancellation_reason"] = monitor_errors[0]
            result["error"] = f"Cancelación automática del monitor: {monitor_errors[0]}"
        if not samples and failure is None:
            failure = "monitor_no_samples"
        if monitor_policy:
            try:
                from measure_ollama import request_json
                effective["residents_after_design"] = request_json(client, "/api/ps")["models"]
                residents = effective["residents_after_design"]
                if len(residents) != 1 or residents[0].get("digest") != slot["model_digest"] or residents[0].get("context_length") != slot["options"]["num_ctx"]:
                    failure = failure or "residency_or_context_changed"
            except Exception as exc:
                effective["residency_check_error"] = f"{type(exc).__name__}: {exc}"
                failure = failure or "residency_check_failed"
        if expected is None and requirements is None:
            expected = next(x["expected"] for x in json.loads(CASES.read_text()) if x["id"] == slot["case"])
        if expected is None:
            expected = {}
        metrics_v2 = score_run(result, expected) if isinstance(result, dict) else {"status": "interrupted_or_incident"}
        agent_times = [{"agent": step["agent"], "attempt": step.get("attempt"), "status": step.get("status"),
                        "seconds": step.get("seconds"), "done_reason": (step.get("usage") or {}).get("done_reason"),
                        "prompt_tokens": (step.get("usage") or {}).get("prompt_eval_count"),
                        "output_tokens": (step.get("usage") or {}).get("eval_count")}
                       for step in (result or {}).get("trace", []) if step.get("agent") in ("single", "analyst", "dictionary", "coder")]
        record = {"slot": slot, "started_utc": started, "preparation_seconds": preparation_seconds,
                  "preparation": preparation, "run": result, "monitor_rows": len(samples),
                  "monitor_health": {"cycles": len(monitor_info), "errors": monitor_errors,
                                     "minimum_available_ram_mib": min((x["memory_pressure"]["available_ram_mib"]
                                         for x in monitor_info if "memory_pressure" in x), default=None),
                                     "maximum_swap_used_mib": max((x["memory_pressure"]["swap_used_mib"]
                                         for x in monitor_info if "memory_pressure" in x), default=None)},
                  "effective": effective, "agent_times": agent_times,
                  "design_seconds": (result or {}).get("seconds"),
                  "total_seconds": time.monotonic() - total_start,
                  "metrics_v2": metrics_v2,
                  "cancellation_origin": cancellation_origin,
                  "status": "interrupted" if failure == "interrupted" or (result or {}).get("status") == "cancelled"
                      and not failure else "incidence" if failure else "recorded",
                  "error": failure}
        if monitor_policy:
            atomic_json(monitor_health_path, {"slot": slot["id"], "policy": monitor_policy,
                                              "swap_baseline_mib": swap_baseline,
                                              "cycles": monitor_info, "errors": monitor_errors})
        with monitor_path.open("x", newline="") as handle:
            writer = csv.DictWriter(handle, FIELDS)
            writer.writeheader()
            writer.writerows(samples)
        atomic_json(target, record)
    return "recorded"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--make-plan", type=Path)
    parser.add_argument("--timeout", type=int, default=600, choices=(600, 1800),
                        help="Plazo común por consulta al crear un plan piloto")
    parser.add_argument("--plan", type=Path)
    parser.add_argument("--output", type=Path, default=Path("runs/revision-v2/piloto-real-v2"))
    parser.add_argument("--slot")
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    if args.make_plan:
        target = args.make_plan.resolve()
        if not target.is_relative_to((ROOT / "runs/revision-v2").resolve()) or target.exists():
            parser.error("El plan nuevo debe estar bajo runs/revision-v2 y no existir")
        plan = build_plan(timeout_seconds=args.timeout)
        target.parent.mkdir(parents=True, exist_ok=True)
        atomic_json(target, plan)
        print(json.dumps({"plan": str(target), "slots": len(plan["slots"])}))
        return
    if args.plan is None:
        parser.error("Indica --plan")
    plan = json.loads(args.plan.read_text())
    check_plan(plan)
    if not args.execute:
        print(json.dumps({"status": "dry_run", "slots": [x["id"] for x in plan["slots"]]}))
        return
    if not args.slot:
        parser.error("--execute requiere --slot: solo un puesto por invocación")
    output = args.output.resolve()
    if not output.is_relative_to((ROOT / "runs/revision-v2").resolve()):
        parser.error("Salida fuera de runs/revision-v2")
    output.mkdir(parents=True, exist_ok=True)
    with (output / ".lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        slots = [x for x in plan["slots"] if x["id"] == args.slot]
        if len(slots) != 1:
            parser.error("ID de puesto desconocido")
        plan_target = output / "plan.json"
        if plan_target.exists() and json.loads(plan_target.read_text()) != plan:
            raise ValueError("Plan congelado distinto")
        if not plan_target.exists():
            atomic_json(plan_target, plan)
        try:
            status = run_slot(slots[0], output)
        except (OSError, ValueError, RuntimeError) as exc:
            incident = output / (args.slot + "-incidence.json")
            if not incident.exists():
                atomic_json(incident, {"slot": args.slot, "utc": datetime.now(timezone.utc).isoformat(),
                                       "error_type": type(exc).__name__, "error": str(exc)})
            raise
        print(json.dumps({"slot": args.slot, "status": status}))


if __name__ == "__main__":
    main()
