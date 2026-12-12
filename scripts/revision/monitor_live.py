"""Monitor en vivo de la campaña de la revisión 07.

Refresca cada cinco segundos: cobertura por bloque, calidad, PostgreSQL,
recursos del último run y estado de los servicios de publicación.
"""
import json
import shutil
import subprocess
import sys
import time
from datetime import datetime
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
WIDTH = 96


def clear():
    print("\033[2J\033[H", end="")


def bar(done, total):
    """Barra ASCII: se ve igual en cualquier fuente de terminal."""
    if not total:
        return "-" * 24
    filled = int(24 * done / total)
    return "#" * filled + "." * (24 - filled)


def unit_state(unit):
    try:
        out = subprocess.check_output(
            ["systemctl", "--user", "show", "-p", "ActiveState", "-p", "SubState", "--value", unit],
            text=True, timeout=3,
        ).split()
    except (OSError, subprocess.SubprocessError):
        return "--"
    return "/".join(out) if out else "--"


def gpu_line():
    for binary in ("nvidia-smi",):
        if not shutil.which(binary):
            continue
        try:
            out = subprocess.check_output(
                [binary, "--query-gpu=memory.used,memory.total,utilization.gpu,temperature.gpu",
                 "--format=csv,noheader,nounits"],
                text=True, timeout=3, stderr=subprocess.DEVNULL,
                env={"PATH": "/usr/bin:/bin", "CARDWIRE_ALLOW": "1"},
            ).strip()
            used, total, util, temp = [x.strip() for x in out.split(",")]
            return f"VRAM {used}/{total} MiB | GPU {util}% | {temp} C"
        except (OSError, subprocess.SubprocessError, ValueError):
            return "GPU sin datos"
    return "GPU no disponible"


def load(directory):
    runs = sorted((directory / "runs").glob("[0-9]*.json"))
    rows, errors = [], {}
    for path in runs:
        try:
            rows.append(json.loads(path.read_text()))
        except (OSError, ValueError):
            errors[path.name] = "ilegible"
    status = {}
    for row in rows:
        key = (row.get("run") or {}).get("error_code") or (row.get("run") or {}).get("status") or "?"
        status[key] = status.get(key, 0) + 1
    integral = sum((row.get("metrics") or {}).get("integral_v2") is True for row in rows)
    postgres = sum((row.get("postgres") or {}).get("status") == "passed" for row in rows)
    unavailable = sum((row.get("postgres") or {}).get("status") == "unavailable" for row in rows)
    seconds = sum((row.get("run") or {}).get("seconds") or 0 for row in rows)
    return {
        "count": len(rows), "status": status, "integral": integral, "postgres": postgres,
        "unavailable": unavailable, "seconds": seconds, "rows": rows,
        "latest": runs[-1] if runs else None,
    }


def last_run_details(rows):
    if not rows:
        return []
    last = rows[-1]
    task = last.get("task") or {}
    run = last.get("run") or {}
    usage = last.get("usage") or {}
    postgres = last.get("postgres") or {}
    samples = last.get("resources") or []
    vram = max((s.get("gpu_mib") or 0) for s in samples) if samples else 0
    return [
        f"Ultimo: {task.get('configuration','?')} | {task.get('case','?')} | {task.get('method','?')}"
        f" | semilla {task.get('seed','?')}",
        f"        {run.get('status','?')} en {run.get('seconds') or 0:.1f} s | "
        f"generacion {(usage.get('generation_seconds') or 0):.1f} s | "
        f"PostgreSQL {postgres.get('status','?')}",
        f"        muestras {len(samples)} | VRAM max {vram} MiB",
    ]


def render():
    total_done = total_planned = 0
    lines = []
    rows_all = []
    for label, name, planned in CAMPAIGNS:
        directory = ROOT / ".revision" / name
        if not directory.is_dir():
            lines.append(f"{label:<31} {bar(0, planned)} --/{planned:<2}   0% int  0 ddl  0   sin iniciar")
            total_planned += planned
            continue
        data = load(directory)
        rows_all.extend(data["rows"])
        total_done += data["count"]
        total_planned += planned
        pct = 100 * data["count"] / planned if planned else 0
        warn = "  <<< REVISAR" if data["unavailable"] else ""
        lines.append(
            f"{label:<31} {bar(data['count'], planned)} {data['count']:>2}/{planned:<2} "
            f"{pct:>3.0f}% int {data['integral']:>2} ddl {data['postgres']:>2}{warn}"
        )

    pct_total = 100 * total_done / total_planned if total_planned else 0
    unavailable = sum(1 for row in rows_all if (row.get("postgres") or {}).get("status") == "unavailable")
    integral = sum((row.get("metrics") or {}).get("integral_v2") is True for row in rows_all)

    print("=" * WIDTH)
    print("REVISION 07 - CAMPANA DE CINCO MODELOS".center(WIDTH))
    print(f"{datetime.now():%Y-%m-%d %H:%M:%S}".center(WIDTH))
    print("=" * WIDTH)
    print()
    print(f"{'BLOQUE':<31} {'PROGRESO':<26} {'REG.':<9} CALIDAD")
    print("-" * WIDTH)
    for line in lines:
        print(line)
    print("-" * WIDTH)
    print(f"TOTAL {bar(total_done, total_planned)}  {total_done:>3}/{total_planned:<3} {pct_total:>4.1f}%")
    print(f"Exitos integrales: {integral}   PostgreSQL unavailable: {unavailable}")
    print()
    print("-" * WIDTH)
    print(gpu_line())
    for item in last_run_details(rows_all):
        print(item)
    print()
    print(f"Campana: {unit_state('revision07-campaign.service')}   "
          f"Publicacion: {unit_state('revision07-finalize.service')}   "
          f"Inhibidor: {unit_state('revision07-inhibit.service')}")
    print()
    print("Ctrl+C cierra el monitor. La campana continua en segundo plano.")


def main():
    once = "--once" in sys.argv
    try:
        while True:
            clear()
            render()
            if once:
                break
            time.sleep(5)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()