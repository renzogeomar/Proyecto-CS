"""Compara el corte revisado con el corte regenerado y escribe un informe.

Lee las macros y los resúmenes generados de ambas ediciones. No ejecuta
inferencias: solo contrasta cifras ya registradas.
"""
import argparse
import json
import re
from pathlib import Path

MACROS = (
    "RunCount", "QualityCount", "SeedPassCount", "SeedRunCount", "ChangedSeedPairs",
    "TotalSeedPairs", "ExternalRunCount", "ExternalDDLCount", "ExternalIntegralCount",
    "ExternalEligibleCount", "SchemaAgentCount",
)
TITLES = {
    "RunCount": "Intentos del piloto",
    "QualityCount": "Registros de calidad",
    "SeedPassCount": "Éxitos con semillas 11/23",
    "SeedRunCount": "Ejecuciones con semillas 11/23",
    "ChangedSeedPairs": "Pares que cambian entre semillas",
    "TotalSeedPairs": "Pares comparables",
    "ExternalRunCount": "Ejecuciones de RSchema",
    "ExternalDDLCount": "DDL ejecutados en RSchema",
    "ExternalIntegralCount": "Éxitos integrales en RSchema",
    "ExternalEligibleCount": "Intentos externos evaluables",
    "SchemaAgentCount": "Ejecuciones de SchemaAgent",
}


def read_macros(path):
    if not path.is_file():
        return {}
    text = path.read_text()
    found = dict(re.findall(r"\\newcommand\{\\(\w+)\}\{([^}]*)\}", text))
    return {key: found[key] for key in MACROS if key in found}


def read_json(path):
    return json.loads(path.read_text()) if path.is_file() else None


def pilot_totals(summary):
    if not summary:
        return None
    runs = sum(item.get("runs", 0) for item in summary.values())
    integral = sum(item.get("quality_integral", 0) for item in summary.values())
    quality = sum(item.get("quality_runs", 0) for item in summary.values())
    ddl = sum(item.get("ddl_passed", 0) for item in summary.values())
    return {"runs": runs, "quality": quality, "integral": integral, "ddl": ddl}


def campaign_totals(campana):
    if not campana:
        return None
    return {
        key: {
            "runs": value.get("runs"), "integral": value.get("integral_passed"),
            "ddl": value.get("ddl_passed"), "eligible": value.get("integral_eligible"),
        }
        for key, value in campana.items()
        if isinstance(value, dict) and "runs" in value
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, default=Path(".revision/baseline-corte-20261210"))
    parser.add_argument("--current", type=Path, default=Path("paper-cinco-modelos/generated"))
    parser.add_argument("--output", type=Path, default=Path("docs/revision/COMPARACION_CORTES.md"))
    args = parser.parse_args()

    baseline_macros = read_macros(args.baseline / "conteo.tex") | read_macros(args.baseline / "estado-campana.tex")
    current_macros = read_macros(args.current / "conteo.tex") | read_macros(args.current / "estado-campana.tex")
    baseline_summary = pilot_totals(read_json(args.baseline / "resumen.json"))
    current_summary = pilot_totals(read_json(args.current / "resumen.json"))
    baseline_campaign = campaign_totals(read_json(args.baseline / "campana.json"))
    current_campaign = campaign_totals(read_json(args.current / "campana.json"))

    lines = [
        "# Comparación de cortes",
        "",
        "El corte revisado corresponde al commit `64592ef` (Ollama 0.40.17). El corte",
        "regenerado se produjo en esta entrega con Ollama 0.40.22 sobre el mismo",
        "protocolo, los mismos digests de modelo y la misma revisión de RSchema.",
        "",
        "## Macros del artículo",
        "",
        "| Macro | Significado | Corte revisado | Corte regenerado |",
        "| --- | --- | ---: | ---: |",
    ]
    for macro in MACROS:
        before = baseline_macros.get(macro, "—")
        after = current_macros.get(macro, "—")
        mark = "" if before == after else " **cambia**"
        lines.append(f"| `\\{macro}` | {TITLES[macro]} | {before} | {after}{mark} |")

    if baseline_summary and current_summary:
        lines += [
            "",
            "## Piloto de cinco modelos",
            "",
            "| Medida | Corte revisado | Corte regenerado |",
            "| --- | ---: | ---: |",
            f"| Intentos | {baseline_summary['runs']} | {current_summary['runs']} |",
            f"| Registros de calidad | {baseline_summary['quality']} | {current_summary['quality']} |",
            f"| Éxitos integrales | {baseline_summary['integral']} | {current_summary['integral']} |",
            f"| DDL ejecutados | {baseline_summary['ddl']} | {current_summary['ddl']} |",
        ]

    if baseline_campaign and current_campaign:
        lines += ["", "## Campaña ampliada", "", "| Bloque | Corte revisado | Corte regenerado |", "| --- | --- | --- |"]
        for key in sorted(set(baseline_campaign) | set(current_campaign)):
            before = baseline_campaign.get(key, {})
            after = current_campaign.get(key, {})
            lines.append(
                f"| {key} | {before.get('integral')}/{before.get('runs')} integrales, "
                f"{before.get('ddl')} DDL | {after.get('integral')}/{after.get('runs')} integrales, "
                f"{after.get('ddl')} DDL |"
            )

    lines += [
        "",
        "## Qué revisar antes de publicar",
        "",
        "- Las cifras de las tablas `generated/*.tex` se sustituyen automáticamente.",
        "- La prosa de `sections/results.tex` y `sections/abstract.tex` contiene números",
        "  escritos a mano (16 de 30, 68 de 90, 25 de 25, 4,70 s, etc.). Deben",
        "  contrastarse con este informe y con `generated/campana.json`.",
        "- La versión de Ollama del diseño experimental ya figura como 0.40.22.",
        "- Las latencias dependen del equipo; declarar GPU, RAM y carga del escritorio.",
        "",
    ]
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text("\n".join(lines))
    changed = [
        macro for macro in MACROS
        if baseline_macros.get(macro) != current_macros.get(macro)
    ]
    print(json.dumps({"output": str(args.output), "changed_macros": changed}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()