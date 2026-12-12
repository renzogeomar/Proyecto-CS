"""Empaqueta la evidencia experimental de la revisión 07 sin modelos ni secretos.

El ZIP conserva los JSON individuales, los manifiestos, las trazas, las muestras
de recursos, los resultados de PostgreSQL y los resultados de SchemaAgent. Los
CSV consolidados y el MANIFEST.json permiten verificar la entrega sin volver a
ejecutar inferencias.
"""
import argparse
import csv
import hashlib
import io
import json
import re
import subprocess
import zipfile
from datetime import datetime, timezone
from pathlib import Path

FORBIDDEN_PARTS = {
    "models", "runtimes", ".venv", "venv", "upstream", "postgres", "__pycache__",
    "node_modules", ".pytest_cache", ".ruff_cache",
}
FORBIDDEN_NAMES = {"lock", ".env", ".pgpass", "id_ed25519", "id_rsa", ".netrc"}
# El preflight valida el entorno, no forma parte del protocolo de cinco modelos.
EXCLUDED_CAMPAIGNS = {"preflight"}
SECRET_PATTERN = re.compile(
    r"sk-[A-Za-z0-9]{16,}|gho_[A-Za-z0-9]{20,}|postgres(?:ql)?://[^\s\"']+:[^\s\"']+@|"
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----"
)
CSV_RUNS = (
    "campaign", "index", "run_id", "configuration", "model", "case", "language", "method",
    "seed", "temperature", "load", "pair", "status", "error_code", "seconds", "postgres_status",
    "postgres_seconds", "integral_v2", "integral_v2_applicable", "fd_precision", "fd_recall",
    "fd_equivalent", "fk_precision", "fk_recall", "fk_f1", "relation_f1", "attributes_precision",
    "attributes_recall", "input_tokens", "output_tokens", "load_seconds", "prompt_eval_seconds",
    "generation_seconds", "first_chunk_seconds", "first_response_seconds", "resource_samples",
    "resource_duration", "resource_max_gap", "cpu_mean", "cpu_max", "ram_mean_mib", "ram_max_mib",
    "vram_mean_mib", "vram_max_mib", "gpu_source", "model_digest", "evidence",
)


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def numeric(values):
    return [value for value in values if isinstance(value, (int, float))]


def mean(values):
    return sum(values) / len(values) if values else None


def load_json(path):
    return json.loads(path.read_text())


def campaign_kind(manifest):
    if "tasks" in manifest:
        return "model"
    if "protocol" in manifest and "cases" in manifest:
        return "schemaagent"
    return None


def resource_summary(row):
    samples = row.get("resources") or []
    if not samples:
        return {"samples": 0, "duration": None, "max_gap": None}
    times = numeric([sample.get("monotonic") for sample in samples])
    gaps = [later - earlier for earlier, later in zip(times, times[1:])]
    cpu = numeric([sample.get("cpu_percent") for sample in samples])
    ram = numeric([(sample.get("rss_bytes") or 0) / (1024 * 1024) for sample in samples])
    gpu = numeric([sample.get("gpu_mib") for sample in samples])
    source = "pid"
    if not any(value > 0 for value in gpu):
        other = [
            sum(value for value in (sample.get("other_gpu_mib_by_pid") or {}).values())
            for sample in samples
        ]
        if any(value > 0 for value in other):
            gpu = numeric(other)
            source = "other_gpu_pid"
    return {
        "samples": len(samples),
        "duration": (times[-1] - times[0]) if len(times) > 1 else 0.0,
        "max_gap": max(gaps) if gaps else 0.0,
        "cpu": cpu, "ram": ram, "gpu": gpu, "gpu_source": source,
    }


def metric_value(row, *path):
    value = row
    for key in path:
        if not isinstance(value, dict):
            return None
        value = value.get(key)
    return value


def run_row(campaign, index, row):
    task = row.get("task") or {}
    run = row.get("run") or {}
    postgres = row.get("postgres") or {}
    metrics = row.get("metrics") or {}
    usage = row.get("usage") or {}
    resources = resource_summary(row)
    preparation = row.get("preparation") or {}
    return {
        "campaign": campaign,
        "index": index,
        "run_id": f"{campaign}-{index:07d}",
        "configuration": task.get("configuration"),
        "model": run.get("model"),
        "case": task.get("case"),
        "language": task.get("language"),
        "method": task.get("method"),
        "seed": task.get("seed"),
        "temperature": task.get("temperature"),
        "load": task.get("load"),
        "pair": task.get("pair"),
        "status": run.get("status"),
        "error_code": run.get("error_code"),
        "seconds": run.get("seconds"),
        "postgres_status": postgres.get("status"),
        "postgres_seconds": postgres.get("seconds"),
        "integral_v2": metrics.get("integral_v2"),
        "integral_v2_applicable": metrics.get("integral_v2_applicable"),
        "fd_precision": metric_value(metrics, "functional_dependencies", "literal", "precision"),
        "fd_recall": metric_value(metrics, "functional_dependencies", "literal", "recall"),
        "fd_equivalent": metric_value(metrics, "functional_dependencies", "equivalent"),
        "fk_precision": metric_value(metrics, "foreign_keys", "precision"),
        "fk_recall": metric_value(metrics, "foreign_keys", "recall"),
        "fk_f1": metric_value(metrics, "foreign_keys", "f1"),
        "relation_f1": metric_value(metrics, "relations", "f1"),
        "attributes_precision": metric_value(metrics, "attributes", "precision"),
        "attributes_recall": metric_value(metrics, "attributes", "recall"),
        "input_tokens": usage.get("input_tokens"),
        "output_tokens": usage.get("output_tokens"),
        "load_seconds": usage.get("load_seconds"),
        "prompt_eval_seconds": usage.get("prompt_eval_seconds"),
        "generation_seconds": usage.get("generation_seconds"),
        "first_chunk_seconds": usage.get("first_chunk_seconds"),
        "first_response_seconds": usage.get("first_response_seconds"),
        "resource_samples": resources["samples"],
        "resource_duration": resources["duration"],
        "resource_max_gap": resources["max_gap"],
        "cpu_mean": mean(resources.get("cpu", [])),
        "cpu_max": max(resources["cpu"]) if resources.get("cpu") else None,
        "ram_mean_mib": mean(resources.get("ram", [])),
        "ram_max_mib": max(resources["ram"]) if resources.get("ram") else None,
        "vram_mean_mib": mean(resources.get("gpu", [])),
        "vram_max_mib": max(resources["gpu"]) if resources.get("gpu") else None,
        "gpu_source": resources.get("gpu_source"),
        "model_digest": preparation.get("model_digest"),
        "evidence": f"campanas/{campaign}/runs/{index:07d}.json",
    }


def add_file(files, path, arcname):
    files[arcname] = path


def walk(files, source, prefix, skip=()):
    if not source.is_dir():
        return
    for path in sorted(source.rglob("*")):
        if not path.is_file():
            continue
        relative = path.relative_to(source)
        if any(part in FORBIDDEN_PARTS or part in FORBIDDEN_NAMES for part in relative.parts):
            continue
        if path.name in skip:
            continue
        add_file(files, path, str(Path(prefix) / relative))


def build(args):
    revision = args.revision_dir.resolve()
    repo = args.repo_root.resolve()
    if not revision.is_dir():
        raise SystemExit(f"No existe {revision}")
    files = {}
    runs = []
    postgres_rows = []
    schemaagent_rows = []
    campaigns = {}

    for folder in sorted(path for path in revision.iterdir() if path.is_dir()):
        if folder.name in EXCLUDED_CAMPAIGNS:
            continue
        manifest_path = folder / "manifest.json"
        runs_dir = folder / "runs"
        if not manifest_path.is_file() or not runs_dir.is_dir():
            continue
        manifest = load_json(manifest_path)
        kind = campaign_kind(manifest)
        if kind is None:
            continue
        name = folder.name
        campaigns[name] = {"kind": kind, "runs": 0, "planned": len(manifest.get("tasks") or manifest.get("cases") or [])}
        add_file(files, manifest_path, f"campanas/{name}/manifest.json")
        for path in sorted(runs_dir.glob("[0-9]*.json")):
            row = load_json(path)
            index = int(path.stem)
            if kind == "model":
                tasks = manifest["tasks"]
                if not (1 <= index <= len(tasks)) or row.get("task") != tasks[index - 1]:
                    raise SystemExit(f"Registro fuera de manifiesto: {path}")
                record = run_row(name, index, row)
                runs.append(record)
                postgres_rows.append({
                    "run_id": record["run_id"], "campaign": name, "configuration": record["configuration"],
                    "case": record["case"], "method": record["method"], "load": record["load"],
                    "status": record["postgres_status"], "seconds": record["postgres_seconds"],
                    "detail": (row.get("postgres") or {}).get("detail"),
                })
            else:
                cases = manifest["cases"]
                if not (1 <= index <= len(cases)) or row.get("case") != cases[index - 1]:
                    raise SystemExit(f"Registro de SchemaAgent fuera de manifiesto: {path}")
                schemaagent_rows.append({
                    "case": row.get("case"), "status": row.get("status"), "seconds": row.get("seconds"),
                    "relations_f1": metric_value(row, "relations", "f1"),
                    "fk_f1": metric_value(row, "foreign_keys", "f1"),
                    "trace": row.get("trace"),
                })
            add_file(files, path, f"campanas/{name}/runs/{path.name}")
            campaigns[name]["runs"] += 1
            trace = (row.get("run") or {}).get("trace") if kind == "model" else row.get("trace")
            if trace:
                payload = json.dumps({
                    "campaign": name, "index": index, "task": row.get("task") or {"case": row.get("case")},
                    "trace": trace,
                }, ensure_ascii=False, indent=2).encode()
                files[f"trazas/{name}/{index:07d}.json"] = payload
        if kind == "schemaagent":
            walk(files, folder / "traces", f"campanas/{name}/traces")

    if not runs and not schemaagent_rows:
        raise SystemExit("No se encontraron campañas con manifiesto y ejecuciones.")

    for name in ("corpus.json", "corpus-rschema-muestra.json", "entorno.json"):
        path = revision / name
        if path.is_file():
            add_file(files, path, f"corpus/{name}" if name.startswith("corpus") else f"entorno/{name}")
    for name in ("entorno.json",):
        path = revision / "preflight" / name
        if path.is_file():
            add_file(files, path, f"entorno/preflight-{name}")

    # Corte congelado del artículo: respalda las tablas del manuscrito y el
    # resumen de SchemaAgent cuando sus ejecuciones en bruto no se conservaron.
    frozen = revision / "baseline-corte-20261210"
    if frozen.is_dir():
        walk(files, frozen, "corte-20261210")

    # Bitácora de la campaña y de Ollama: reparto de capas, memoria y tiempos.
    for name in ("campaign.log", "ollama.log", "ollama-resume.log", "pull.log"):
        path = revision / "logs" / name
        if path.is_file():
            add_file(files, path, f"bitacora/logs/{name}")
    for name in ("LIMPIEZA-20261212.md", "resumen-limpio.json"):
        path = revision / name
        if path.is_file():
            add_file(files, path, f"bitacora/{name}")

    benchmark = repo / "paper/supplementary/evidencias/runs/benchmark-definitivo"
    if args.benchmark and benchmark.is_dir():
        walk(files, benchmark, "benchmark-68/runs/benchmark-definitivo")
        hashes = repo / "paper/evidencias/sha256_archivos.json"
        if hashes.is_file():
            add_file(files, hashes, "benchmark-68/sha256_archivos.json")

    generated = repo / "paper-cinco-modelos/generated"
    walk(files, generated, "tablas/generated")
    for name in ("pruebas_postgres_revision.json", "pruebas_postgres_matricula.json", "pruebas_suite_revision.json"):
        path = repo / "paper/evidencias" / name
        if path.is_file():
            add_file(files, path, f"tablas/{name}")

    # Documentos de la entrega.
    readme = f"""# Evidencia experimental de la revisión 07

Corte: {datetime.now(timezone.utc).date().isoformat()}
Repositorio: https://github.com/renzogeomar/Proyecto-CS
Commit: {git_output(repo, "rev-parse", "HEAD")}
Rama: {git_output(repo, "rev-parse", "--abbrev-ref", "HEAD")}
Ollama: 0.40.22 · PostgreSQL: 18.7 · RSchema/SchemaAgent: 5eda099db3d9b768e5b532b5abc9f8fe117be85f

Este paquete contiene la evidencia individual de la campaña de cinco modelos:
manifiestos, JSON por ejecución, trazas, muestras de CPU/RAM/GPU/VRAM,
resultados de PostgreSQL y resultados de SchemaAgent. Incluye además los 68
diseños del artículo anterior como referencia y las tablas generadas.

## Contenido

- `campanas/`: manifiestos y `runs/*.json` de cada bloque.
- `trazas/`: traza de cada ejecución extraída del JSON.
- `consolidados/`: `runs.csv`, `recursos.csv`, `postgres.csv`, `schemaagent.csv`.
- `corpus/`: corpus completo y muestra externa de seis casos.
- `entorno/`: hardware, versiones, modelos y PostgreSQL.
- `benchmark-68/`: evidencia del corte anterior del artículo.
- `corte-20261210/`: tablas y resúmenes congelados del manuscrito. Incluye el
  resumen de SchemaAgent (6 intentos) cuyas ejecuciones en bruto no se conservaron.
- `bitacora/`: registro de la campaña, salida de Ollama con el reparto de capas
  y la nota de limpieza de ejecuciones contaminadas.
- `tablas/`: tablas `.tex` y resúmenes generados.
- `comandos/`: comandos reproducibles.
- `MANIFEST.json`: SHA-256 y tamaño de cada archivo.

## Verificación

```bash
python scripts/revision/package_evidence.py --verify {args.output.name}
```

## Límites

- El corte se regeneró el {datetime.now(timezone.utc).date().isoformat()} con Ollama 0.40.22;
  no es byte-idéntico al corte revisado con 0.40.17.
- El resumen de SchemaAgent (6 intentos) procede de `corte-20261210` (Ollama 0.40.17).
  El reintento de este corte (2 intentos) se conserva en
  `campanas/campana-schemaagent-reintento`. Las ejecuciones en bruto del corte
  congelado no se conservaron.
- No se incluyen modelos, entornos virtuales, credenciales ni datos internos de PostgreSQL.
- Los 54 runs deepseek del piloto antiguo y las traducciones al español no forman
  parte del protocolo de cinco modelos y no se incluyen.
- El preflight del entorno se ejecutó aparte y se excluye de este paquete.
"""
    files["README.md"] = readme.encode()
    files["EXCLUSIONES.md"] = (
        "# Exclusión explícita\n\n"
        "No se incluyen `models/`, `runtimes/`, `.venv/`, `upstream/`, `postgres/` "
        "(datos y socket), `lock`, `.env*`, claves, credenciales ni cadenas de conexión.\n"
    ).encode()
    files["COMANDOS.md"] = (
        "# Comandos\n\n"
        "## Reconstruir corpus y muestra\n\n"
        "```bash\n"
        ".venv/bin/python scripts/revision/corpus.py .revision/upstream/LLM4DBdesign > .revision/corpus.json\n"
        ".venv/bin/python scripts/revision/external_sample.py .revision/corpus.json > .revision/corpus-rschema-muestra.json\n"
        "```\n\n"
        "## Campaña\n\n"
        "```bash\n"
        "REVISION_PG_DSN='host=127.0.0.1 port=55432 dbname=eval3fn user=postgres' \\\n"
        "  bash scripts/revision/run_revision_07.sh full\n"
        "```\n\n"
        "## Tablas finales\n\n"
        "```bash\n"
        ".venv/bin/python scripts/revision/active_pilot.py paper-cinco-modelos/generated\n"
        ".venv/bin/python scripts/revision/campaign_report.py paper-cinco-modelos/generated \\\n"
        "    --report paper/RESPUESTA_REVISION_07.md \\\n"
        "    --schemaagent-baseline .revision/baseline-corte-20261210/campana.json\n"
        "```\n"
    ).encode()
    files["comandos/generar_tablas.sh"] = (
        "#!/usr/bin/env bash\nset -euo pipefail\n"
        "cd \"$(git rev-parse --show-toplevel)\"\n"
        ".venv/bin/python scripts/revision/active_pilot.py paper-cinco-modelos/generated\n"
        ".venv/bin/python scripts/revision/campaign_report.py paper-cinco-modelos/generated \\\n"
        "    --report paper/RESPUESTA_REVISION_07.md \\\n"
        "    --schemaagent-baseline .revision/baseline-corte-20261210/campana.json\n"
    ).encode()

    if runs:
        files["consolidados/runs.csv"] = csv_bytes(CSV_RUNS, runs)
        files["consolidados/recursos.csv"] = csv_bytes(
            ("run_id", "campaign", "configuration", "case", "method", "load", "resource_samples",
             "resource_duration", "resource_max_gap", "cpu_mean", "cpu_max", "ram_mean_mib",
             "ram_max_mib", "vram_mean_mib", "vram_max_mib", "gpu_source"),
            runs,
        )
        files["consolidados/postgres.csv"] = csv_bytes(
            ("run_id", "campaign", "configuration", "case", "method", "load", "status", "seconds", "detail"),
            postgres_rows,
        )
    if schemaagent_rows:
        files["consolidados/schemaagent.csv"] = csv_bytes(
            ("case", "status", "seconds", "relations_f1", "fk_f1", "trace"), schemaagent_rows,
        )

    manifest = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "git_commit": git_output(repo, "rev-parse", "HEAD"),
        "git_branch": git_output(repo, "rev-parse", "--abbrev-ref", "HEAD"),
        "counts": {
            "model_runs": len(runs),
            "schemaagent_runs": len(schemaagent_rows),
            "campaigns": campaigns,
        },
        "files": {},
    }
    for arcname in sorted(files):
        data = files[arcname]
        if isinstance(data, Path):
            data = data.read_bytes()
            files[arcname] = data
        manifest["files"][arcname] = {"sha256": hashlib.sha256(data).hexdigest(), "size": len(data)}
    manifest_bytes = json.dumps(manifest, ensure_ascii=False, indent=2).encode() + b"\n"
    files["MANIFEST.json"] = manifest_bytes

    for arcname, data in files.items():
        check_secret(arcname, data)

    output = args.output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as bundle:
        for arcname in sorted(files):
            info = zipfile.ZipInfo(arcname, date_time=(1980, 1, 1, 0, 0, 0))
            info.external_attr = 0o644 << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            bundle.writestr(info, files[arcname])
    print(json.dumps({
        "output": str(output), "files": len(files), "bytes": output.stat().st_size,
        "model_runs": len(runs), "schemaagent_runs": len(schemaagent_rows), "campaigns": campaigns,
    }, ensure_ascii=False, indent=2))


def csv_bytes(fieldnames, rows):
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=fieldnames, extrasaction="ignore")
    writer.writeheader()
    for row in rows:
        writer.writerow({key: row.get(key) for key in fieldnames})
    return buffer.getvalue().encode()


def git_output(repo, *args):
    try:
        return subprocess.check_output(["git", "-C", str(repo), *args], text=True).strip()
    except (OSError, subprocess.CalledProcessError):
        return ""


def check_secret(arcname, data):
    if any(part in FORBIDDEN_PARTS or part in FORBIDDEN_NAMES for part in Path(arcname).parts):
        raise SystemExit(f"Ruta prohibida en el paquete: {arcname}")
    if not arcname.endswith((".json", ".csv", ".md", ".tex", ".sh", ".txt")):
        return
    text = data.decode("utf-8", errors="ignore")
    match = SECRET_PATTERN.search(text)
    if match:
        raise SystemExit(f"Posible secreto en {arcname}: {match.group(0)[:40]}")


def verify(path):
    with zipfile.ZipFile(path) as bundle:
        names = set(bundle.namelist())
        if "MANIFEST.json" not in names:
            raise SystemExit("Falta MANIFEST.json")
        manifest = json.loads(bundle.read("MANIFEST.json"))
        for arcname, expected in manifest["files"].items():
            if arcname not in names:
                raise SystemExit(f"Falta {arcname}")
            data = bundle.read(arcname)
            if len(data) != expected["size"] or hashlib.sha256(data).hexdigest() != expected["sha256"]:
                raise SystemExit(f"Hash distinto: {arcname}")
            check_secret(arcname, data)
        for arcname in names:
            if arcname == "MANIFEST.json":
                continue
            if arcname not in manifest["files"]:
                raise SystemExit(f"Archivo sin hash: {arcname}")
        print(json.dumps({
            "verified": str(path), "files": len(names) - 1,
            "model_runs": manifest["counts"]["model_runs"],
            "schemaagent_runs": manifest["counts"]["schemaagent_runs"],
            "campaigns": manifest["counts"]["campaigns"],
        }, ensure_ascii=False, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--revision-dir", type=Path, default=Path(".revision"))
    parser.add_argument("--repo-root", type=Path, default=Path("."))
    parser.add_argument("--output", type=Path)
    parser.add_argument("--verify", type=Path)
    parser.add_argument("--no-benchmark", dest="benchmark", action="store_false")
    args = parser.parse_args()
    if args.verify:
        verify(args.verify)
        return
    if args.output is None:
        parser.error("--output es obligatorio para construir el paquete")
    build(args)


if __name__ == "__main__":
    main()
