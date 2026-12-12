"""Resume la campaña ampliada y prepara sus tablas para el artículo IEEE."""
import argparse
import json
from collections import Counter
from pathlib import Path
from statistics import mean

from active_pilot import LABELS, records
from corpus import ROOT

WORK = ROOT / ".revision"


def load_runs(folder):
    path = WORK / folder
    manifest = path / "manifest.json"
    if not manifest.exists():
        return []
    schedule = json.loads(manifest.read_text())
    runs = []
    for file in sorted((path / "runs").glob("[0-9]*.json")):
        row = json.loads(file.read_text())
        idx = int(file.stem) - 1
        if "tasks" in schedule:
            matches = schedule["tasks"][idx] == row["task"]
        else:
            matches = schedule["cases"][idx] == row["case"]
        if not matches:
            raise ValueError(f"Registro ajeno al manifiesto: {file}")
        runs.append(row)
    return runs


def metric(rows, name):
    return [row["metrics"][name] for row in rows if row["metrics"][name] is not None]


def quality(rows):
    df = metric(rows, "functional_dependencies")
    fk = metric(rows, "foreign_keys")
    relations = [row["metrics"]["relations"] for row in rows
                 if row["run"]["status"] == "ok" and row["metrics"]["relations"] is not None]
    return {
        "runs": len(rows), "schema_returned": sum(row["run"]["status"] == "ok" for row in rows),
        "ddl_passed": sum(row["postgres"]["status"] == "passed" for row in rows),
        "integral_passed": sum(row["metrics"]["integral_v2"] is True for row in rows),
        "integral_eligible": sum(row["metrics"]["integral_v2_applicable"] for row in rows),
        "outcomes": dict(Counter(row["run"].get("error_code") or row["run"]["status"] for row in rows)),
        "df_scored": len(df), "df_equivalent": sum(d["equivalent"] for d in df),
        "df_literal_perfect": sum(d["literal"]["f1"] == 1 for d in df),
        "df_precision": mean(d["literal"]["precision"] for d in df) if df else None,
        "df_recall": mean(d["literal"]["recall"] for d in df) if df else None,
        "fk_scored": len(fk), "fk_precision": mean(d["precision"] for d in fk) if fk else None,
        "fk_recall": mean(d["recall"] for d in fk) if fk else None,
        "fk_f1": mean(d["f1"] for d in fk) if fk else None,
        "relation_f1": mean(r["f1"] for r in relations) if relations else None,
    }


def paired_seed_outcomes(runs):
    pairs = {}
    for row in runs:
        task = row["task"]
        group = (task["configuration"], task["case"], task["method"])
        pairs.setdefault(group, {})[task["seed"]] = row["metrics"]["integral_v2"] is True
    complete = [list(pair.values()) for pair in pairs.values() if set(pair) == {11, 23}]
    return {"pairs": len(complete), "different": sum(first != second for first, second in complete)}


def rate(numerator, denominator):
    return f"{numerator}/{denominator}" if denominator else "--"


def value(number):
    return "--" if number is None else f"{number:.2f}".replace(".", ",")


def table(path, rows):
    content = "".join(" & ".join(str(cell) for cell in row) + r" \\" + "\n" for row in rows)
    path.write_text(content + r"\bottomrule" + "\n")


def compare_modes(external, schemaagent):
    modes = {}
    for method in ("single", "multi"):
        selected = [r for r in external if r["task"]["configuration"] == "qwen4b" and r["task"]["method"] == method]
        modes[method] = [
            {"case": r["task"]["case"], "returned": r["run"]["status"] == "ok",
             "relations": r["metrics"]["relations"], "foreign_keys": r["metrics"]["foreign_keys"]}
            for r in selected
        ]
    summary = {
        method: {
            "runs": len(group), "schema_returned": sum(row["returned"] for row in group),
            "cases": [row["case"] for row in group],
            **{key: mean((row.get(key) or {}).get("f1", 0.) for row in group) if group else None
               for key in ("relations", "foreign_keys")},
        }
        for method, group in modes.items()
    }
    # El bloque SchemaAgent se conserva congelado: sus ejecuciones en bruto no
    # forman parte del corte actual y el resumen se toma del corte archivado.
    summary["schemaagent"] = schemaagent
    return summary


def update_report(path, data):
    label = "<!-- resultados-campana-revision -->"
    start = path.read_text().split(label)[0].rstrip()
    seeds, external = (data[key] for key in ("seed_quality", "external_quality"))
    baseline = data["schemaagent"]
    pairs = data["paired_seeds"]
    content = f"""

{label}
## Avance registrado

- Semillas 11 y 23. {seeds['runs']}/60 ejecuciones registradas, con {seeds['integral_passed']} éxitos integrales. El resultado integral cambió entre las dos semillas en {pairs['different']} de {pairs['pairs']} pares.
- Muestra de RSchema. {external['runs']}/60 registros, con {external['ddl_passed']} DDL ejecutados. El criterio integral se pudo aplicar a {external['integral_eligible']} intentos. Lo cumplieron {external['integral_passed']}.
- SchemaAgent con Qwen 3.5 4B. {baseline['runs']}/6 registros, con {baseline['ok']} esquemas que se pudieron puntuar. La comparación de tablas y FK se incluye en el artículo.
"""
    path.write_text(start + content)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--report", type=Path)
    parser.add_argument("--schemaagent-baseline", type=Path,
                        help="campana.json archivado con el resumen congelado de SchemaAgent")
    args = parser.parse_args()
    output = args.output
    output.mkdir(parents=True, exist_ok=True)
    pilot = [row for row in records() if row["task"]["load"] == "quality"]
    seeds = load_runs("campana-semillas")
    external = load_runs("campana-rschema-muestra")
    if args.schemaagent_baseline:
        frozen = json.loads(args.schemaagent_baseline.read_text())
        schemaagent = frozen["qwen4b_paired_protocol"]["schemaagent"]
        baseline_metrics = frozen["schemaagent"]
    else:
        baseline = load_runs("campana-schemaagent-reintento")
        baseline_ok = [row for row in baseline if row["status"] == "schema_returned"]
        schemaagent = {
            "runs": len(baseline), "schema_returned": len(baseline_ok),
            "cases": [row["case"] for row in baseline],
            **{key: mean((row.get(key) or {}).get("f1", 0.) for row in baseline_ok) if baseline_ok else None
               for key in ("relations", "foreign_keys")},
        }
        baseline_metrics = {
            "runs": len(baseline), "ok": len(baseline_ok), "outcomes": dict(Counter(row["status"] for row in baseline)),
            "relation_f1": mean(row["relations"]["f1"] for row in baseline_ok) if baseline_ok else None,
            "fk_f1": mean(row["foreign_keys"]["f1"] for row in baseline_ok) if baseline_ok else None,
        }
    comparisons = compare_modes(external, schemaagent)
    full = {
        "pilot_quality": quality(pilot), "seed_quality": quality(seeds), "external_quality": quality(external),
        "paired_seeds": paired_seed_outcomes(seeds),
        "quality_by_model": {model: quality([r for r in pilot + seeds if r["task"]["configuration"] == model])
                             for model in LABELS},
        "external_by_model": {model: quality([r for r in external if r["task"]["configuration"] == model])
                              for model in LABELS},
        "qwen4b_paired_protocol": comparisons,
        "schemaagent": baseline_metrics,
    }
    (output / "campana.json").write_text(json.dumps(full, ensure_ascii=False, indent=2) + "\n")
    if args.report:
        update_report(args.report, full)
    macros = {
        "SeedPassCount": full["seed_quality"]["integral_passed"],
        "SeedRunCount": full["seed_quality"]["runs"],
        "ChangedSeedPairs": full["paired_seeds"]["different"],
        "TotalSeedPairs": full["paired_seeds"]["pairs"],
        "ExternalRunCount": len(external), "ExternalDDLCount": full["external_quality"]["ddl_passed"],
        "ExternalIntegralCount": full["external_quality"]["integral_passed"],
        "ExternalEligibleCount": full["external_quality"]["integral_eligible"],
        "SchemaAgentCount": baseline_metrics["runs"],
    }
    (output / "estado-campana.tex").write_text("".join(
        r"\newcommand{\%s}{%s}" % (key, val) + "\n" for key, val in macros.items()
    ))
    table(output / "extraccion.tex", [
        [LABELS[model], rate(row["df_equivalent"], row["df_scored"]), value(row["df_precision"]),
         value(row["df_recall"]), row["fk_scored"], value(row["fk_precision"]), value(row["fk_recall"])]
        for model, row in full["quality_by_model"].items()
    ])
    titles = {"single": "Modelador Single", "multi": "Modelador Multi", "schemaagent": "SchemaAgent"}
    table(output / "comparacion-rschema.tex", [
        [titles[method], rate(row["schema_returned"], row["runs"]), value(row["relations"]), value(row["foreign_keys"])]
        for method, row in comparisons.items()
    ])


if __name__ == "__main__":
    main()
