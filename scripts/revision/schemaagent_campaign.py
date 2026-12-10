"""Evalúa el flujo local de SchemaAgent en los mismos casos que el Modelador."""
import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from corpus import reference
from experimental import atomic_json, request_json
from schemaagent_local import UPSTREAM

from modelador.adapters.ollama import Ollama
from modelador.revision_metrics import compare_fks, compare_relations

LOCAL_URL = "http://127.0.0.1:11435"
MODEL = "qwen3.5:4b"
CASE_TIMEOUT = 1200


def score(schema, expected):
    if not isinstance(schema, dict) or not schema:
        return {"status": "invalid_schema"}
    normalized = {}
    for name, table in schema.items():
        if not isinstance(table, dict):
            return {"status": "invalid_schema"}
        attrs = table.get("Attributes")
        if isinstance(attrs, dict):
            table = {**table, "Attributes": list(attrs)}
        if not isinstance(table.get("Attributes"), list) or not isinstance(table.get("Primary key"), list):
            return {"status": "invalid_schema"}
        if not all(isinstance(column, str) for column in [*table["Attributes"], *table["Primary key"]]):
            return {"status": "invalid_schema"}
        normalized[name] = table
    parsed = reference(normalized)
    issues = parsed["reference_issues"]
    if issues:
        return {"status": "invalid_schema", "issues": issues}
    return {
        "status": "schema_returned",
        "relations": compare_relations(parsed["tables"], expected),
        "foreign_keys": compare_fks(parsed["tables"], parsed["foreign_keys"], expected),
    }


def protocol(corpus):
    installed = request_json(Ollama(url=LOCAL_URL), "/api/tags")["models"]
    digest = next(entry["digest"] for entry in installed if entry["name"] == MODEL)
    return {
        "source_commit": UPSTREAM, "model": MODEL, "model_digest": digest,
        "ollama": request_json(Ollama(url=LOCAL_URL), "/api/version")["version"],
        "corpus_sha256": hashlib.sha256(corpus.read_bytes()).hexdigest(),
        "runner_sha256": {
            runner.name: hashlib.sha256(runner.read_bytes()).hexdigest()
            for runner in (Path(__file__), Path(__file__).with_name("schemaagent_local.py"))
        },
        "temperature": 0, "seed": 42, "max_output_tokens_per_call": 1536,
        "call_timeout_seconds": 300, "design_timeout_seconds": CASE_TIMEOUT,
    }


def run_case(case, source, traces):
    traces.mkdir(parents=True, exist_ok=True)
    trace = Path(tempfile.mkdtemp(prefix=f"{case['id']}-", dir=traces))
    output = trace / "response"
    command = [sys.executable, str(Path(__file__).with_name("schemaagent_local.py")),
               str(source.resolve()), str(output.resolve()),
               "--base-url", f"{LOCAL_URL}/v1", "--model", MODEL]
    started = time.monotonic()
    with (trace / "execution.log").open("w") as log:
        try:
            process = subprocess.run(command, input=case["requirements"]["en"], text=True,
                                     stdout=log, stderr=subprocess.STDOUT, timeout=CASE_TIMEOUT)
        except subprocess.TimeoutExpired:
            return {"status": "timeout", "seconds": time.monotonic() - started, "trace": trace.name}
    result_file = output / "resultado.json"
    if process.returncode or not result_file.is_file():
        return {"status": "runner_error", "seconds": time.monotonic() - started,
                "exit_code": process.returncode, "trace": trace.name}
    result = json.loads(result_file.read_text())
    rows = result["rows"]
    evaluation = score(rows[0].get("schema"), case["expected"]) if rows else {"status": "no_schema"}
    return {**evaluation, "seconds": result["seconds"], "trace": trace.name, "rows": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("corpus", type=Path)
    parser.add_argument("upstream", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    cases = json.loads(args.corpus.read_text())["cases"]
    manifest = {"protocol": protocol(args.corpus), "cases": [case["id"] for case in cases]}
    frozen = args.output / "manifest.json"
    if frozen.exists():
        existing = json.loads(frozen.read_text())
        recorded = {**manifest, "protocol": existing.get("protocol")}
        if recorded != existing:
            raise ValueError("El protocolo difiere del lote registrado")
        if existing.get("protocol") != manifest["protocol"]:
            raise ValueError("Cambió el runner. Continuar en otro directorio preserva la procedencia.")
    else:
        atomic_json(frozen, manifest)
    for position, case in enumerate(cases, 1):
        path = args.output / "runs" / f"{position:07d}.json"
        if path.exists():
            previous = json.loads(path.read_text())
            if previous["case"] != case["id"]:
                raise ValueError(f"Registro fuera de manifiesto en {path}")
            if previous["status"] != "runner_error":
                continue
        row = run_case(case, args.upstream, args.output / "traces")
        atomic_json(path, {"case": case["id"], **row})
        print(position, len(cases), case["id"], row["status"], f"{row['seconds']:.2f}s", flush=True)
        if row["status"] == "runner_error":
            raise RuntimeError(f"Revisar la ejecución de SchemaAgent en {row['trace']}")


if __name__ == "__main__":
    main()
