"""Ejecuta mediciones individuales o un lote reanudable de la revisión."""
import argparse
import fcntl
import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from threading import Event, Thread

from modelador.adapters.ollama import Ollama
from modelador.adapters.postgres import validate_postgres
from modelador.evaluation import _ollama_measurements
from modelador.pipeline import design
from modelador.revision_metrics import measure

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from measure_ollama import prepare_model, request_json  # noqa: E402

CONFIGS = {
    "qwen4b": ("qwen3.5:4b", 4096, 1536, ""),
    "qwen9b": ("qwen3.5:9b", 4096, 1536, ""),
    "deepseek-estandar": ("deepseek-r1:8b", 4096, 1536, ""),
    "deepseek-raw": ("deepseek-r1:8b", 4096, 1536, "raw-prefill"),
    "deepseek-amplio": ("deepseek-r1:8b", 16384, 8192, ""),
}
SEEDS = [(42, 0), *((seed, 0.3) for seed in (11, 23, 42, 67, 101))]


def make_client(config, seed, temperature, url, output_tokens=None):
    model, context, configured_output, profile = CONFIGS[config]
    output = configured_output if output_tokens is None else output_tokens
    os.environ.update({
        "OLLAMA_NUM_PREDICT": str(output), "OLLAMA_SEED": str(seed),
        "OLLAMA_TEMPERATURE": str(temperature), "OLLAMA_DEEPSEEK_PROFILE": profile,
        "OLLAMA_THINK": "false", "OLLAMA_JSON_RETRIES": "0",
        "OLLAMA_STREAM_GUARD": "1", "OLLAMA_SEND_ARRAY_LIMITS": "1",
        **{f"OLLAMA_{role}_NUM_PREDICT": str(output) for role in ("SINGLE", "ANALYST", "DICTIONARY", "CODER")},
    })
    return Ollama(model, url, timeout=300 if configured_output == 1536 else 900, context_length=context)


def atomic_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    with temporary.open("w", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=False, separators=(",", ":"))
        stream.flush()
        os.fsync(stream.fileno())
    temporary.replace(path)


def resources(stop, samples, pid):
    """Muestrea el servidor y los runners que descienden de él."""
    if not pid:
        return
    import psutil

    proc = psutil.Process(pid)
    cached = {}
    while not stop.is_set():
        cpu = 0.0
        rss = 0
        pids = set()
        for candidate in [proc, *proc.children(recursive=True)]:
            try:
                target = cached.setdefault(candidate.pid, candidate)
                cpu += target.cpu_percent()
                rss += target.memory_info().rss
                pids.add(target.pid)
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
        cached = {key: item for key, item in cached.items() if key in pids}
        gpu = None
        other_gpu = None
        try:
            result = subprocess.check_output(
                ["nvidia-smi", "--query-compute-apps=pid,used_gpu_memory", "--format=csv,noheader,nounits"],
                text=True, timeout=2, env={**os.environ, "CARDWIRE_ALLOW": "1"}, stderr=subprocess.DEVNULL,
            )
            gpu_tasks = {}
            for line in result.splitlines():
                if "," not in line:
                    continue
                host_pid, memory = map(str.strip, line.split(",", 1))
                if host_pid.isdecimal() and memory.isdecimal():
                    host_pid = int(host_pid)
                    gpu_tasks[host_pid] = gpu_tasks.get(host_pid, 0) + int(memory)
            gpu = sum(memory for process, memory in gpu_tasks.items() if process in pids)
            other_gpu = {process: memory for process, memory in gpu_tasks.items() if process not in pids}
        except (OSError, subprocess.SubprocessError):
            pass
        samples.append({"monotonic": time.monotonic(), "cpu_percent": cpu,
                        "rss_bytes": rss, "gpu_mib": gpu, "other_gpu_mib_by_pid": other_gpu})
        stop.wait(1)


def unload_other_models(client):
    for model in request_json(client, "/api/ps")["models"]:
        if model["name"] == client.model:
            continue
        request_json(client, "/api/chat", {
            "model": model["name"], "messages": [], "keep_alive": 0, "stream": False,
        })


def run_one(case, task, args):
    client = make_client(task["configuration"], task["seed"], task["temperature"], args.url, args.output_tokens)
    preparation = {}
    if task["load"] != "quality":
        unload_other_models(client)
        prepare_model(client, task["load"], preparation)
    else:
        installed = request_json(client, "/api/tags")["models"]
        preparation["model_digest"] = next(model["digest"] for model in installed if model["name"] == client.model)

    events = Event()
    samples = []
    monitor = Thread(target=resources, args=(events, samples, args.ollama_pid))
    monitor.start()
    try:
        result = design(case["requirements"][task["language"]], client=client,
                        mode=task["method"], recover_ollama_json=False,
                        explicit_foreign_keys=args.explicit_foreign_keys)
        if result["status"] == "cancelled":
            raise KeyboardInterrupt
        start = time.monotonic()
        if result["status"] == "ok" and args.postgres:
            validation = validate_postgres(result["artifact"]["ddl"], args.postgres)
        else:
            validation = {"status": "not_run"}
        postgres_time = time.monotonic() - start if validation["status"] != "not_run" else None
    finally:
        events.set()
        monitor.join()
    return {
        "task": task, "preparation": preparation, "run": result,
        "postgres": {**validation, "seconds": postgres_time},
        "resources": samples, "usage": _ollama_measurements(result["trace"]),
        "metrics": measure(result, case["expected"], validation["status"]),
    }


def schedule(cases, configs, methods, block, quality_seeds=SEEDS):
    for config in configs:
        for case in cases:
            for language in case["requirements"]:
                for method in methods:
                    common = {"case": case["id"], "language": language, "configuration": config, "method": method}
                    if block in {"quality", "both"}:
                        for seed, temperature in quality_seeds:
                            yield {**common, "seed": seed, "temperature": temperature, "load": "quality", "pair": None}
                    if block in {"latency", "both"}:
                        parity = hashlib.sha256(case["id"].encode()).digest()[0] % 2
                        for pair in range(3):
                            states = ("cold", "warm") if (pair + parity) % 2 == 0 else ("warm", "cold")
                            for state in states:
                                yield {**common, "seed": 42, "temperature": 0, "load": state, "pair": pair + 1}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("corpus", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--url", default="http://127.0.0.1:11435")
    parser.add_argument("--postgres", default=os.getenv("REVISION_PG_DSN"))
    parser.add_argument("--ollama-pid", type=int)
    parser.add_argument("--configuration", choices=CONFIGS, action="append")
    parser.add_argument("--method", choices=("single", "multi"), action="append")
    parser.add_argument("--case", action="append")
    parser.add_argument("--block", choices=("quality", "latency", "both"), default="both")
    parser.add_argument("--pilot", action="store_true")
    parser.add_argument("--quality-seed", type=int, action="append", choices=tuple(seed for seed, t in SEEDS if t > 0))
    parser.add_argument("--output-tokens", type=int)
    parser.add_argument("--explicit-foreign-keys", action="store_true")
    args = parser.parse_args()
    if args.quality_seed and (args.pilot or args.block == "latency"):
        parser.error("--quality-seed requiere ejecuciones de calidad fuera del piloto")
    if args.output_tokens is not None and args.output_tokens < 1:
        parser.error("--output-tokens debe ser positivo")
    qualities = ([pair for pair in SEEDS if pair[1] > 0 and pair[0] in args.quality_seed]
                 if args.quality_seed else SEEDS)
    dataset = json.loads(args.corpus.read_text())
    cases = {case["id"]: case for case in dataset["cases"]}
    selected = [cases[key] for key in args.case] if args.case else list(cases.values())
    configurations = args.configuration or CONFIGS
    tasks = list(schedule(selected, configurations, args.method or ("single", "multi"), args.block, qualities))
    if args.pilot:
        tasks = [task for task in tasks if task["temperature"] == 0 and task["pair"] in (None, 1)]
    args.output.mkdir(parents=True, exist_ok=True)
    source = Path(__file__).resolve().parents[2] / "src/modelador"
    content_hash = hashlib.sha256()
    for path in sorted(source.rglob("*.py")):
        content_hash.update(str(path.relative_to(source)).encode() + b"\0")
        content_hash.update(hashlib.sha256(path.read_bytes()).digest())
    provenance = {
        "explicit_foreign_keys": args.explicit_foreign_keys,
        "corpus_sha256": hashlib.sha256(args.corpus.read_bytes()).hexdigest(),
        "code_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        "source_sha256": content_hash.hexdigest(),
        "runner_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "configurations": {key: list(CONFIGS[key]) for key in configurations},
        "output_tokens_override": args.output_tokens,
        "ollama_version": request_json(Ollama(url=args.url), "/api/version")["version"],
    }
    with args.output.joinpath("lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        manifest = args.output / "manifest.json"
        frozen = {"tasks": tasks, "provenance": provenance}
        if manifest.exists():
            if frozen != json.loads(manifest.read_text()):
                raise ValueError("El manifiesto difiere. Usa otro directorio de resultados.")
        else:
            atomic_json(manifest, frozen)
        for position, task in enumerate(tasks, 1):
            output = args.output / "runs" / f"{position:07d}.json"
            if output.exists():
                continue
            result = run_one(cases[task["case"]], task, args)
            atomic_json(output, result)
            print(position, len(tasks), task, result["run"]["status"], result["run"]["seconds"], flush=True)


if __name__ == "__main__":
    main()
