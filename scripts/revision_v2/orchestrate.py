"""Orquestador V2 aislado: plan verificable y ejecución con proveedor inyectado."""

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

QUALITY_SEEDS = (11, 42, 73)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def validate_plan(plan):
    ids = [slot["id"] for slot in plan["slots"]]
    if len(ids) != len(set(ids)) or any("/" in x or ".." in x for x in ids):
        raise ValueError("ID duplicados o inseguros")
    if plan["kind"] not in ("quality", "performance", "deepseek_pilot", "feasibility_pilot"):
        raise ValueError("Bloque desconocido")
    for slot in plan["slots"]:
        if slot["options"]["num_ctx"] <= slot["options"]["num_predict"] + slot["prompt_tokens"] + slot["margin_tokens"]:
            raise ValueError(f"Contexto insuficiente en {slot['id']}")
        if slot["options"]["num_predict"] > slot["run_output_budget"]:
            raise ValueError(f"Presupuesto agregado insuficiente en {slot['id']}")
        if "design_timeout_seconds" in slot and (not isinstance(slot["design_timeout_seconds"], int)
                                                   or slot["design_timeout_seconds"] < 1):
            raise ValueError(f"Presupuesto global inválido en {slot['id']}")
        if not slot.get("model_digest") or not slot.get("input_sha256"):
            raise ValueError(f"Falta digest o hash de entrada en {slot['id']}")


def execute(plan, output, provider=None, *, dry_run=True):
    validate_plan(plan)
    output = output.resolve()
    if not output.is_relative_to(Path("runs/revision-v2").resolve()):
        raise ValueError("Salida fuera de runs/revision-v2")
    if dry_run:
        return {"kind": plan["kind"], "slots": len(plan["slots"]), "status": "dry_run", "ids": [x["id"] for x in plan["slots"]]}
    if provider is None:
        raise ValueError("Proveedor explícito obligatorio; no se infiere por defecto")
    output.mkdir(parents=True, exist_ok=True)
    manifest = output / "plan.json"
    frozen = json.dumps(plan, sort_keys=True, ensure_ascii=False)
    if manifest.exists() and manifest.read_text() != frozen:
        raise ValueError("Plan distinto al de la ejecución previa")
    if not manifest.exists():
        manifest.write_text(frozen)
    completed = 0
    for slot in plan["slots"]:
        target = output / f"{slot['id']}.json"
        if target.exists():
            completed += 1
            continue
        started = datetime.now(timezone.utc).isoformat()
        try:
            response = provider(slot)
            status, error = "recorded", None
        except Exception as exc:
            response, status, error = None, "error", f"{type(exc).__name__}: {exc}"
        record = {"id": slot["id"], "started_utc": started, "finished_utc": datetime.now(timezone.utc).isoformat(),
                  "status": status, "error": error, "options": slot["options"], "model_digest": slot["model_digest"],
                  "input_sha256": slot["input_sha256"], "response": response}
        with target.open("x") as handle:
            json.dump(record, handle, ensure_ascii=False)
        completed += 1
    return {"kind": plan["kind"], "slots": len(plan["slots"]), "completed": completed}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=Path("runs/revision-v2/orchestrator-dry-run"))
    args = parser.parse_args()
    print(json.dumps(execute(json.loads(args.plan.read_text()), args.output), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
