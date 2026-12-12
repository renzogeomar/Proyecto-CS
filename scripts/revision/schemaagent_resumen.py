"""Resume la campaña de SchemaAgent y la contrasta caso por caso con la referencia RSchema."""
import argparse
import json
from collections import Counter
from pathlib import Path
from statistics import mean

from campaign_report import load_runs

F1_KEYS = ("relations", "foreign_keys")


def f1(metrics):
    return {key: (metrics[key] or {}).get("f1") for key in F1_KEYS}


def qwen_cases():
    rows = {}
    for method in ("single", "multi"):
        for row in load_runs("campana-rschema-muestra"):
            task = row["task"]
            if task["configuration"] != "qwen4b" or task["method"] != method:
                continue
            rows.setdefault(task["case"], {})[method] = {
                "status": row["run"]["status"], **f1(row["metrics"]),
            }
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    manifest = json.loads((args.directory / "manifest.json").read_text())
    runs = load_runs(args.directory.name)
    modelador = qwen_cases()
    scored = {"relations": [], "foreign_keys": []}
    cases = []
    for run in runs:
        row = {"case": run["case"], "status": run["status"], "seconds": run.get("seconds")}
        if run["status"] == "schema_returned":
            row.update(f1(run))
            for key in F1_KEYS:
                if run[key] is not None:
                    scored[key].append(run[key]["f1"])
        cases.append({"schemaagent": row, "modelador": modelador.get(run["case"])})
    return {
        "protocol": manifest["protocol"],
        "recorded": len(runs),
        "planned": len(manifest["cases"]),
        "statuses": dict(Counter(run["status"] for run in runs)),
        "mean_f1_schema_returned": {key: (mean(scored[key]) if scored[key] else None) for key in F1_KEYS},
        "cases": cases,
    }


if __name__ == "__main__":
    print(json.dumps(main(), ensure_ascii=False, indent=2))
