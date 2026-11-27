"""Evaluación reproducible frente a casos con respuestas esperadas."""

import csv
import json
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from .adapters.postgres import validate_postgres as validate_postgres
from .core import ModelError, audit_model
from .pipeline import design
from .provenance import benchmark_provenance

OLLAMA_OPTIONS = ("think", "temperature", "seed", "timeout_seconds", "num_ctx", "num_predict", "top_p", "deepseek_profile")
OLLAMA_SUMS = (
    "response_chars", "thinking_chars", "input_tokens", "output_tokens",
    "load_seconds", "prompt_eval_seconds", "generation_seconds",
)


def _ollama_measurements(trace):
    calls = [entry["usage"] for entry in trace if "usage" in entry]
    if not calls:
        return {}
    values = {
        "first_chunk_seconds": calls[0].get("first_chunk_seconds"),
        "thinking_with_think_disabled": any(call.get("thinking_with_think_disabled") for call in calls),
    }
    for key in OLLAMA_SUMS:
        observed = [call[key] for call in calls if call.get(key) is not None]
        if observed:
            values[key] = round(sum(observed), 6)
    return values


def score(result, expected, postgres=None):
    generated = result["status"] == "ok" or (
        result["status"] == "error" and any(step.get("generation_complete") for step in result.get("trace", ()))
    )
    outcomes = {"generation_success": generated, "structural_success": False,
                "ddl_success": (postgres or {}).get("status") == "passed", "integral_success": False}
    if result["status"] != "ok":
        return {**outcomes, "success": False, "schema_success": False, "ddl_generated": False,
                "agents_completed": False, "full_agent_success": False, "error": result.get("error")}
    artifact = result["artifact"]
    inferred = artifact["analysis"]["functional_dependencies"]
    gold = expected["functional_dependencies"]
    def to_set(data):
        return {(tuple(sorted(x["determinant"])), dependent) for x in data for dependent in x["dependent"]}
    got, want = to_set(inferred), to_set(gold)
    precision = len(got & want) / len(got) if got else 0
    recall = len(got & want) / len(want) if want else 1
    try:
        gold_audit = audit_model(expected["attributes"], gold, artifact["tables"]) if set(artifact["analysis"]["attributes"]) == set(expected["attributes"]) else None
    except (ModelError, KeyError, TypeError):
        gold_audit = None
    covered = {name for table in artifact["tables"] for name in table["columns"]}
    missing = sorted(set(expected["attributes"]) - covered)
    reference_audit = gold_audit
    if reference_audit is None and covered <= set(expected["attributes"]):
        try:
            reference_audit = audit_model(expected["attributes"], gold, artifact["tables"])
        except (ModelError, KeyError, TypeError):
            pass
    local = artifact["audit"]
    passed = bool(gold_audit and gold_audit["valid_3nf"] and not gold_audit["missing_attributes"] and not gold_audit["unpreserved_dependencies"] and gold_audit["contains_candidate_key"] is not False)
    agents_completed = result["mode"] == "single" or artifact.get("coder_status") == "ok"
    outcomes["structural_success"] = (
        local["valid_3nf"] and not local["missing_attributes"] and not local["unpreserved_dependencies"]
        and (local["lossless_join"] is True if "lossless_join" in local else local["contains_candidate_key"] is not False)
    )
    outcomes["integral_success"] = (
        passed and precision == 1 and recall == 1 and local["valid_3nf"] and outcomes["ddl_success"]
    )
    return {**outcomes, "reference_missing_attributes": missing,
            "reference_unpreserved_dependencies": reference_audit["unpreserved_dependencies"] if reference_audit else None,
            "success": passed, "schema_success": passed, "ddl_generated": bool(artifact["ddl"]), "agents_completed": agents_completed,
            "full_agent_success": passed and agents_completed, "fd_precision": round(precision, 3), "fd_recall": round(recall, 3),
            "inferred_3nf": local["valid_3nf"], "lossless_join": local.get("lossless_join"), "gold_3nf": gold_audit["valid_3nf"] if gold_audit else False, "gold_audit": gold_audit}


def run_benchmark(cases, output_dir, client=None, postgres_dsn=None, progress=None, *, modes=("multi", "single"), cases_path=None):
    output_root = Path(output_dir)
    output_root.mkdir(parents=True, exist_ok=True)
    run_id = datetime.now(timezone.utc).strftime("run_%Y%m%dT%H%M%S_%fZ") + "_" + uuid4().hex[:8]
    run_dir = output_root / run_id
    run_dir.mkdir()
    provenance = benchmark_provenance(cases, cases_path=cases_path)
    (run_dir / "provenance.json").write_text(json.dumps(provenance, indent=2), encoding="utf-8")
    rows = []
    cancelled = False
    for case in cases:
        for mode in modes:
            if progress:
                progress({"event": "case", "case_id": case["id"], "mode": mode})
            result = design(case["requirements"], client=client, mode=mode, progress=progress, recover_ollama_json=False)
            postgres = validate_postgres(result["artifact"]["ddl"], postgres_dsn) if result["status"] == "ok" else {"status": "not_run"}
            metrics = score(result, case["expected"], postgres)
            record = {"case_id": case["id"], "mode": mode, "model": result["model"], "provider": result["provider"], "status": result["status"],
                      "coder_status": result.get("artifact", {}).get("coder_status", "not_applicable"),
                      "seconds": result["seconds"], **metrics, "postgres": postgres}
            options = result.get("ollama_options", {})
            record.update({key: options.get(key) for key in OLLAMA_OPTIONS})
            if options:
                record.update(_ollama_measurements(result["trace"]))
            rows.append(record)
            (run_dir / f"{case['id']}_{mode}.json").write_text(json.dumps({"run": result, "metrics": metrics, "postgres": postgres, "provenance": provenance}, ensure_ascii=False, indent=2), encoding="utf-8")
            if result["status"] == "cancelled":
                cancelled = True
                break
        if cancelled:
            break
    with (run_dir / "summary.csv").open("w", newline="", encoding="utf-8") as handle:
        fields = ["case_id", "mode", "model", "provider", *OLLAMA_OPTIONS, "status", "coder_status", "seconds",
                  "success", "schema_success", "ddl_generated", "agents_completed", "full_agent_success",
                  "generation_success", "structural_success", "ddl_success", "integral_success",
                  "fd_precision", "fd_recall", "inferred_3nf", "lossless_join", "gold_3nf", "postgres_status", "error",
                  "first_chunk_seconds", "thinking_with_think_disabled", *OLLAMA_SUMS]
        writer = csv.DictWriter(handle, fields)
        writer.writeheader()
        for row in rows:
            flat = {**row, "postgres_status": row["postgres"]["status"]}
            writer.writerow({field: flat.get(field, "") for field in fields})
    return rows, run_dir


def load_cases(path):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, list) or not data:
        raise ValueError("El archivo de casos debe contener una lista no vacía")
    for case in data:
        if not all(k in case for k in ("id", "requirements", "expected")):
            raise ValueError("Cada caso requiere id, requirements y expected")
    return data
