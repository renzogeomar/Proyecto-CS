"""Genera la tabla del piloto de cinco modelos y su resumen reproducible."""
import argparse
import json
from collections import Counter
from pathlib import Path
from statistics import median

from ablation import evaluate
from corpus import ROOT
from summarize import distribution

DIRECTORIES = ("preliminar-gpu-libre-20261206", "preliminar-tres-modelos")
LABELS = {
    "qwen4b": "Qwen 3.5 4B",
    "qwen9b": "Qwen 3.5 9B",
    "gemma3-4b": "Gemma 3 4B",
    "llama31-8b": "Llama 3.1 8B",
    "ministral3-3b": "Ministral 3 3B",
}


def records():
    selected = {}
    for directory in DIRECTORIES:
        folder = ROOT / ".revision" / directory
        if not (folder / "manifest.json").exists():
            continue
        manifest = json.loads((folder / "manifest.json").read_text())
        for path in sorted((folder / "runs").glob("[0-9]*.json")):
            row = json.loads(path.read_text())
            task = row["task"]
            if task != manifest["tasks"][int(path.stem) - 1]:
                raise ValueError(f"Resultado ajeno al manifiesto: {path}")
            if task["configuration"] in LABELS:
                key = tuple(sorted(task.items()))
                if key in selected:
                    raise ValueError(f"Configuración experimental duplicada: {path}")
                selected[key] = row
    return list(selected.values())


def analyse(rows):
    output = {}
    for model in LABELS:
        group = [row for row in rows if row["task"]["configuration"] == model]
        quality = [row for row in group if row["task"]["load"] == "quality"]
        times = [row["run"]["seconds"] for row in group]
        latency = {}
        for mode in ("single", "multi"):
            pairs = {}
            for row in group:
                task = row["task"]
                if task["method"] == mode and task["load"] in {"cold", "warm"}:
                    pairs.setdefault((task["case"], task["pair"]), {})[task["load"]] = row
            deltas = [pair["warm"]["run"]["seconds"] - pair["cold"]["run"]["seconds"]
                      for pair in pairs.values() if pair.keys() == {"warm", "cold"}
                      and all(row["metrics"]["integral_v2"] for row in pair.values())]
            latency[mode] = distribution(deltas)
        output[model] = {
            "label": LABELS[model], "runs": len(group), "planned": 18, "quality_runs": len(quality),
            "quality_integral": sum(row["metrics"]["integral_v2"] is True for row in quality),
            "ddl_passed": sum(row["postgres"]["status"] == "passed" for row in group),
            "median_seconds": median(times) if times else None,
            "wall_design_seconds": sum(times), "warm_minus_cold_seconds": latency,
            "outcomes": dict(Counter(row["run"].get("error_code") or row["run"]["status"] for row in group)),
        }
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    rows = records()
    results = analyse(rows)
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "resumen.json").write_text(json.dumps(results, indent=2, ensure_ascii=False) + "\n")
    fixed_fds = [
        {"task": row["task"], **evaluate(row)}
        for row in rows
        if row["task"]["load"] == "quality" and row["task"]["method"] == "single"
    ]
    (args.output / "sintesis-df-fijas.json").write_text(json.dumps(fixed_fds, indent=2, ensure_ascii=False) + "\n")
    with (args.output / "resultados.tex").open("w") as table, (args.output / "latencias.tex").open("w") as latency_table:
        for result in results.values():
            time = "--" if result["median_seconds"] is None else f"{result['median_seconds']:.1f}".replace(".", ",")
            quality = "--"
            if result["quality_runs"]:
                quality = f"{result['quality_integral']}/{result['quality_runs']}"
            table.write(f"{result['label']} & {result['runs']}/18 & {quality} "
                        f"& {result['ddl_passed']} & {time} " + r"\\" + "\n")
            cells = [result["label"]]
            for mode in ("single", "multi"):
                latency = result["warm_minus_cold_seconds"][mode]
                cell = "--"
                if latency["n"]:
                    seconds = f"{latency['median']:.2f}".replace(".", "{,}")
                    cell = f"${seconds}$ ({latency['n']})"
                cells.append(cell)
            latency_table.write(" & ".join(cells) + r" \\" + "\n")
        table.write(r"\bottomrule" + "\n")
        latency_table.write(r"\bottomrule" + "\n")
    (args.output / "conteo.tex").write_text(
        r"\newcommand{\RunCount}{" + str(len(rows)) + "}\n" +
        r"\newcommand{\QualityCount}{" + str(sum(row["task"]["load"] == "quality" for row in rows)) + "}\n"
    )


if __name__ == "__main__":
    main()
