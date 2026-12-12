"""Calcula los tiempos y el alcance del lote preliminar una vez completado."""
import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean, median

from summarize import summarise


def local(value, digits=1):
    return f"{value:,.{digits}f}".replace(",", " ").replace(".", ",")


def status_counts(rows):
    return Counter(row["run"].get("error_code") or row["run"]["status"] for row in rows)


def report(directory):
    summary = summarise(directory)
    if summary["recorded"] != summary["planned"]:
        raise ValueError(f"Lote en curso: {summary['recorded']} de {summary['planned']}")
    files = sorted((directory / "runs").glob("[0-9]*.json"))
    records = [json.loads(path.read_text()) for path in files]
    by_config = defaultdict(list)
    for record in records:
        by_config[record["task"]["configuration"]].append(record)
    started = (directory / "manifest.json").stat().st_mtime
    ended = max(path.stat().st_mtime for path in files)
    total_seconds = ended - started
    lines = [
        "# Lote preliminar de la revisión 07", "",
        f"Se registraron {len(records)} de {summary['planned']} ejecuciones. "
        f"El lote abarcó {local(total_seconds / 3600, 2)} horas de reloj desde la escritura "
        f"del manifiesto hasta el último resultado y {local(summary['total_recorded_design_seconds'] / 3600, 2)} "
        "horas acumuladas de diseño. La primera cifra incluye preparación y pausas entre diseños.", "",
        "## Tiempo por configuración", "",
        "| Configuración | Ejecuciones | Respuesta utilizable | DDL aprobado | Mediana (s) | Media (s) | Rango (s) |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for config, rows in by_config.items():
        values = [row["run"]["seconds"] for row in rows]
        usable = status_counts(rows)["ok"]
        ddl = sum(row["postgres"]["status"] == "passed" for row in rows)
        lines.append(f"| {config} | {len(rows)} | {usable} | {ddl} | {local(median(values))} "
                     f"| {local(mean(values))} | {local(min(values))}–{local(max(values))} |")
    lines.extend(["", "## Fallos registrados", ""])
    for config, rows in by_config.items():
        counts = {name: count for name, count in status_counts(rows).items() if name != "ok"}
        if counts:
            lines.append(f"- {config}. " + ", ".join(f"{name} ({count})" for name, count in sorted(counts.items())) + ".")
    if not any(row["run"]["status"] != "ok" for row in records):
        lines.append("Todas las ejecuciones devolvieron una respuesta utilizable por el modelador.")
    lines.extend(["", "## Latencia emparejada", "",
                  "| Configuración | Modo | Pares que terminaron en ambos estados | Mediana warm menos cold (s) |",
                  "| --- | --- | ---: | ---: |"])
    for pair in summary["latency_pairs"]:
        if pair["cold_status"] == pair["warm_status"] == "ok":
            median_delta = pair["warm_minus_cold"]["design_seconds"]["median"]
            lines.append(f"| {pair['configuration']} | {pair['method']} | {pair['paired_runs']} | {local(median_delta)} |")
    lines.extend([
        "", "## Dimensionamiento de la campaña ampliada", "",
        "Escenarios calculados al ritmo observado en este piloto de Single y Multi. "
        "La proyección supone que los nuevos casos, las otras semillas y los métodos "
        "consumen el mismo tiempo promedio. SchemaAgent y los casos externos todavía "
        "necesitan su propia prueba de tiempo. Las estimaciones expresan días continuos "
        "de una sola máquina y excluyen la preparación del corpus.", "",
        "| Casos de RSchema | Entradas con dos idiomas y tres casos locales | Ejecuciones con el protocolo de dos versiones | Días al ritmo del piloto |",
        "| ---: | ---: | ---: | ---: |",
    ])
    seconds_per_run = total_seconds / len(records)
    for external in (12, 24, 48, 518):
        inputs = external * 2 + 3
        executions = inputs * 5 * 3 * 12 * 2
        lines.append(f"| {external} | {local(inputs, 0)} | {local(executions, 0)} | "
                     f"{local(executions * seconds_per_run / 86400, 1)} |")
    seeds = sorted({row["task"]["seed"] for row in records})
    temperatures = sorted({row["task"]["temperature"] for row in records})
    quality_count = sum(row["task"]["load"] == "quality" for row in records)
    pair_count = sum(pair["paired_runs"] for pair in summary["latency_pairs"])
    lines.extend([
        "", f"El lote cubrió {summary['unique_cases_planned']} casos, con semillas {seeds} "
        f"y temperaturas {temperatures}. Incluye {quality_count} ejecuciones de calidad "
        f"y {pair_count} parejas completas para medir latencia.", "",
    ])
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--output", type=Path)
    arguments = parser.parse_args()
    result = report(arguments.directory)
    if arguments.output:
        arguments.output.write_text(result)
    else:
        print(result)


if __name__ == "__main__":
    main()
