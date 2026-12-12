"""Muestra el avance de las ejecuciones en un terminal."""
import argparse
import json
import subprocess
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

from corpus import ROOT

WORK = ROOT / ".revision"
STAGE_ONE = (
    ("Llama con 1536 tokens", "campana-presupuesto-1536", 2),
    ("Llama con 3072 tokens", "campana-presupuesto-3072", 2),
    ("Semillas 11 y 23", "campana-semillas", 60),
    ("Muestra de RSchema", "campana-rschema-muestra", 60),
)


def load(path):
    return json.loads(path.read_text())


def runs(directory):
    return sorted((directory / "runs").glob("[0-9]*.json"))


def counters(directory):
    manifest = directory / "manifest.json"
    if not manifest.exists():
        return None
    tasks = load(manifest)["tasks"]
    recorded = {int(path.stem) for path in runs(directory) if path.stem.isdecimal()}
    return tasks, {index for index in recorded if 1 <= index <= len(tasks)}


def state(unit):
    process = subprocess.run(
        ["systemctl", "--user", "show", unit, "-p", "ActiveState", "-p", "SubState", "-p", "Result"],
        text=True, capture_output=True, timeout=4,
    )
    return ", ".join(value for line in process.stdout.splitlines() if (value := line.partition("=")[2])) or "sin servicio"


def report(preliminary, initial, revised):
    print("Revisión 07 · Modelador 3FN   " + datetime.now().astimezone().strftime("%d/%m/%Y %H:%M:%S"))
    print(f"Servicio del lote preliminar: {state('modelador-revision-reemplazos')}\n")
    qwen = [load(path) for path in runs(preliminary)]
    qwen = [row for row in qwen if row["task"]["configuration"] in {"qwen4b", "qwen9b"}]
    replacements = WORK / "preliminar-tres-modelos"
    recent = qwen + [load(path) for path in runs(replacements)]
    configurations = ("qwen4b", "qwen9b", "gemma3-4b", "llama31-8b", "ministral3-3b")
    total = len(configurations) * 18
    print(f"Lote preliminar  {len(recent)}/{total} registradas · {total - len(recent)} pendientes")
    counts = Counter(row["run"]["status"] for row in recent)
    by_config = Counter(row["task"]["configuration"] for row in recent)
    for config in configurations:
        print(f"  {config:15s} {by_config[config]:2d}/18 registradas")
    print(f"\n  Diseños devueltos: {counts['ok']}   Fallos registrados: {counts['error']}")
    if recent:
        last = recent[-1]
        task = last["task"]
        print(f"  Última registrada: {task['configuration']} / {task['case']} / {task['method']} / {task['load']}")
        print(f"  Tiempo de diseño: {last['run']['seconds']:.1f} s   PostgreSQL: {last['postgres']['status']}")
    if progress := counters(replacements):
        tasks, recorded = progress
        if remaining := next((task for number, task in enumerate(tasks, 1) if number not in recorded), None):
            print(f"  Primera pendiente: {remaining['configuration']} / {remaining['case']} / "
                  f"{remaining['method']} / {remaining['load']}")
    elif len(recent) < total:
        print("  Preparando los modelos de la siguiente tanda.")
    print(f"\nServicio de la primera etapa ampliada: {state('modelador-revision-campana-etapa1')}")
    for label, name, scheduled in STAGE_ONE:
        progress = counters(WORK / name)
        planned, recorded = (len(progress[0]), len(progress[1])) if progress else (scheduled, 0)
        print(f"  {label:25s} {recorded:2d}/{planned:2d} registradas · {planned - recorded} pendientes")
    external_count = load(WORK / "corpus.json")["counts"]["annotations"]
    full_per_version = (external_count * 2 + 3) * 5 * 3 * (6 + 3 * 2)
    print(f"\nMatriz teórica completa   {full_per_version * 2:,} ejecuciones".replace(",", " "))
    for label, directory in (("Versión inicial", initial), ("Versión corregida", revised)):
        main = counters(directory)
        done = len(main[1]) if main else 0
        print(f"  {label}: {done:,} registradas · {full_per_version - done:,} pendientes".replace(",", " "))
    print("  Los pilotos y las pruebas unitarias se cuentan aparte.")
    translations = len(list((WORK / "rschema-es/translations").glob("*.json")))
    print(f"\nTraducciones con registro  {translations}/{external_count}")
    print("Ctrl+C cierra este contador. La campaña continúa.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preliminary", type=Path, default=WORK / "preliminar-gpu-libre-20261206")
    parser.add_argument("--initial", type=Path, default=WORK / "campana-inicial")
    parser.add_argument("--revised", type=Path, default=WORK / "campana-corregida")
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    try:
        while True:
            if not args.once:
                print("\033[2J\033[H", end="")
            report(args.preliminary, args.initial, args.revised)
            if args.once:
                break
            time.sleep(5)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
