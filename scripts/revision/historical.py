"""Reanaliza el corte histórico por diseño y por pares de carga."""
import argparse
import csv
import json
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median, quantiles

from corpus import ROOT

from modelador.revision_metrics import measure


def signature(result):
    return [
        {key: step[key] for key in ("agent", "output", "partial_response", "partial_thinking") if key in step}
        for step in result["trace"] if any(key in step for key in ("output", "partial_response", "partial_thinking"))
    ]


def report(paper):
    refs = {item["id"]: {**item["expected"], "fd_authority": "explicit"}
            for item in json.loads((ROOT / "experiments/cases/reference.json").read_text())}
    with (paper / "data/resultados_consolidados.csv").open() as source:
        rows = list(csv.DictReader(source))
    groups = defaultdict(list)
    for row in rows:
        stored = json.loads((paper / "supplementary/evidencias" / row["evidence"]).read_text())
        row["signature"] = signature(stored["run"])
        row["revision_metrics"] = measure(stored["run"], refs[row["case"]], row["postgres_status"])
        groups[row["configuration"], row["case"], row["mode"]].append(row)
    designs = []
    for (config, case, mode), runs in sorted(groups.items()):
        r1 = {row["load_state"]: row for row in runs if float(row["repetition"]) == 1}
        cold, warm = r1["cold"], r1["warm"]
        agreement = cold["integral_success"] == warm["integral_success"]
        designs.append({
            "configuration": config, "case": case, "mode": mode,
            "success": cold["integral_success"] == "True" if agreement else None,
            "same_payload": cold["signature"] == warm["signature"],
            "same_outcome": agreement,
            "pairs": len(runs) - 1, "warm_minus_cold_seconds": float(warm["seconds"]) - float(cold["seconds"]),
            "warm_minus_cold_load_seconds": float(warm["load_seconds"]) - float(cold["load_seconds"]),
            "cold_metrics": cold["revision_metrics"], "warm_metrics": warm["revision_metrics"],
        })
    summary = {}
    for config in sorted({d["configuration"] for d in designs}):
        items = [d for d in designs if d["configuration"] == config]
        times = [d["warm_minus_cold_seconds"] for d in items if d["success"] is True]
        summary[config] = {
            "designs": len(items), "outcomes": dict(Counter(str(d["success"]) for d in items)),
            "same_payload": sum(d["same_payload"] for d in items),
            "successful_latency_pairs": len(times),
            "median_warm_minus_cold": median(times) if times else None,
            "latency_quartiles": quantiles(times, n=4, method="inclusive") if len(times) > 1 else None,
        }
    return {"runs": len(rows), "distinct_designs": len(designs), "summary": summary, "designs": designs}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--paper", type=Path, default=ROOT / "paper")
    args = parser.parse_args()
    print(json.dumps(report(args.paper), ensure_ascii=False, indent=2))
