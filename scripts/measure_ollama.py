"""Muestrea recursos en Linux mientras se ejecuta un benchmark de Ollama."""

import argparse
import csv
import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from math import isfinite
from pathlib import Path
from threading import Event, Thread
from urllib import error, request

from modelador.adapters.ollama import Ollama

FIELDS = (
    "run_id", "model", "timestamp_utc", "seconds", "cpu_percent", "ram_used_mib", "ram_total_mib",
    "gpu_index", "vram_used_mib", "vram_total_mib", "gpu_percent",
)


def request_json(client, path, payload=None):
    body = json.dumps(payload).encode() if payload is not None else None
    req = request.Request(client.url + path, data=body, headers={"Content-Type": "application/json"})
    try:
        with request.urlopen(req, timeout=client.timeout) as response:
            return json.load(response)
    except error.HTTPError as exc:
        with exc:
            detail = exc.read(4096).decode("utf-8", errors="replace")
        raise ValueError(f"Ollama {path} devolvió HTTP {exc.code}: {detail}") from exc


def prepare_model(client, thermal, metadata, *, allow_transition=False):
    metadata["ollama_version"] = request_json(client, "/api/version")["version"]
    tags = request_json(client, "/api/tags")["models"]
    model = next((tag for tag in tags if tag["name"] == client.model), None)
    if model is None:
        raise ValueError(f"Indica el nombre y la etiqueta tal como aparecen en ollama list: {client.model}")
    metadata["model_digest"] = model["digest"]
    metadata["model_size_bytes"] = model["size"]
    residents = request_json(client, "/api/ps")["models"]
    metadata["residents_before_setup"] = residents
    if any(resident["digest"] != model["digest"] for resident in residents) and not allow_transition:
        raise ValueError("Hay otros modelos cargados en Ollama. Detén su carga antes de medir.")

    if residents:
        unloaded = []
        for resident in residents:
            unloaded.append({"model": resident["name"], "response": request_json(client, "/api/chat", {
                "model": resident["name"], "messages": [], "keep_alive": 0, "stream": False,
            })})
        metadata["unload"] = unloaded if allow_transition else unloaded[0]["response"]
        deadline = time.monotonic() + 10
        while residents := request_json(client, "/api/ps")["models"]:
            if time.monotonic() >= deadline:
                raise ValueError("Ollama no liberó el modelo antes del plazo de preparación")
            time.sleep(0.1)

    if thermal == "warm":
        metadata["warmup"] = request_json(client, "/api/chat", {
            "model": client.model, "messages": [{"role": "user", "content": "Responde con la palabra listo."}],
            "think": client.think, "options": {**client.options, "num_predict": 8},
            "keep_alive": "10m", "stream": False,
        })
        if metadata["warmup"].get("done") is not True:
            raise ValueError("Ollama no completó la consulta de calentamiento")
    residents = request_json(client, "/api/ps")["models"]
    metadata["residents_before_benchmark"] = residents
    if thermal == "cold" and residents:
        raise ValueError("Hay un modelo cargado justo antes de la medición en frío")
    if thermal == "warm" and (
        len(residents) != 1 or residents[0]["digest"] != model["digest"]
        or residents[0].get("context_length") != client.context_length
    ):
        raise ValueError("El modelo calentado no está residente con el contexto solicitado")


def cpu_ticks():
    with open("/proc/stat", encoding="ascii") as handle:
        ticks = [int(value) for value in handle.readline().split()[1:9]]
    return sum(ticks), ticks[3] + ticks[4]


def ram_mib():
    memory = {}
    for line in Path("/proc/meminfo").read_text(encoding="ascii").splitlines():
        name, value = line.split(":", 1)
        if name in ("MemTotal", "MemAvailable"):
            memory[name] = int(value.split()[0])
    total, available = memory["MemTotal"], memory["MemAvailable"]
    return round((total - available) / 1024, 1), round(total / 1024, 1)


def gpu_rows(nvidia_smi):
    if not nvidia_smi:
        return []
    try:
        result = subprocess.run(
            [nvidia_smi, "--query-gpu=index,memory.used,memory.total,utilization.gpu", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, check=True, timeout=2,
        )
    except (OSError, subprocess.SubprocessError):
        return []
    return [
        {field: value if value.isdecimal() else "" for field, value in zip(FIELDS[-4:], row)}
        for row in csv.reader(result.stdout.splitlines(), skipinitialspace=True)
        if len(row) == len(FIELDS[-4:])
    ]


def sample(path, model, stop, ready):
    start = time.monotonic()
    total, idle = cpu_ticks()
    nvidia_smi = shutil.which("nvidia-smi")
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        while True:
            timestamp = datetime.now(timezone.utc).isoformat()
            now = time.monotonic()
            previous_total, previous_idle = total, idle
            total, idle = cpu_ticks()
            elapsed_ticks = total - previous_total
            cpu = round(100 * (1 - (idle - previous_idle) / elapsed_ticks), 1) if elapsed_ticks > 0 else None
            ram_used, ram_total = ram_mib()
            row = {
                "run_id": path.parent.name, "model": model, "timestamp_utc": timestamp,
                "seconds": round(now - start, 3), "cpu_percent": cpu,
                "ram_used_mib": ram_used, "ram_total_mib": ram_total,
            }
            for gpu in gpu_rows(nvidia_smi) or [{}]:
                writer.writerow({**row, **gpu})
            handle.flush()
            ready.set()
            if stop.is_set():
                return
            stop.wait(max(0, 1 - (time.monotonic() - now)))


def main():
    parser = argparse.ArgumentParser(
        description="Mide recursos del equipo Linux y ejecuta el benchmark de Ollama con los casos de referencia.",
        epilog="Después del modelo puedes indicar --case, --mode, --timeout y --postgres-dsn.",
    )
    parser.add_argument("--thermal", choices=("cold", "warm"), help="Prepara una medición de un caso y un modo")
    parser.add_argument("model", help="Modelo local de Ollama")
    parser.add_argument("benchmark_args", nargs=argparse.REMAINDER, help="Argumentos de modelador benchmark")
    args = parser.parse_args()
    if not Path("/proc/stat").is_file() or not Path("/proc/meminfo").is_file():
        parser.error("Se requiere Linux con /proc disponible")
    if args.thermal:
        selection = argparse.ArgumentParser(add_help=False)
        selection.add_argument("--case")
        selection.add_argument("--mode", choices=("multi", "single"))
        selection.add_argument("--timeout", type=float, default=240)
        benchmark, _ = selection.parse_known_args(args.benchmark_args)
        if not benchmark.case or not benchmark.mode:
            parser.error("--thermal requiere --case y --mode single o multi")
        if not isfinite(benchmark.timeout) or benchmark.timeout <= 0:
            parser.error("--timeout debe ser finito y mayor que cero")

    repo = Path(__file__).resolve().parents[1]
    safe_model = re.sub(r"[^a-zA-Z0-9.-]+", "-", args.model).strip(".-") or "modelo"
    output = repo / "runs" / "fase1-mediciones" / safe_model
    output.mkdir(parents=True, exist_ok=True)
    prefix = datetime.now(timezone.utc).strftime("run_%Y%m%dT%H%M%S_%fZ_")
    run_dir = Path(tempfile.mkdtemp(prefix=prefix, dir=output))
    print(f"Evidencia de {args.model}: {run_dir}", file=sys.stderr, flush=True)
    if args.thermal:
        metadata = {
            "run_id": run_dir.name, "model": args.model, "thermal": args.thermal,
            "case": benchmark.case, "mode": benchmark.mode,
        }
        started = time.monotonic()
        try:
            client = Ollama(model=args.model, timeout=benchmark.timeout)
            metadata["ollama_options"] = client.ollama_options
            metadata["ollama_limits"] = client.limits(recovery=False)
            prepare_model(client, args.thermal, metadata)
        except (ValueError, OSError, KeyError) as exc:
            metadata["setup_error"] = str(exc)
            print(f"No se pudo preparar la corrida: {exc}", file=sys.stderr, flush=True)
            return 1
        finally:
            metadata["setup_seconds"] = round(time.monotonic() - started, 3)
            (run_dir / "experiment.json").write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
    command = [
        sys.executable, "-m", "modelador", "--provider", "ollama", "--model", args.model, "benchmark",
        str(repo / "experiments" / "cases" / "reference.json"), *args.benchmark_args, "--output", str(run_dir),
    ]
    stop, ready = Event(), Event()
    monitor = Thread(target=sample, args=(run_dir / "resources.csv", args.model, stop, ready))
    monitor.start()
    try:
        while not ready.wait(0.1):
            if not monitor.is_alive():
                return 1
        with subprocess.Popen(command, cwd=repo) as process:
            try:
                return process.wait()
            except KeyboardInterrupt:
                # El proceso del benchmark recibe Ctrl+C en el mismo grupo y guarda su evidencia.
                return process.wait()
    finally:
        stop.set()
        monitor.join()


if __name__ == "__main__":
    raise SystemExit(main())
