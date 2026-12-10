"""Resume la cobertura, la calidad y las latencias de un lote de revisión."""
import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median, quantiles

TIMES = ("load_seconds", "prompt_eval_seconds", "generation_seconds", "first_chunk_seconds")


def distribution(values):
    if not values:
        return {"n": 0}
    bounds = quantiles(values, n=4, method="inclusive") if len(values) > 1 else [values[0]] * 3
    return {"n": len(values), "median": median(values), "q1": bounds[0], "q3": bounds[2]}


def cells(task):
    return task["configuration"], task["method"], task["language"]


def summarise(folder):
    manifest = json.loads((folder / "manifest.json").read_text())
    quality, pairings, plan, records = defaultdict(list), defaultdict(dict), Counter(), []
    cases = set()
    for index, task in enumerate(manifest["tasks"], 1):
        path = folder / "runs" / f"{index:07d}.json"
        grouping = cells(task)
        plan[grouping] += 1
        cases.add(task["case"])
        if not path.exists():
            continue
        record = json.loads(path.read_text())
        if record["task"] != task:
            raise ValueError(f"El registro {path} difiere del manifiesto")
        records.append(record)
        if task["load"] == "quality":
            quality[grouping].append(record)
            continue
        pair_key = (*grouping, task["case"], task["seed"], task["temperature"], task["pair"])
        pairings[pair_key][task["load"]] = record

    quality_report = []
    for group, runs in quality.items():
        status = Counter(run["run"].get("error_code") or run["run"]["status"] for run in runs)
        eligible = [record for record in runs if record["metrics"]["integral_v2_applicable"]]
        quality_report.append({
            "configuration": group[0], "method": group[1], "language": group[2],
            "unique_cases": len({record["task"]["case"] for record in runs}),
            "runs": len(runs), "status_counts": dict(status), "integral_denominator": len(eligible),
            "integral_passed": sum(run["metrics"]["integral_v2"] is True for run in eligible),
        })

    pairs = defaultdict(list)
    for key, pair in pairings.items():
        if set(pair) != {"cold", "warm"}:
            continue
        cold, warm = pair["cold"], pair["warm"]
        differences = {"design_seconds": warm["run"]["seconds"] - cold["run"]["seconds"]}
        for name in TIMES:
            first, second = cold["usage"].get(name), warm["usage"].get(name)
            if first is not None and second is not None:
                differences[name] = second - first
        if cold["postgres"]["seconds"] is not None and warm["postgres"]["seconds"] is not None:
            differences["postgres_seconds"] = warm["postgres"]["seconds"] - cold["postgres"]["seconds"]
        statuses = tuple(row["run"].get("error_code") or row["run"]["status"] for row in (cold, warm))
        pairs[(*key[:3], *statuses)].append(differences)

    latencies = [
        {"configuration": key[0], "method": key[1], "language": key[2],
         "cold_status": key[3], "warm_status": key[4], "paired_runs": len(group),
         "warm_minus_cold": {metric: distribution([diff[metric] for diff in group if metric in diff])
                             for metric in ("design_seconds", *TIMES, "postgres_seconds")}}
        for key, group in pairs.items()
    ]
    return {
        "planned": len(manifest["tasks"]), "recorded": len(records), "unique_cases_planned": len(cases),
        "recorded_status": dict(Counter(record["run"].get("error_code") or record["run"]["status"] for record in records)),
        "quality": quality_report, "latency_pairs": latencies,
        "total_recorded_design_seconds": sum(record["run"]["seconds"] for record in records),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    print(json.dumps(summarise(args.directory), ensure_ascii=False, indent=2))
