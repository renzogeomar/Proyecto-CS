"""Estadística descriptiva por bloque y comparaciones con emparejamiento explícito."""

import importlib.util
import json
import statistics as st
from collections import defaultdict

from consolidar_resultados import PAPER, ROOT, read, read_csv, write_csv

CONFIGS = ["qwen4b", "qwen9b", "deepseek-estandar", "deepseek-raw"]
LABELS = {
    "qwen4b": "Qwen 4B",
    "qwen9b": "Qwen 9B",
    "deepseek-estandar": "DS estándar",
    "deepseek-raw": "DS raw",
}


def rows():
    result = read_csv(PAPER / "data/resultados_consolidados.csv")
    for r in result:
        for k, v in r.items():
            if v == "":
                r[k] = None
            elif v in ("True", "False"):
                r[k] = v == "True"
            else:
                try:
                    r[k] = float(v)
                except ValueError:
                    pass
    return result


def describe(values):
    values = [v for v in values if v is not None]
    if not values:
        return {
            "n": 0,
            "mean": None,
            "median": None,
            "sd": None,
            "iqr": None,
            "min": None,
            "max": None,
        }
    q = st.quantiles(values, n=4, method="inclusive") if len(values) > 1 else None
    return dict(
        n=len(values),
        mean=st.mean(values),
        median=st.median(values),
        sd=st.stdev(values) if len(values) > 1 else None,
        iqr=q[2] - q[0] if q else None,
        min=min(values),
        max=max(values),
    )


def summarize(selected, dimensions):
    groups = defaultdict(list)
    for row in selected:
        groups[tuple(row[k] for k in dimensions)].append(row)
    result = []
    for key, group in sorted(groups.items()):
        item = dict(zip(dimensions, key))
        item.update(
            n=len(group),
            integral=sum(r["integral_success"] for r in group),
            generation=sum(r["generation_success"] for r in group),
            structural=sum(r["structural_success"] for r in group),
            ddl=sum(r["ddl_success"] for r in group),
            timeouts=sum("timeout" in (r["error_code"] or "") for r in group),
        )
        item["integral_rate"] = item["integral"] / item["n"]
        for outcome in ("all", "success", "failure"):
            values = [
                r["seconds"]
                for r in group
                if outcome == "all" or r["integral_success"] == (outcome == "success")
            ]
            item.update(
                {f"seconds_{outcome}_{k}": v for k, v in describe(values).items()}
            )
        for variable in (
            "load_seconds",
            "first_chunk_seconds",
            "prompt_eval_seconds",
            "generation_seconds",
            "input_tokens",
            "output_tokens",
            "fd_precision",
            "fd_recall",
            "cpu_percent_mean",
            "cpu_after_first_mean",
            "cpu_after_first_max",
            "ram_used_mib_mean",
            "gpu_percent_mean",
            "vram_used_mib_mean",
            "cpu_percent_max",
            "ram_used_mib_max",
            "gpu_percent_max",
            "vram_used_mib_max",
        ):
            item.update(
                {
                    f"{variable}_{k}": v
                    for k, v in describe([r[variable] for r in group]).items()
                }
            )
        result.append(item)
    return result


def latex_table(filename, headers, lines, spec):
    text = (
        "\\begin{tabular}{@{}"
        + spec
        + "@{}}\n\\toprule\n"
        + " & ".join(headers)
        + " \\\\\n\\midrule\n"
    )
    text += "\n".join(" & ".join(map(str, line)) + " \\\\" for line in lines)
    text += "\n\\bottomrule\n\\end{tabular}\n"
    (PAPER / "tables" / filename).write_text(text)


def main():
    data = rows()
    primary = [r for r in data if r["repetition"] == 1]
    completed = {
        (
            int(r["repetition"]),
            r["configuration"],
            r["case"],
            r["mode"],
            r["load_state"],
        )
        for r in data
    }
    pending = []
    for slot in read(PAPER / "data/matriz_planificada.json"):
        key = tuple(
            slot[k] for k in ("repetition", "configuration", "case", "mode", "thermal")
        )
        if key not in completed:
            pending.append(
                slot
                | {
                    "reason": "interrupted"
                    if slot["repetition"] == 2 and slot["slot"].startswith("21-")
                    else "not_run"
                }
            )
    write_csv(PAPER / "tables/combinaciones_pendientes.csv", pending)
    blocks = {
        "principal": primary,
        "complementario": [r for r in data if r["repetition"] == 2],
        "consolidado": data,
    }
    stats = {b: summarize(rs, ["configuration"]) for b, rs in blocks.items()}
    (PAPER / "data/resumen_estadistico.json").write_text(
        json.dumps(stats, indent=2, ensure_ascii=False) + "\n"
    )
    for b, rs in blocks.items():
        for dims, name in [
            (["configuration"], "modelo"),
            (["configuration", "mode"], "modo"),
            (["configuration", "case"], "caso"),
            (["configuration", "load_state"], "carga"),
            (["configuration", "case", "mode", "load_state"], "combinacion"),
        ]:
            write_csv(PAPER / "tables" / f"{b}_{name}.csv", summarize(rs, dims))
    pairs = []
    for variable, labels, keys in [
        ("load_state", ("cold", "warm"), ("configuration", "case", "mode")),
        ("mode", ("single", "multi"), ("configuration", "case", "load_state")),
    ]:
        groups = defaultdict(dict)
        for r in primary:
            groups[tuple(r[k] for k in keys)][r[variable]] = r
        for key, g in groups.items():
            a, b = g[labels[0]], g[labels[1]]
            pairs.append(
                dict(
                    comparison=variable,
                    **dict(zip(keys, key)),
                    a=labels[0],
                    b=labels[1],
                    success_a=a["integral_success"],
                    success_b=b["integral_success"],
                    seconds_a=a["seconds"],
                    seconds_b=b["seconds"],
                    delta_seconds_b_minus_a=b["seconds"] - a["seconds"],
                    both_success=a["integral_success"] and b["integral_success"],
                    equivalent_work=(a["integral_success"] and b["integral_success"])
                    or (
                        a["failure_category"]
                        == b["failure_category"]
                        == "ollama_output_limit"
                    ),
                )
            )
    write_csv(PAPER / "tables/pares_cold_warm_single_multi.csv", pairs)
    repeat = []
    index = {
        tuple(r[k] for k in ("configuration", "case", "mode", "load_state")): r
        for r in primary
    }
    for b in blocks["complementario"]:
        key = tuple(b[k] for k in ("configuration", "case", "mode", "load_state"))
        a = index[key]
        repeat.append(
            {k: b[k] for k in ("configuration", "case", "mode", "load_state")}
            | dict(
                run_1=a["run_id"],
                run_2=b["run_id"],
                same_success=a["integral_success"] == b["integral_success"],
                same_failure=a["failure_category"] == b["failure_category"],
                seconds_1=a["seconds"],
                seconds_2=b["seconds"],
                delta_seconds=b["seconds"] - a["seconds"],
            )
        )
    write_csv(PAPER / "tables/repetibilidad.csv", repeat)
    write_csv(
        PAPER / "tables/fallos.csv",
        [
            {
                k: r[k]
                for k in (
                    "run_id",
                    "repetition",
                    "configuration",
                    "case",
                    "mode",
                    "load_state",
                    "failure_category",
                    "error_code",
                    "error",
                    "done_reasons",
                    "seconds",
                    "evidence",
                )
            }
            for r in data
            if not r["integral_success"]
        ],
    )
    # Cotejo adicional de respuestas rechazadas. Mantiene intactas las métricas originales.
    cases = {c["id"]: c for c in read(ROOT / "experiments/cases/reference.json")}
    spec = importlib.util.spec_from_file_location(
        "paper_core", ROOT / "src/modelador/core.py"
    )
    core = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(core)
    semantic = []
    for row in data:
        result = read(ROOT / row["evidence"])
        run = result["run"]
        expected = cases[row["case"]]["expected"]
        answer = run.get("artifact", {}).get("analysis")
        tables = run.get("artifact", {}).get("tables")
        if answer is None:
            step = next(
                (
                    t
                    for t in run["trace"]
                    if t.get("agent") == "single" and "output" in t
                ),
                None,
            )
            if step:
                answer = step["output"]
                tables = answer.get("tables")
        item = {
            "run_id": row["run_id"],
            "configuration": row["configuration"],
            "case": row["case"],
            "mode": row["mode"],
            "repetition": row["repetition"],
            "available": answer is not None,
        }
        if answer is not None:

            def fds(raw):
                return {
                    (tuple(sorted(f["determinant"])), v)
                    for f in raw
                    for v in f["dependent"]
                }

            got, want = (
                fds(answer["functional_dependencies"]),
                fds(expected["functional_dependencies"]),
            )
            item.update(
                posthoc_precision=len(got & want) / len(got) if got else 0,
                posthoc_recall=len(got & want) / len(want),
                missing_fds=json.dumps(sorted(want - got)),
                extra_fds=json.dumps(sorted(got - want)),
            )
            if tables:
                audit = core.audit_model(
                    expected["attributes"], expected["functional_dependencies"], tables
                )
                item.update(
                    posthoc_reference_3nf=audit["valid_3nf"],
                    posthoc_reference_lossless=audit["lossless_join"],
                    posthoc_reference_preservation=not audit[
                        "unpreserved_dependencies"
                    ],
                    posthoc_missing_attributes=json.dumps(audit["missing_attributes"]),
                )
        semantic.append(item)
    write_csv(PAPER / "data/semantica_adicional.csv", semantic)
    model_metadata = []
    for configuration in CONFIGS:
        row = next(
            row
            for row in primary
            if row["configuration"] == configuration and row["load_state"] == "warm"
        )
        experiment = read((ROOT / row["evidence"]).parent.parent / "experiment.json")
        resident = experiment["residents_before_benchmark"][0]
        details = resident["details"]
        model_metadata.append(
            {
                "configuration": configuration,
                "model": resident["model"],
                "model_digest": resident["digest"],
                "quantization": details["quantization_level"],
                "family": details["family"],
                "parameters": details["parameter_size"],
                "resident_size_bytes": resident["size"],
                "resident_vram_bytes": resident["size_vram"],
            }
        )
    write_csv(PAPER / "tables/modelos_metadatos.csv", model_metadata)
    success_lines = []
    criteria = []
    latencies = []
    resources = []
    for c in CONFIGS:
        groups = [
            [r for r in rs if r["configuration"] == c]
            for rs in (primary, blocks["complementario"], data)
        ]
        def frac(g):
            return f"{sum(r['integral_success'] for r in g)}/{len(g)}"

        success_lines.append([LABELS[c], *[frac(g) for g in groups]])
        g = groups[0]
        criteria.append(
            [
                LABELS[c],
                len(g),
                *[
                    sum(r[k] for r in g)
                    for k in (
                        "generation_success",
                        "structural_success",
                        "ddl_success",
                        "integral_success",
                    )
                ],
            ]
        )
        for mode in ("single", "multi"):
            a = [r for r in g if r["mode"] == mode]
            def med(v):
                return f"{st.median(v):.1f}" if v else "--"

            latencies.append(
                [
                    LABELS[c],
                    mode.capitalize(),
                    f"{sum(r['integral_success'] for r in a)}/{len(a)}",
                    med([r["seconds"] for r in a if r["integral_success"]]),
                    med([r["seconds"] for r in a if not r["integral_success"]]),
                ]
            )
        resources.append(
            [
                LABELS[c],
                f"{max(r['cpu_after_first_max'] for r in g):.1f}",
                f"{max(r['ram_used_mib_max'] for r in g) / 1024:.2f}",
                f"{max(r['gpu_percent_max'] for r in g):.0f}",
                f"{max(r['vram_used_mib_max'] for r in g) / 1024:.2f}",
            ]
        )
    latex_table(
        "exito.tex",
        ["Configuración", "R1", "R2 parcial", "Total"],
        success_lines,
        "lrrr",
    )
    latex_table(
        "criterios.tex",
        ["Configuración", "$n$", "$G$", "$E$", "$D$", "$I$"],
        criteria,
        "lrrrrr",
    )
    latex_table(
        "latencias.tex",
        ["Configuración", "Modo", "$I/n$", "Éxito (s)", "Fallo (s)"],
        latencies,
        "llrrr",
    )
    latex_table(
        "recursos.tex",
        ["Configuración", "CPU (\\%)", "RAM", "GPU (\\%)", "VRAM"],
        resources,
        "lrrrr",
    )
    macros = {
        "TotalRuns": len(data),
        "PrimaryRuns": len(primary),
        "SecondaryRuns": len(blocks["complementario"]),
        "TotalSuccess": sum(r["integral_success"] for r in data),
        "PrimarySuccess": sum(r["integral_success"] for r in primary),
        "SecondarySuccess": sum(
            r["integral_success"] for r in blocks["complementario"]
        ),
        "PendingRuns": 144 - len(data),
        "RepeatedAgreement": sum(r["same_success"] for r in repeat),
    }
    for c, name in zip(CONFIGS, ["QwenFour", "QwenNine", "DeepStandard", "DeepRaw"]):
        for block, suffix in [
            ("principal", "Primary"),
            ("complementario", "Secondary"),
            ("consolidado", "Total"),
        ]:
            v = next(x for x in stats[block] if x["configuration"] == c)
            macros[name + suffix] = f"{v['integral']}/{v['n']}"
        selected = [r for r in primary if r["configuration"] == c]
        for load in ("cold", "warm"):
            value = st.median(
                r["load_seconds"] for r in selected if r["load_state"] == load
            )
            macros[name + load.title() + "Load"] = f"{value:.3f}"
        for comparison, suffix in [("load_state", "LoadDelta"), ("mode", "ModeDelta")]:
            values = [
                r["delta_seconds_b_minus_a"]
                for r in pairs
                if r["configuration"] == c
                and r["comparison"] == comparison
                and r["both_success"]
            ]
            macros[name + suffix] = f"{st.median(values):.2f}" if values else "--"
    macros["ResourceSamples"] = sum(int(r["resource_samples"]) for r in data)
    (PAPER / "generated/metrics.tex").write_text(
        "\n".join(
            "\\newcommand{\\" + k + "}{" + str(v) + "}" for k, v in macros.items()
        )
        + "\n"
    )
    print(json.dumps(macros, indent=2))
    print("Principal:")
    for c in CONFIGS:
        a = [r for r in primary if r["configuration"] == c]
        print(
            c,
            "time",
            describe([r["seconds"] for r in a]),
            "tokens",
            describe([r["output_tokens"] for r in a]),
        )
    print(
        "Semántica adicional fuera de éxito",
        [
            (
                s["configuration"],
                s["case"],
                s.get("posthoc_precision"),
                s.get("posthoc_recall"),
            )
            for s in semantic
            if s.get("posthoc_recall", 1) < 1
        ],
    )


if __name__ == "__main__":
    main()
