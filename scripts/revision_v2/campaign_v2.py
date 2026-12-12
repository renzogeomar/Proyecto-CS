"""Campaña candidata V2: genera 144 puestos; ejecución cerrada hasta aprobación explícita."""

import argparse
import fcntl
import hashlib
import json
from pathlib import Path
from uuid import uuid4

from evaluate_external_v2 import evaluate as evaluate_external_record
from evaluate_external_v2 import write as write_external_record
from monitor_process import global_resources
from pilot_ollama import (
    MONITOR_POLICY,
    ROOT,
    _memory_pressure,
    atomic_json,
    local_json,
    run_slot,
)
from select_rschema import load
from sql_data_checks import run_checks

from modelador.evaluation_v2 import SEMANTIC_VERSION, VERSION, baseline

MODELS = {"qwen4b": ("qwen3.5:4b", None, "d8b0f5e9760cd1682034f292d7ef72ec46f432149be0df7574bf2d6e92e38c04"),
          "qwen9b": ("qwen3.5:9b", None, "56671c2ab9385f9cfcb404638e32cd62d88e3501d44822208363c010179a3c90"),
          "deepseek-standard": ("deepseek-r1:8b", "standard", "6995872bfe4c521a67b32da386cd21d5c6e819b6e0d62f79f64ec83be99f5763"),
          "deepseek-raw": ("deepseek-r1:8b", "raw-prefill", "6995872bfe4c521a67b32da386cd21d5c6e819b6e0d62f79f64ec83be99f5763")}
PROTOCOL = ROOT / "docs/revision-articulo/PROTOCOLO_EXPERIMENTAL_DEFINITIVO_V2.md"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def code_hashes():
    paths = sorted((ROOT / "src/modelador").rglob("*.py")) + sorted((ROOT / "scripts/revision_v2").glob("*.py"))
    paths += [ROOT / "scripts/measure_ollama.py", ROOT / "experiments/cases/reference.json",
              ROOT / "experiments/revision_v2/sql_fixtures_raw_uuid.json", ROOT / "pyproject.toml"]
    return {str(path.relative_to(ROOT)): sha(path) for path in paths}


def _private_selected_questions(selection):
    """Copia local verificada; el JSONL original vuelve a exigirse al ejecutar."""
    cards = ROOT / "runs/revision-v2/rschema-candidatos-v2/fichas_privadas"
    questions = {}
    for case in selection:
        card = (cards / f"{case}.md").read_text()
        questions[case] = card.split("## Requisito original\n\n", 1)[1].split(
            "\n\n## Catálogo original", 1)[0]
    return questions


def make_candidate(schemas_path, selection_path):
    selection = json.loads(selection_path.read_text())["selection"]["six"]
    if len(selection) != 6 or len(set(selection)) != 6:
        raise ValueError("Se requieren seis casos distintos")
    if schemas_path is None:
        questions = _private_selected_questions(selection)
        source_hash = json.loads(selection_path.read_text())["source_sha256"]["annotation.jsonl"]
    else:
        schemas = load(schemas_path)
        questions = {case: schemas[case]["question"] for case in selection}
        source_hash = sha(schemas_path)
    slots = []
    for case in selection:
        text = questions[case]
        if not isinstance(text, str) or not text.strip():
            raise ValueError("Requisito original vacío")
        for configuration, (model, profile, model_digest) in MODELS.items():
            for mode in ("single", "multi"):
                for seed in (11, 42, 73):
                    slots.append({"id": f"{case}-{configuration}-{mode}-{seed}", "case": case,
                        "configuration": configuration, "model": model, "model_digest": model_digest,
                        "mode": mode, "profile": profile, "thermal": "warm", "seed": seed,
                        "input_sha256": hashlib.sha256(text.encode()).hexdigest(),
                        "prompt_tokens": (len(text.encode()) + 2) // 3 + 1024,
                        "prompt_tokens_method": "estimate_utf8_bytes_divided_by_3_plus_1024",
                        "margin_tokens": 512, "run_output_budget": 8192 * (3 if mode == "multi" else 1),
                        "design_timeout_seconds": 1800,
                        "allow_resident_transition": True,
                        "options": {"num_ctx": 16384, "num_predict": 8192,
                                    "timeout_seconds": 1800, "temperature": 0.2, "top_p": 0.9,
                                    "seed": seed, "think": False, "json_retries": 0}})
    plan = {"kind": "quality", "status": "blocked_pending_adjudication_and_approval", "scored": False,
            "design_count": len(slots), "selection_manifest_sha256": sha(selection_path),
            "schemas_sha256": source_hash, "code_sha256": code_hashes(),
            "monitor_policy": MONITOR_POLICY,
            "protocol_sha256": sha(PROTOCOL) if PROTOCOL.exists() else None,
            "evaluator_version": VERSION, "semantic_evaluator_version": SEMANTIC_VERSION,
            "reference_status": "not_adjudicated",
            "options_status": "candidate_pending_researcher_protocol_approval", "slots": slots}
    if len(slots) != 144 or len({slot["id"] for slot in slots}) != 144:
        raise ValueError("La matriz candidata no tiene 144 puestos únicos")
    return plan


def validate_ready(plan, approval_path, schemas_path, references_dir):
    if plan.get("status") != "ready_after_human_approval" or plan.get("design_count") != 144:
        raise ValueError("Plan candidato bloqueado")
    if plan.get("reference_status") != "researcher_reviewed" or plan.get("options_status") != "pilot_verified":
        raise ValueError("Referencias o configuración sin cerrar")
    if plan.get("monitor_policy") != MONITOR_POLICY:
        raise ValueError("Política de seguridad del monitor distinta del plan")
    if len(plan.get("slots", [])) != 144 or len({x["id"] for x in plan["slots"]}) != 144:
        raise ValueError("Matriz de puestos alterada")
    if (plan.get("evaluator_version") != VERSION or
            plan.get("semantic_evaluator_version") != SEMANTIC_VERSION or
            plan.get("code_sha256") != code_hashes()):
        raise ValueError("Código o evaluador distinto del plan")
    if sha(schemas_path) != plan["schemas_sha256"]:
        raise ValueError("JSONL de requisitos distinto")
    selection = ROOT / "runs/revision-v2/rschema-candidatos-v2/manifest.json"
    if sha(selection) != plan.get("selection_manifest_sha256") or [x["case"] for x in plan["slots"][::24]] != json.loads(selection.read_text())["selection"]["six"]:
        raise ValueError("Selección externa distinta")
    if not PROTOCOL.exists() or plan.get("protocol_sha256") != sha(PROTOCOL):
        raise ValueError("Protocolo definitivo alterado o ausente")
    if plan["slots"] != make_candidate(schemas_path, selection)["slots"]:
        raise ValueError("Puestos o parámetros distintos del protocolo candidato")
    approval = json.loads(approval_path.read_text())
    if not approval.get("authorized") or approval.get("plan_sha256") != hashlib.sha256(
            json.dumps(plan, sort_keys=True).encode()).hexdigest():
        raise ValueError("Autorización humana explícita o hash de plan ausente")
    expected_cases = {slot["case"] for slot in plan["slots"]}
    if set(plan.get("reference_sha256", {})) != expected_cases:
        raise ValueError("Referencias adjudicadas incompletas")
    refs = {}
    for case, expected_hash in plan["reference_sha256"].items():
        path = references_dir / f"{case}.json"
        if sha(path) != expected_hash:
            raise ValueError("Referencia adjudicada alterada")
        refs[case] = json.loads(path.read_text())
        if refs[case].get("adjudication_status") != "approved_by_researcher":
            raise ValueError("Referencia sin revisión explícita del investigador")
        if refs[case].get("reference_level") != "semantic_v2":
            raise ValueError("Referencia sin identidades semánticas revisadas")
        if not all(key in refs[case] for key in ("attributes", "functional_dependencies", "expected_foreign_keys",
                                                  "expected_primary_keys", "expected_table_count")):
            raise ValueError("Referencia adjudicada incompleta")
        if any(not all(key in item for key in ("source_key", "target_key", "source_columns", "target_columns", "role"))
               for item in refs[case]["expected_foreign_keys"]):
            raise ValueError("FK externa sin extremos y roles explícitos")
    tags = {x["name"]: x["digest"] for x in local_json("/api/tags")["models"]}
    for slot in plan["slots"]:
        if tags.get(slot["model"]) != slot["model_digest"]:
            raise ValueError("Digest de modelo distinto")
        if slot["options"].get("json_retries") != 0:
            raise ValueError("Los reintentos JSON cambian el protocolo")
        if slot.get("design_timeout_seconds") != 1800 or slot["options"].get("timeout_seconds") != 1800:
            raise ValueError("Presupuesto global o por consulta distinto del protocolo")
        if slot.get("allow_resident_transition") is not True:
            raise ValueError("Cambio secuencial de modelo no habilitado en el plan")
    return refs


def check_monitor_preflight():
    """Comprueba recursos antes de precargar; no inicia inferencia."""
    memory = _memory_pressure()
    resources = global_resources()
    if memory["available_ram_mib"] < MONITOR_POLICY["min_available_ram_mib"]:
        raise ValueError("RAM disponible insuficiente antes de la precarga")
    if resources["vram_used_global_mib"] is None or resources["gpu_utilization_global_percent"] is None:
        raise ValueError("Monitor GPU/VRAM no disponible antes de la precarga")
    return {"memory_before_setup": memory, "global_resources_before_setup": resources,
            "monitor_policy": MONITOR_POLICY}


def execute(plan, output, schemas_path, references_dir, approval_path, *, selected_id=None, block=None):
    from orchestrate import validate_plan

    validate_plan(plan)
    refs = validate_ready(plan, approval_path, schemas_path, references_dir)
    schemas = load(schemas_path)
    output = output.resolve()
    if not output.is_relative_to((ROOT / "runs/revision-v2").resolve()) or (output.exists() and not (output / "plan.json").exists()):
        raise ValueError("Destino nuevo o reanudación válida bajo V2 requerida")
    output.mkdir(parents=True, exist_ok=True)
    chosen = [slot for slot in plan["slots"] if (slot["id"] == selected_id or
              block is not None and slot["case"] == block)]
    if not chosen or (selected_id and len(chosen) != 1):
        raise ValueError("Selecciona un ID único o un bloque de caso")
    with (output / ".lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        target = output / "plan.json"
        if target.exists() and json.loads(target.read_text()) != plan:
            raise ValueError("Plan de reanudación distinto")
        if not target.exists():
            atomic_json(target, plan)
        for case in sorted({slot["case"] for slot in chosen}):
            baseline_target = output / f"baseline-{case}.json"
            if not baseline_target.exists():
                atomic_json(baseline_target, {"case": case, "reference_sha256": plan["reference_sha256"][case],
                                              "status": "deterministic_oracle_not_llm", "result": baseline(refs[case])})
        results = []
        for slot in chosen:
            requirements = schemas[slot["case"]]["question"]
            if hashlib.sha256(requirements.encode()).hexdigest() != slot["input_sha256"]:
                raise ValueError("Requisito alterado")
            record_path = output / (slot["id"] + ".json")
            if not record_path.exists():
                preflight_path = output / (slot["id"] + "-monitor-preflight.json")
                if preflight_path.exists() or any(output.glob(slot["id"] + "-preflight-incidence-*.json")):
                    raise ValueError("Comprobación previa incompleta; conserva la evidencia y usa otra carpeta")
                try:
                    atomic_json(preflight_path, {"slot": slot["id"], **check_monitor_preflight()})
                except Exception as exc:
                    atomic_json(output / (slot["id"] + f"-preflight-incidence-{uuid4().hex}.json"),
                                {"slot": slot["id"], "stage": "monitor_preflight", "status": "incidence",
                                 "error": f"{type(exc).__name__}: {exc}"})
                    raise
            result = run_slot(slot, output, requirements=requirements, expected=refs[slot["case"]],
                              monitor_policy=MONITOR_POLICY)
            results.append((slot["id"], result))
            if result in ("recorded", "existing"):
                record_path = output / (slot["id"] + ".json")
                reference_path = references_dir / f"{slot['case']}.json"
                semantic_path = output / (slot["id"] + "-semantic.json")
                if semantic_path.exists():
                    current = evaluate_external_record(record_path, reference_path)
                    if json.loads(semantic_path.read_text()) != current:
                        raise ValueError("Evaluación posterior existente distinta; conservar y revisar")
                else:
                    write_external_record(record_path, reference_path, semantic_path)
                recorded = json.loads(record_path.read_text())
                ddl = ((recorded.get("run") or {}).get("artifact") or {}).get("ddl")
                sql_target = output / (slot["id"] + "-sql.json")
                if ddl and not sql_target.exists():
                    try:
                        # Solo comprueba el DDL. Los datos requieren fixtures compatibles
                        # con los nombres y tipos efectivos de cada diseño.
                        sql_result = run_checks("modelador_revision_v2_lab", ddl, [])
                        sql_result["data_status"] = "not_run_requires_design_specific_fixture"
                    except Exception as exc:
                        sql_result = {"passed": False, "data_status": "not_run", "error": f"{type(exc).__name__}: {exc}"}
                    atomic_json(sql_target, sql_result)
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--schemas", type=Path)
    parser.add_argument("--selection", type=Path, default=ROOT / "runs/revision-v2/rschema-candidatos-v2/manifest.json")
    parser.add_argument("--make-candidate", type=Path)
    parser.add_argument("--plan", type=Path)
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--approval", type=Path)
    parser.add_argument("--references-dir", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--slot")
    parser.add_argument("--block")
    args = parser.parse_args()
    if args.make_candidate:
        target = args.make_candidate.resolve()
        if not target.is_relative_to((ROOT / "runs/revision-v2").resolve()) or target.exists():
            parser.error("Plan candidato nuevo bajo V2 requerido")
        plan = make_candidate(args.schemas, args.selection)
        target.parent.mkdir(parents=True, exist_ok=True)
        atomic_json(target, plan)
        print(json.dumps({"status": plan["status"], "slots": len(plan["slots"])}))
        return
    if args.plan is None:
        parser.error("Indica --plan")
    plan = json.loads(args.plan.read_text())
    if not args.execute:
        print(json.dumps({"status": plan["status"], "slots": len(plan["slots"])}))
        return
    if args.schemas is None:
        parser.error("--execute requiere --schemas con el JSONL original verificado")
    if not all((args.approval, args.references_dir, args.output)) or bool(args.slot) == bool(args.block):
        parser.error("--execute requiere aprobación, referencias, salida y exactamente --slot o --block")
    print(json.dumps(execute(plan, args.output, args.schemas, args.references_dir, args.approval,
                             selected_id=args.slot, block=args.block)))


if __name__ == "__main__":
    main()
