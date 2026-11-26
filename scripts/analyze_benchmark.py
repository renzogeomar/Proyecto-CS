"""Genera tablas y figuras vectoriales desde evidencias guardadas de Ollama."""

import argparse
import csv
import hashlib
import json
import re
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from math import isfinite
from pathlib import Path
from statistics import mean, median, stdev

OPTIONS = ("think", "temperature", "seed", "timeout_seconds", "num_ctx", "num_predict", "top_p", "deepseek_profile")
GROUP_KEYS = ("model", "profile", "case_id", "mode", "thermal", "config_id")
PEAKS = {
    "cpu_percent": "CPU (%)",
    "ram_used_mib": "RAM (MiB)",
    "vram_used_mib": "VRAM (MiB)",
    "gpu_percent": "GPU (%)",
}
QUALITY = ("fd_precision", "fd_recall", "inferred_3nf", "gold_3nf", "schema_success", "full_agent_success")
TIMING_FIELDS = ("n", "median", "mean", "stdev", "min", "max")
TIMEOUT = re.compile(r"timeout|timed out|deadline exceeded|superó el límite de .* por consulta|tiempo de espera agotado", re.I)
END_STATES = {"ok", "error", "cancelled"}


def csv_rows(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream, strict=True))


def json_object(path):
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Se esperaba un objeto JSON")
    return data


def number(value, *, signed=False):
    if value is None or isinstance(value, bool):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if isfinite(parsed) and (signed or parsed >= 0) else None


def boolean(value):
    if isinstance(value, bool):
        return value
    if isinstance(value, str) and value.lower() in ("true", "false"):
        return value.lower() == "true"
    return None


def timestamp(value):
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return parsed if parsed.tzinfo is not None else None
    except (AttributeError, ValueError):
        return None


def canonical(data):
    return json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def configuration_options(csv_row, metadata, run):
    options = {}
    for source in ({key: csv_row.get(key) for key in OPTIONS},
                   metadata.get("ollama_options", {}), run.get("ollama_options", {})):
        if not isinstance(source, dict):
            raise ValueError("Registro de opciones no reconocido")
        for key, value in source.items():
            if value is None or value == "":
                continue
            if key == "think":
                value = boolean(value)
            elif key in OPTIONS and key != "deepseek_profile":
                value = number(value, signed=key == "seed")
                if value is not None and value.is_integer():
                    value = int(value)
            if value is None:
                raise ValueError(f"Opción no reconocida: {key}")
            if key in options and options[key] != value:
                raise ValueError(f"Los archivos discrepan en {key}")
            options[key] = value
    return options


def measurement_directory(summary):
    for directory in (summary.parent, summary.parent.parent):
        if any((directory / name).exists() for name in ("resources.csv", "experiment.json")):
            return directory
    return summary.parent


def case_samples(samples, run, single, seconds):
    if single:
        return samples, "measurement"
    start = timestamp(run.get("started_at"))
    if start is None:
        return [], "unavailable"
    end = start + timedelta(seconds=seconds)
    return [row for row in samples if (observed := timestamp(row.get("timestamp_utc"))) and start <= observed < end], "design_window"


def profile_row(csv_row, record, metadata, samples, measurement, root, design_path, single):
    run, metrics = record["run"], record.get("metrics", {})
    if not isinstance(run, dict) or not isinstance(metrics, dict):
        raise ValueError("El JSON debe contener objetos run y metrics")
    model, case, mode = (csv_row[key] for key in ("model", "case_id", "mode"))
    for key, value in (("model", model), ("mode", mode), ("status", csv_row["status"])):
        if run[key] != value:
            raise ValueError(f"summary.csv y el JSON discrepan en {key}")
    for key, value in (("model", model), ("case", case), ("mode", mode)):
        if metadata.get(key, value) != value:
            raise ValueError(f"experiment.json discrepa en {key}")
    status = run["status"]
    seconds = number(run["seconds"])
    if status not in END_STATES or seconds is None or number(csv_row.get("seconds")) != seconds:
        raise ValueError("Estado o duración del diseño incompletos")

    trace = run.get("trace", [])
    errors = [run.get("error") or "", *(step.get("error") or "" for step in trace if step.get("status") == "error")]
    timed_out = any(TIMEOUT.search(error) for error in errors)
    completed = status == "ok" and not timed_out
    postgres = record.get("postgres", {}).get("status") or csv_row.get("postgres_status") or "unknown"
    if mode == "single":
        coder = "not_applicable"
    else:
        coder = run.get("artifact", {}).get("coder_status") or csv_row.get("coder_status")
        if coder in (None, "", "not_applicable"):
            coder = "error" if any(step.get("agent") == "coder" and step.get("status") == "error" for step in trace) else "not_run"
    truncated = any((step.get("usage") or {}).get("done_reason") == "length" for step in trace)
    options = configuration_options(csv_row, metadata, run)
    thermal = metadata.get("thermal")
    thermal = thermal if thermal in ("cold", "warm") else "unknown"
    requirements = run.get("requirements")
    hardware = {
        "ram_total_mib": sorted({total for row in samples if (total := number(row.get("ram_total_mib"))) is not None}),
        "gpu_vram_mib": sorted({(str(row.get("gpu_index")), total) for row in samples
                                if (total := number(row.get("vram_total_mib"))) is not None}),
    }
    settings = {
        "model": model, "profile": options.get("deepseek_profile", "standard"), "options": options,
        "provider": run.get("provider") or csv_row.get("provider"),
        "model_digest": metadata.get("model_digest"), "ollama_version": metadata.get("ollama_version"),
        "hardware": hardware,
    }
    if (thermal == "unknown" or not all(settings[key] for key in ("model_digest", "ollama_version"))
            or not {"num_ctx", "timeout_seconds", "think", "temperature", "seed"} <= options.keys()):
        settings["unverified_run"] = measurement.relative_to(root).as_posix()
    config = canonical(settings)
    comparable = canonical({key: value for key, value in settings.items() if key not in ("model", "model_digest")})
    observed, sample_scope = case_samples(samples, run, single, seconds)
    filtered = {field: [value for row in observed if (value := number(row.get(field))) is not None] for field in PEAKS}
    sample_peaks = {f"peak_{field}": max(values, default=None) for field, values in filtered.items()}
    quality = {
        field: (number if field.startswith("fd_") else boolean)(metrics.get(field, csv_row.get(field))) if completed else None
        for field in QUALITY
    }
    case_digest = (hashlib.sha256(requirements.encode()).hexdigest() if isinstance(requirements, str)
                   else "unknown:" + measurement.relative_to(root).as_posix())
    success = (completed and quality["schema_success"] is True and quality["full_agent_success"] is True
               and postgres == "passed" and (mode == "single" or coder == "ok"))
    return {
        "model": model, "profile": settings["profile"], "case_id": case, "mode": mode, "thermal": thermal,
        "config_id": hashlib.sha256(config.encode()).hexdigest()[:16], "case_sha256": case_digest,
        "series_id": hashlib.sha256(comparable.encode()).hexdigest()[:16],
        "status": status, "seconds": seconds, "completed": completed, "success": success,
        "timeout": timed_out, "truncated": truncated, "coder_status": coder, "postgres_status": postgres,
        **quality, **sample_peaks, "resource_rows": len(observed), "resource_scope": sample_scope,
        "measurement": measurement.relative_to(root).as_posix(), "result_json": design_path.relative_to(root).as_posix(),
        "error": run.get("error"), "configuration": config,
    }


def collect(root):
    rows, issues, seen, summarized = [], [], set(), set()

    def note(path, detail):
        issues.append({"path": path.relative_to(root).as_posix(), "detail": str(detail)})

    for summary in sorted(root.rglob("summary.csv")):
        directory = measurement_directory(summary)
        summarized.add(directory)
        experiment, monitor = directory / "experiment.json", directory / "resources.csv"
        try:
            metadata = json_object(experiment) if experiment.exists() else {}
            if metadata.get("setup_error"):
                raise ValueError(metadata["setup_error"])
            batches = csv_rows(summary)
            if not batches:
                raise ValueError("Resumen sin diseños")
        except (OSError, ValueError, csv.Error) as exc:
            note(summary, exc)
            continue
        try:
            samples = csv_rows(monitor)
            expected_models = {row.get("model") for row in batches}
            if any(row.get("model") not in expected_models for row in samples):
                raise ValueError("El monitor incluye un identificador de modelo inesperado")
        except (OSError, ValueError, csv.Error) as exc:
            note(monitor, exc)
            samples = []
        for row in batches:
            try:
                case, mode = row["case_id"], row["mode"]
                if not re.fullmatch(r"[a-zA-Z0-9_-]+", case) or mode not in ("single", "multi"):
                    raise ValueError("Caso o modo no reconocido")
                path = summary.parent / f"{case}_{mode}.json"
                if path in seen:
                    raise ValueError(f"Fila duplicada para {path.name}")
                data = profile_row(row, json_object(path), metadata, samples, directory, root, path, len(batches) == 1)
                rows.append(data)
                seen.add(path)
            except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError) as exc:
                note(summary, exc)
    directories = {path.parent for filename in ("experiment.json", "resources.csv") for path in root.rglob(filename)}
    for directory in sorted(directories - summarized):
        label = "Sin summary.csv. Preparación fallida o corrida aún en curso."
        experiment = directory / "experiment.json"
        if experiment.exists():
            try:
                label = json_object(experiment).get("setup_error", label)
            except (OSError, ValueError):
                pass
        note(directory, label)
    return rows, issues


def timing_stats(values, prefix):
    values = list(values)
    return dict(zip((f"{prefix}_{name}" for name in TIMING_FIELDS), (
        len(values), median(values) if values else None, mean(values) if values else None,
        stdev(values) if len(values) > 1 else None, min(values, default=None), max(values, default=None),
    )))


def aggregate(rows):
    groups = defaultdict(list)
    keys = (*GROUP_KEYS, "case_sha256", "series_id")
    for row in rows:
        groups[tuple(row[key] for key in keys)].append(row)
    results = []
    for key, group in sorted(groups.items()):
        result = dict(zip(keys, key))
        result["attempts"] = len(group)
        for field in ("completed", "success", "timeout", "truncated"):
            count = sum(row[field] for row in group)
            result[f"{field}_count"] = count
            result[f"{field}_rate"] = count / len(group)
        for status in ("error", "cancelled"):
            result[f"{status}_count"] = sum(row["status"] == status for row in group)
        result.update(timing_stats((row["seconds"] for row in group if row["completed"]), "completed_seconds"))
        result.update(timing_stats((row["seconds"] for row in group), "attempt_seconds"))
        for field in QUALITY:
            values = [row[field] for row in group if row[field] is not None]
            result[f"{field}_n"] = len(values)
            result[f"{field}_mean"] = mean(values) if values else None
        for field in PEAKS:
            values = [row[f"peak_{field}"] for row in group if row[f"peak_{field}"] is not None]
            result[f"peak_{field}_n"] = len(values)
            result[f"peak_{field}"] = max(values, default=None)
        for field in ("coder_status", "postgres_status"):
            result[f"{field}_counts"] = canonical(Counter(row[field] for row in group))
        result["postgres_passed_count"] = sum(row["postgres_status"] == "passed" for row in group)
        result["coder_fallback_count"] = sum(row["coder_status"] == "fallback" for row in group)
        results.append(result)
    return results


def write_csv(path, rows, fields):
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def report(output, rows, issues, *, plots):
    groups = aggregate(rows)
    output.mkdir(parents=True, exist_ok=True)
    if rows:
        write_csv(output / "disenos.csv", rows, [key for key in rows[0] if key != "configuration"])
        write_csv(output / "grupos.csv", groups, groups[0].keys())
        configurations = {row["config_id"]: row["configuration"] for row in rows}
        write_csv(output / "configuraciones.csv", [
            {"config_id": key, "configuration": config} for key, config in sorted(configurations.items())
        ], ("config_id", "configuration"))
    write_csv(output / "incidencias.csv", issues, ("path", "detail"))
    if rows and plots:
        plot(output, groups)
    return len(groups)


def plot(output, groups):
    import matplotlib

    matplotlib.use("Agg")
    from matplotlib import pyplot as plt
    from matplotlib.ticker import PercentFormatter

    panels = defaultdict(list)
    for row in groups:
        panels[(row["case_id"], row["mode"], row["thermal"], row["case_sha256"], row["series_id"])].append(row)
    plt.rcParams.update({"pdf.fonttype": 42, "svg.fonttype": "none", "font.size": 8})
    for (case, mode, thermal, case_digest, series_id), rows in sorted(panels.items()):
        labels = [f"{row['model']} · {row['profile']}\n{row['config_id'][:8]}" for row in rows]
        positions = list(range(len(rows)))
        stem = f"{case}_{mode}_{thermal}_{series_id}_{hashlib.sha256(case_digest.encode()).hexdigest()[:8]}"
        fig, axes = plt.subplots(1, 2, sharey=True, figsize=(7.2, max(2.4, len(rows) * 0.38 + 1)), layout="constrained")
        for index, row in enumerate(rows):
            middle = row["completed_seconds_median"]
            if middle is not None:
                axes[0].errorbar(middle, index, xerr=[[middle - row["completed_seconds_min"]],
                    [row["completed_seconds_max"] - middle]], fmt="o", capsize=2, color="#233f5c")
            else:
                axes[0].text(0.02, index, "Sin diseños completados", transform=axes[0].get_yaxis_transform(), va="center")
        axes[0].set(xlabel="Tiempo completado (s)", yticks=positions, yticklabels=labels)
        axes[0].set_xlim(left=0)
        bars = axes[1].barh(positions, [row["success_rate"] for row in rows], color="#087b72")
        axes[1].bar_label(bars, labels=[f"{row['success_count']}/{row['attempts']}" for row in rows], padding=2)
        axes[1].set(xlabel="Éxito completo", xlim=(0, 1.2), xticks=(0, 0.25, 0.5, 0.75, 1))
        axes[1].xaxis.set_major_formatter(PercentFormatter(1))
        axes[0].invert_yaxis()
        fig.suptitle(f"{case} · {mode} · {thermal}")
        for suffix in ("pdf", "svg"):
            fig.savefig(output / f"{stem}_rendimiento.{suffix}")
        plt.close(fig)

        fig, axes = plt.subplots(2, 2, sharey=True, figsize=(7.2, max(3.2, len(rows) * 0.74 + 1.6)), layout="constrained")
        for axis, (field, label) in zip(axes.flat, PEAKS.items()):
            values = [(index, row[f"peak_{field}"]) for index, row in enumerate(rows) if row[f"peak_{field}"] is not None]
            if values:
                indexes, peaks = zip(*values)
                axis.barh(indexes, peaks, color="#233f5c")
            for index, row in enumerate(rows):
                if row[f"peak_{field}"] is None:
                    axis.text(0.02, index, "Sin muestra", transform=axis.get_yaxis_transform(), va="center")
            axis.set(xlabel=label, yticks=positions, yticklabels=labels)
            if field.endswith("_percent"):
                axis.set_xlim(0, 100)
        axes[0, 0].invert_yaxis()
        fig.suptitle(f"{case} · {mode} · {thermal} · picos del equipo")
        for suffix in ("pdf", "svg"):
            fig.savefig(output / f"{stem}_recursos.{suffix}")
        plt.close(fig)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=Path("runs/fase1-mediciones"))
    parser.add_argument("--output", type=Path, required=True, help="Directorio para el informe")
    parser.add_argument("--no-plots", action="store_true", help="Genera solo las tablas CSV")
    args = parser.parse_args(argv)
    if not args.input.is_dir():
        parser.error(f"No existe el directorio de evidencias: {args.input}")
    rows, issues = collect(args.input)
    try:
        n_groups = report(args.output, rows, issues, plots=not args.no_plots)
    except ImportError:
        parser.exit(2, "Instala el extra analysis para las figuras. Las tablas CSV ya están disponibles.\n")
    print(f"{len(rows)} diseños, {n_groups} grupos y {len(issues)} incidencias en {args.output}")
    return 0 if rows else 1


if __name__ == "__main__":
    raise SystemExit(main())
