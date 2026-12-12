"""Resume pilotos existentes sin exponer respuesta parcial ni relanzar inferencia."""

import argparse
import csv
import json
import statistics
from collections import defaultdict
from pathlib import Path


def summarize(folder):
    rows = []
    for path in sorted(folder.glob("deepseek-*.json")):
        payload = json.loads(path.read_text())
        run = payload.get("run") or {}
        usage = (run.get("trace") or [{}])[0].get("usage") or {}
        with path.with_name(path.stem + "-resources.csv").open(newline="") as handle:
            samples = list(csv.DictReader(handle))
        cycles = defaultdict(list)
        for item in samples:
            cycles[float(item["monotonic_seconds"])].append(item)
        times = sorted(cycles)
        intervals = [b - a for a, b in zip(times, times[1:])]

        def peak(field, values=samples):
            found = [float(x[field]) for x in values if x.get(field) not in (None, "")]
            return max(found) if found else None

        once = [cycles[t][0] for t in times]
        row = {"slot": path.stem, "record_status": payload.get("status"), "generation_status": run.get("status"),
               "error_code": (run.get("trace") or [{}])[0].get("error_code"),
               "seconds": run.get("seconds"), "preparation_seconds": payload.get("preparation_seconds"),
               "num_ctx": payload["slot"]["options"]["num_ctx"],
               "num_predict": payload["slot"]["options"]["num_predict"],
               "timeout_seconds": payload["slot"]["options"]["timeout_seconds"],
               "done_reason": usage.get("done_reason"), "prompt_tokens": usage.get("prompt_eval_count"),
               "output_tokens_reported": usage.get("eval_count"),
               "thinking_chars": usage.get("thinking_chars"), "response_chars": usage.get("response_chars"),
               "first_thinking_seconds": usage.get("first_thinking_seconds"),
               "first_response_seconds": usage.get("first_response_seconds"),
               "monitor_cycles": len(cycles), "monitor_rows": len(samples),
               "monitor_interval_median_seconds": statistics.median(intervals) if intervals else None,
               "monitor_max_gap_seconds": max(intervals) if intervals else None,
               "monitor_overhead_mean_ms": statistics.mean(float(x["sample_overhead_ms"]) for x in once) if once else None,
               "monitor_uss_rows": sum(x.get("uss_mib") not in (None, "") for x in samples),
               "monitor_gpu_pid_rows": sum(x.get("gpu_memory_mib") not in (None, "") for x in samples),
               "cpu_process_peak_percent_one_core": peak("cpu_percent_one_core"),
               "rss_process_peak_mib": peak("rss_mib"), "gpu_memory_process_peak_mib": peak("gpu_memory_mib"),
               "cpu_global_peak_percent": peak("cpu_global_percent", once),
               "ram_global_peak_mib": peak("ram_used_global_mib", once),
               "gpu_global_peak_percent": peak("gpu_utilization_global_percent", once),
               "vram_global_peak_mib": peak("vram_used_global_mib", once)}
        rows.append(row)
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=Path("runs/revision-v2/piloto-real-v2"))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    output = args.output.resolve()
    if not output.is_relative_to(Path("runs/revision-v2").resolve()) or output.exists():
        parser.error("Salida nueva obligatoria bajo runs/revision-v2")
    result = summarize(args.input)
    output.mkdir(parents=True)
    (output / "resumen.json").write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    with (output / "resumen.csv").open("x", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(result[0]))
        writer.writeheader()
        writer.writerows(result)
    print(json.dumps({"pilots": len(result), "output": str(output)}))


if __name__ == "__main__":
    main()
