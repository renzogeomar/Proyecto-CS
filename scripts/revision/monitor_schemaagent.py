"""Muestra el avance de la campaña de SchemaAgent: los 6 casos y el interior de cada uno.

Uso:  python3 scripts/revision/monitor_schemaagent.py [--once] [--directorio RUTA]
"""
import argparse
import json
import re
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

WORK = Path(__file__).resolve().parents[2] / ".revision"
CAMPAIGN = WORK / "campana-schemaagent-reintento"

# Los mensajes del grupo externo y del bucle conceptual quedan en el log de autogen.
MESSAGE = re.compile(
    r'id\\":\\"([0-9a-f-]{36})\\",\\"source\\":\\"([A-Za-z_]+)\\",\\"models_usage\\":'
    r'(?:\{[^}]*\}|null),\\"metadata\\":\{\},\\"created_at\\":\\"([0-9T:.\-]+)Z'
)
USAGE = re.compile(
    r'id\\":\\"([0-9a-f-]{36})\\",\\"source\\":\\"[A-Za-z_]+\\",\\"models_usage\\":'
    r'\{\\"prompt_tokens\\":(\d+),\\"completion_tokens\\":(\d+)\}'
)
STAMP = re.compile(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)", re.M)

OUTER = ("ManagerAgent", "society_of_mind", "LogicalDesignerAgent", "QAAgent", "ExecutionAgent")
INNER = ("ConceptualDesignerAgent", "ConceptualReviewerAgent")
MAX_MESSAGES = 15  # max_messages_termination del SelectorGroupChat externo

LABEL = {
    "ManagerAgent": "requisitos",
    "society_of_mind": "diseño conceptual",
    "LogicalDesignerAgent": "diseño lógico",
    "QAAgent": "control de calidad",
    "ExecutionAgent": "ejecución",
    "ConceptualDesignerAgent": "  diseñador",
    "ConceptualReviewerAgent": "  revisor",
}

GREEN, RED, YELLOW, DIM, BOLD, OFF = "\033[32m", "\033[31m", "\033[33m", "\033[2m", "\033[1m", "\033[0m"


def human(seconds):
    if seconds is None:
        return "—"
    seconds = max(0, int(seconds))
    return f"{seconds // 60:d}:{seconds % 60:02d}"


def bar(done, total, width=14):
    filled = min(width, round(width * done / total)) if total else 0
    return "█" * filled + "░" * (width - filled)


def read_trace(path):
    """Devuelve el interior de una traza de SchemaAgent a partir de su execution.log."""
    log = path / "execution.log"
    if not log.is_file():
        return None
    text = log.read_text(errors="replace")
    order, times = {}, {}
    for identifier, source, created in MESSAGE.findall(text):
        order.setdefault(identifier, source)
        times.setdefault(identifier, created)
    sequence = sorted(order.items(), key=lambda pair: times[pair[0]])
    tokens = {}
    for identifier, prompt, completion in USAGE.findall(text):
        tokens[identifier] = (int(prompt), int(completion))
    stamps = STAMP.findall(text)
    started = datetime.fromisoformat(stamps[0]) if stamps else None
    last = datetime.fromisoformat(stamps[-1]) if stamps else None
    outer = [source for _, source in sequence if source in OUTER]
    inner = [source for _, source in sequence if source in INNER]
    return {
        "outer": outer, "inner": inner, "last": last, "started": started,
        "prompt": sum(p for p, _ in tokens.values()),
        "completion": sum(c for _, c in tokens.values()),
        "calls": len(tokens),
        "size": log.stat().st_size,
    }


def cycles(outer):
    """Vueltas completas del pipeline: cada una arranca con la sociedad-de-mente."""
    return sum(1 for source in outer if source == "society_of_mind")


def describe(state):
    """Fase actual, avance del grupo externo y bucle conceptual en curso."""
    outer, inner = state["outer"], state["inner"]
    last = outer[-1] if outer else (inner[-1] if inner else None)
    return {
        "last": last,
        "phase": LABEL.get(last, last) if last else "arrancando",
        "outer": len(outer),
        "inner": len(inner),
        "rounds": cycles(outer),
        "agents": Counter([*outer, *inner]),
    }


def load_runs(directory):
    rows = {}
    for path in sorted((directory / "runs").glob("[0-9]*.json")):
        try:
            row = json.loads(path.read_text())
        except json.JSONDecodeError:
            continue
        rows[row["case"]] = row
    return rows


def status_cell(status):
    return {
        "schema_returned": f"{GREEN}esquema{OFF}",
        "invalid_schema": f"{RED}esquema inválido{OFF}",
        "no_schema": f"{RED}sin esquema{OFF}",
        "runner_error": f"{RED}fallo del runner{OFF}",
        "timeout": f"{YELLOW}tiempo agotado{OFF}",
    }.get(status, status)


def report(directory, case_timeout):
    manifest = json.loads((directory / "manifest.json").read_text())
    cases = manifest["cases"]
    runs = load_runs(directory)
    traces = {path.name.split("-")[0]: path for path in (directory / "traces").glob("*") if path.is_dir()}
    now = datetime.now()
    print(f"{BOLD}SchemaAgent{OFF} · {directory.name} · {manifest['protocol']['model']}")
    print(f"{len(runs)}/{len(cases)} casos cerrados · timeout {case_timeout // 60} min/caso · "
          f"{now.strftime('%d/%m/%Y %H:%M:%S')}\n")
    print(f"{'#':>2}  {'caso':26s} {'estado':16s} {'tiempo':>7s}  {'avance dentro del caso':38s}")
    for position, case in enumerate(cases, 1):
        recorded = runs.get(case)
        trace = traces.get(case)
        state = read_trace(trace) if trace else None
        if recorded:
            detail = status_cell(recorded["status"])
            if recorded["status"] == "schema_returned":
                f1 = (recorded.get("relations") or {}).get("f1")
                fk = (recorded.get("foreign_keys") or {}).get("f1")
                detail += f"{DIM}  f1 relaciones {f1} · fk {fk}{OFF}" if f1 is not None else ""
            print(f"{position:>2}  {case:26s} {detail:16s} {human(recorded.get('seconds')):>7s}")
            continue
        if not state:
            print(f"{position:>2}  {case:26s} {DIM}pendiente{OFF}")
            continue
        info = describe(state)
        elapsed = (now - state["started"]).total_seconds() if state["started"] else None
        leftover = case_timeout - elapsed if elapsed is not None else None
        colour = RED if (leftover or 0) < 120 else YELLOW if (leftover or 0) < 300 else GREEN
        print(f"{position:>2}  {case:26s} {YELLOW}en curso{OFF}  {human(elapsed):>7s}  "
              f"{colour}{bar(info['outer'], MAX_MESSAGES)}{OFF} {info['outer']:2d}/{MAX_MESSAGES} mensajes")
        print(f"      {DIM}fase{OFF} {info['phase']:20s} {DIM}·{OFF} bucle conceptual "
              f"#{info['rounds']} ({info['inner']} mensajes)  {DIM}·{OFF} quedan {human(leftover)}")
        print(f"      {DIM}llamadas {state['calls']} · prompt {state['prompt']:,} · "
              f"generado {state['completion']:,} tokens · log {state['size'] / 1e6:.1f} MB{OFF}".replace(",", " "))
        idle = (now - state["last"]).total_seconds() if state["last"] else None
        stalled = f"{YELLOW}sin escribir desde hace {human(idle)}{OFF}" if idle and idle > 90 else f"{DIM}activo{OFF}"
        print(f"      {DIM}último{OFF} {(info['last'] or '—'):20s} {stalled}")
        agents = " · ".join(f"{name} {count}" for name, count in info["agents"].most_common()) or "—"
        print(f"      {DIM}reparto{OFF} {agents}")
    print(f"\n{DIM}Ctrl+C cierra este contador. La campaña continúa.{OFF}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directorio", type=Path, default=CAMPAIGN)
    parser.add_argument("--timeout", type=int, default=1200, help="design_timeout_seconds del protocolo")
    parser.add_argument("--intervalo", type=float, default=5)
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    try:
        while True:
            if not args.once:
                print("\033[2J\033[H", end="")
            report(args.directorio, args.timeout)
            if args.once:
                break
            time.sleep(args.intervalo)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
