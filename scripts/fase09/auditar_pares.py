"""Recalcula los conteos de la revisión a partir de la copia privada extraída."""

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path

PRELIMINARES = ("preliminar-gpu-libre-20261206", "preliminar-tres-modelos")
BLOQUES = (*PRELIMINARES, "campana-semillas", "campana-rschema-muestra",
           "campana-presupuesto-1536", "campana-presupuesto-3072", "preflight")
PIDS_WARCRAFT = {"233107", "227624"}


def read_json(path):
    return json.loads(path.read_bytes())


def registros(directory, plan_key, record_key):
    plan = read_json(directory / "manifest.json")[plan_key]
    for path in sorted((directory / "runs").glob("*.json")):
        index = int(path.stem) - 1
        row = read_json(path)
        if not 0 <= index < len(plan) or row[record_key] != plan[index]:
            raise ValueError(f"Registro ajeno al manifiesto: {path}")
        yield path, row


def fila_publica(path, row):
    task = row["task"]
    return {
        "puesto": int(path.stem),
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "modelo": task["configuration"],
        "modo": task["method"],
        "semilla": task["seed"],
        "carga": task["load"],
        "ddl_aprobado": row["postgres"]["status"] == "passed",
        "integral_aplicable": row["metrics"]["integral_v2_applicable"],
        "integral_aprobado": row["metrics"]["integral_v2"] is True,
    }


def conteo(rows):
    return {
        "registros": len(rows),
        "ddl_aprobados": sum(row["ddl_aprobado"] for row in rows),
        "integrales_elegibles": sum(row["integral_aplicable"] for row in rows),
        "integrales_aprobados": sum(row["integral_aprobado"] for row in rows),
    }


def auditar(root):
    revision = root / ".revision"
    raw = {name: list(registros(revision / name, "tasks", "task")) for name in BLOQUES}
    public = {name: [fila_publica(path, row) for path, row in group]
              for name, group in raw.items()}
    pilot_tasks = [tuple(sorted(row["task"].items())) for name in PRELIMINARES for _, row in raw[name]]
    if len(pilot_tasks) != len(set(pilot_tasks)):
        raise ValueError("Puesto duplicado en el piloto")
    pilot = [row for name in PRELIMINARES for row in public[name] if row["carga"] == "quality"]
    external = raw["campana-rschema-muestra"]

    def pids(row):
        return {str(pid) for sample in row["resources"]
                for pid in sample.get("other_gpu_mib_by_pid", {})}

    replacements = [
        {
            "puesto": int(path.stem),
            "inicio_utc": row["run"]["started_at"],
            "estado": row["run"]["status"],
            "muestras_recursos": len(row["resources"]),
            "pid_documentado_detectado": bool(pids(row) & PIDS_WARCRAFT),
        }
        for path, row in external if 21 <= int(path.stem) <= 23
    ]
    sa = revision / "campana-schemaagent-reintento"
    attempts = list(registros(sa, "cases", "case"))
    traces = sorted((sa / "traces").glob("*/execution.log"))
    linked = [(sa / row["trace"]).name for _, row in attempts]
    baseline = read_json(revision / "baseline-corte-20261210/campana.json")["schemaagent"]
    summary = {
        "piloto_calidad": conteo(pilot),
        "bloques": {name: conteo(rows) for name, rows in public.items()},
        "rschema_corte_limpio_historico": read_json(revision / "resumen-limpio.json")["Muestra RSchema"],
        "rschema_exclusion_documentada": {
            "puestos_originales": [21, 22, 23],
            "fuente": ".revision/LIMPIEZA-20261212.md",
            "registros_finales_en_puestos_reutilizados": replacements,
            "registros_finales_con_pids_documentados": sum(bool(pids(row) & PIDS_WARCRAFT) for _, row in external),
        },
        "schemaagent": {
            "resumen_congelado": baseline,
            "plan_reintento": len(read_json(sa / "manifest.json")["cases"]),
            "json_reintento": len(attempts),
            "estados_reintento": dict(Counter(row["status"] for _, row in attempts)),
            "trazas_execution_log": len(traces),
            "trazas_vinculadas_por_json": sum(t.parent.name in linked for t in traces),
        },
    }
    return summary, public


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("copia_pares", type=Path)
    parser.add_argument("salida", type=Path)
    args = parser.parse_args()
    summary, public = auditar(args.copia_pares)
    args.salida.mkdir(parents=True, exist_ok=True)
    for filename, data in (("PARES_AGREGADOS.json", summary), ("PARES_METRICAS_POR_PUESTO.json", public)):
        (args.salida / filename).write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
