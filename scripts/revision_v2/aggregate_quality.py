"""Agrega calidad histórica V1/V2 sin volver a puntuar ni tocar la salida 2.0.0."""

import argparse
import csv
import hashlib
import json
from collections import defaultdict
from pathlib import Path


def artifact_fingerprint(row, root):
    evidence = json.loads((root / row["evidence"]).read_text())
    artifact = (evidence.get("run") or {}).get("artifact") or {}
    value = {"analysis": artifact.get("analysis"), "tables": artifact.get("tables")}
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def aggregate(rows, *, root=None, collapse_repetition=False):
    groups = defaultdict(list)
    for row in rows:
        key = (("all" if collapse_repetition else row["repetition"]), row["configuration"], row["profile"],
               row["case"], row["mode"], row["seed"])
        groups[key].append(row)
    result = []
    for key, members in sorted(groups.items()):
        fields = ("integral_success_v1", "fd_equivalent_v2", "fk_exact_v2", "fd_status_v2", "fk_status_v2")
        concordant = all(len({m[field] for m in members}) == 1 for field in fields)
        fingerprints = [artifact_fingerprint(m, root) for m in members] if root else []
        artifact_identity = len(set(fingerprints)) == 1 if fingerprints else None
        row = dict(zip(("repetition", "configuration", "profile", "case", "mode", "seed"), key))
        row.update({"measurements": len(members), "concordant": concordant,
                    "artifact_identity": artifact_identity, "artifact_sha256": ";".join(fingerprints),
                    "run_ids": ";".join(x["run_id"] for x in members),
                    "evidence": ";".join(x["evidence"] for x in members)})
        row.update({field: members[0][field] if concordant else "discordant" for field in fields})
        result.append(row)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=Path("runs/revision-v2/reanalisis-v1/resultados_por_ejecucion.csv"))
    parser.add_argument("--output", type=Path, default=Path("runs/revision-v2/agregados-v2-2"))
    args = parser.parse_args()
    output = args.output.resolve()
    if not output.is_relative_to(Path("runs/revision-v2").resolve()) or output == args.input.parent.resolve():
        parser.error("Salida nueva bajo runs/revision-v2, separada del evaluador 2.0.0")
    with args.input.open(newline="") as handle:
        rows = list(csv.DictReader(handle))
    if len(rows) != 68:
        parser.error("Se requieren los 68 registros del corte")
    root = Path(__file__).resolve().parents[2]
    aggregate_rows = aggregate(rows, root=root)
    distinct_rows = aggregate(rows, root=root, collapse_repetition=True)
    output.mkdir(parents=True, exist_ok=True)
    target = output / "calidad_por_celda.csv"
    if target.exists() or (output / "calidad_combinaciones_distintas.csv").exists():
        parser.error("La salida versionada ya existe; elige un directorio nuevo")
    with target.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(aggregate_rows[0]))
        writer.writeheader()
        writer.writerows(aggregate_rows)
    with (output / "calidad_combinaciones_distintas.csv").open("x", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(distinct_rows[0]))
        writer.writeheader()
        writer.writerows(distinct_rows)
    denominators = {"attempts": len(rows), "unique_cells": len(aggregate_rows),
                    "distinct_combinations": len(distinct_rows),
                    "r1_cells": sum(x["repetition"] == "1" for x in aggregate_rows),
                    "r1_success": sum(x["repetition"] == "1" and x["integral_success_v1"] == "True" for x in aggregate_rows),
                    "fd_evaluable_attempts": sum(x["fd_status_v2"] == "evaluable" for x in rows),
                    "fd_equivalent_attempts": sum(x["fd_equivalent_v2"] == "True" for x in rows),
                    "fd_equivalent_all_attempts_rate": sum(x["fd_equivalent_v2"] == "True" for x in rows) / len(rows),
                    "fd_equivalent_evaluable_rate": sum(x["fd_equivalent_v2"] == "True" for x in rows) /
                    sum(x["fd_status_v2"] == "evaluable" for x in rows),
                    "discordant_cells": sum(not x["concordant"] for x in aggregate_rows),
                    "artifact_mismatch_cells": sum(x["artifact_identity"] is False for x in aggregate_rows),
                    "discordant_distinct_combinations": sum(not x["concordant"] for x in distinct_rows),
                    "artifact_mismatch_distinct_combinations": sum(x["artifact_identity"] is False for x in distinct_rows)}
    (output / "resumen.json").write_text(json.dumps(denominators, indent=2) + "\n")
    print(json.dumps(denominators))


if __name__ == "__main__":
    main()
