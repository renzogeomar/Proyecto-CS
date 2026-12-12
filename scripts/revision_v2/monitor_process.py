"""Monitor Linux V2 de árbol de procesos; no modifica el muestreador V1."""

import argparse
import csv
import json
import os
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

FIELDS = ("timestamp_utc", "monotonic_seconds", "root_pid", "pid", "start_ticks", "cpu_percent_one_core",
          "rss_mib", "uss_mib", "gpu_memory_mib", "gpu_memory_source", "gpu_utilization_global_percent",
          "cpu_global_percent", "ram_used_global_mib", "vram_used_global_mib", "sample_overhead_ms")


def global_resources():
    cpu = [int(x) for x in Path("/proc/stat").read_text().splitlines()[0].split()[1:]]
    memory = {}
    for line in Path("/proc/meminfo").read_text().splitlines():
        if line.startswith(("MemTotal:", "MemAvailable:")):
            key, raw = line.split(":", 1)
            memory[key] = int(raw.split()[0]) / 1024
    gpu_values = (None, None)
    try:
        result = subprocess.run(["nvidia-smi", "--query-gpu=utilization.gpu,memory.used",
                                 "--format=csv,noheader,nounits"], capture_output=True, text=True,
                                timeout=2, check=True)
        first = result.stdout.splitlines()[0]
        gpu_values = tuple(float(x.strip()) for x in first.split(",", 1))
    except (FileNotFoundError, subprocess.SubprocessError, IndexError, ValueError):
        pass
    return {"cpu_total_ticks": sum(cpu), "cpu_idle_ticks": cpu[3] + cpu[4],
            "ram_used_global_mib": round(memory["MemTotal"] - memory["MemAvailable"], 3),
            "gpu_utilization_global_percent": gpu_values[0], "vram_used_global_mib": gpu_values[1]}


def proc(pid):
    raw = Path(f"/proc/{pid}/stat").read_text()
    fields = raw[raw.rfind(")") + 2:].split()
    # Los índices aquí empiezan en el campo 3 de proc(5).
    rss = int(fields[21]) * os.sysconf("SC_PAGE_SIZE") / 1048576
    uss = None
    try:
        for line in Path(f"/proc/{pid}/smaps_rollup").read_text().splitlines():
            if line.startswith(("Private_Clean:", "Private_Dirty:")):
                uss = (uss or 0) + int(line.split()[1]) / 1024
    except (FileNotFoundError, PermissionError):
        pass
    return {"pid": pid, "ppid": int(fields[1]), "start_ticks": int(fields[19]),
            "cpu_ticks": int(fields[11]) + int(fields[12]), "rss_mib": round(rss, 3),
            "uss_mib": round(uss, 3) if uss is not None else None}


def tree(root):
    parents = {}
    for path in Path("/proc").iterdir():
        if path.name.isdigit():
            try:
                raw = (path / "stat").read_text()
                fields = raw[raw.rfind(")") + 2:].split()
                parents[int(path.name)] = int(fields[1])
            except (FileNotFoundError, PermissionError, ProcessLookupError, ValueError):
                pass
    found, pending = {}, [root]
    while pending:
        pid = pending.pop()
        if pid in found or pid not in parents:
            continue
        try:
            found[pid] = proc(pid)
        except (FileNotFoundError, PermissionError, ProcessLookupError, ValueError):
            continue
        pending.extend(child for child, parent in parents.items() if parent == pid)
    return found


def gpu():
    try:
        result = subprocess.run(["nvidia-smi", "--query-compute-apps=pid,used_gpu_memory", "--format=csv,noheader,nounits"],
                                capture_output=True, text=True, timeout=2, check=True)
    except (FileNotFoundError, subprocess.SubprocessError):
        return {}, "unavailable"
    values = {}
    for line in result.stdout.splitlines():
        try:
            pid, memory = (x.strip() for x in line.split(",", 1))
            values[int(pid)] = float(memory)
        except (ValueError, TypeError):
            continue
    return values, "nvidia-smi-compute-apps"


def sample(root_pid, previous=None, *, clock_ticks=None):
    start = time.monotonic()
    clock_ticks = clock_ticks or os.sysconf("SC_CLK_TCK")
    processes = tree(root_pid)
    gpu_memory, source = gpu()
    global_now = global_resources()
    global_old = (previous or {}).get("_global")
    total_delta = global_now["cpu_total_ticks"] - global_old["cpu_total_ticks"] if global_old else 0
    idle_delta = global_now["cpu_idle_ticks"] - global_old["cpu_idle_ticks"] if global_old else 0
    global_cpu = 100 * (total_delta - idle_delta) / total_delta if total_delta > 0 else None
    rows = []
    for pid, item in processes.items():
        old = (previous or {}).get(pid)
        elapsed = start - old["sample_time"] if old and old["start_ticks"] == item["start_ticks"] else None
        cpu = (100 * (item["cpu_ticks"] - old["cpu_ticks"]) / clock_ticks / elapsed
               if elapsed and elapsed > 0 else None)
        rows.append({"timestamp_utc": datetime.now(timezone.utc).isoformat(), "monotonic_seconds": start,
                     "root_pid": root_pid, "pid": pid, "start_ticks": item["start_ticks"],
                     "cpu_percent_one_core": round(cpu, 3) if cpu is not None else None,
                     "rss_mib": item["rss_mib"], "uss_mib": item["uss_mib"],
                     "gpu_memory_mib": gpu_memory.get(pid), "gpu_memory_source": source,
                     "gpu_utilization_global_percent": global_now["gpu_utilization_global_percent"],
                     "cpu_global_percent": round(global_cpu, 3) if global_cpu is not None else None,
                     "ram_used_global_mib": global_now["ram_used_global_mib"],
                     "vram_used_global_mib": global_now["vram_used_global_mib"]})
        item["sample_time"] = start
    overhead = round((time.monotonic() - start) * 1000, 3)
    for row in rows:
        row["sample_overhead_ms"] = overhead
    processes["_global"] = global_now
    return rows, processes, {"overhead_ms": overhead, "processes": len(processes) - 1,
                             "gpu_source": source, "gpu_pid_coverage": sum(x["gpu_memory_mib"] is not None for x in rows)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pid", type=int, required=True)
    parser.add_argument("--seconds", type=float, default=5)
    parser.add_argument("--interval", type=float, default=0.5)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.pid <= 0 or not 0.1 <= args.interval <= 10 or not 0 < args.seconds <= 86400:
        parser.error("PID, duración o intervalo fuera de rango")
    output = args.output.resolve()
    if not output.is_relative_to(Path("runs/revision-v2").resolve()):
        parser.error("La salida debe quedar bajo runs/revision-v2")
    output.parent.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + args.seconds
    previous, rows, coverage = None, [], []
    while time.monotonic() < deadline:
        batch, previous, info = sample(args.pid, previous)
        rows.extend(batch)
        coverage.append(info)
        time.sleep(args.interval)
    with output.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    output.with_suffix(".json").write_text(json.dumps({"pid": args.pid, "samples": len(coverage),
        "rows": len(rows), "missing_root_samples": sum(x["processes"] == 0 for x in coverage),
        "mean_overhead_ms": sum(x["overhead_ms"] for x in coverage) / len(coverage),
        "notes": "RSS agregado puede contar memoria compartida varias veces; GPU por PID es memoria, no utilización."}, indent=2))


if __name__ == "__main__":
    main()
