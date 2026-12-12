"""Muestra el avance de la campaña de la revisión 07 sin tocar Ollama."""
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CAMPAIGNS = (
    ("Piloto Qwen 4B/9B", "preliminar-gpu-libre-20261206", 36),
    ("Piloto Gemma/Llama/Ministral", "preliminar-tres-modelos", 54),
    ("Presupuesto 1536", "campana-presupuesto-1536", 2),
    ("Presupuesto 3072", "campana-presupuesto-3072", 2),
    ("Semillas 11/23", "campana-semillas", 60),
    ("Muestra RSchema", "campana-rschema-muestra", 60),
    ("SchemaAgent", "campana-schemaagent-reintento", 6),
)


def load(path):
    return json.loads(path.read_text())


def summary(directory, planned):
    runs = sorted((directory / "runs").glob("[0-9]*.json"))
    rows = [load(path) for path in runs]
    status = Counter(
        (row.get("run") or {}).get("error_code") or (row.get("run") or {}).get("status") or row.get("status")
        for row in rows
    )
    integral = sum(
        (row.get("metrics") or {}).get("integral_v2") is True for row in rows
    )
    postgres = sum((row.get("postgres") or {}).get("status") == "passed" for row in rows)
    seconds = sum((row.get("run") or {}).get("seconds") or row.get("seconds") or 0 for row in rows)
    return {
        "recorded": len(rows), "planned": planned, "status": dict(status),
        "integral": integral, "postgres": postgres, "design_seconds": seconds,
    }


def main():
    total_recorded = total_planned = 0
    print(f"{'Bloque':32} {'Reg.':>9}  {'Integral':>8}  {'DDL':>5}  {'Horas':>6}  Estados")
    for label, name, planned in CAMPAIGNS:
        directory = ROOT / ".revision" / name
        if not directory.is_dir():
            print(f"{label:32} {'--':>9}  {'--':>8}  {'--':>5}  {'--':>6}  sin iniciar")
            total_planned += planned
            continue
        data = summary(directory, planned)
        total_recorded += data["recorded"]
        total_planned += planned
        print(
            f"{label:32} {data['recorded']:>3}/{data['planned']:<5} {data['integral']:>8} "
            f"{data['postgres']:>5} {data['design_seconds'] / 3600:>6.2f}  {data['status']}"
        )
    print(f"\nTotal: {total_recorded}/{total_planned} ejecuciones registradas")
    if total_recorded:
        leftovers = total_planned - total_recorded
        print(f"Pendientes: {leftovers}")
    return 0 if total_recorded else 1


if __name__ == "__main__":
    sys.exit(main())