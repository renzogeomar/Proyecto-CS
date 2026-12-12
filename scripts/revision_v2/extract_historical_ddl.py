"""Extrae sin modificar tres DDL Qwen 4B Single del manifiesto V1."""

import argparse
import csv
import hashlib
import json
from pathlib import Path

from reanalyze import verify_v1

ROOT = Path(__file__).resolve().parents[2]


def extract(output):
    rows, manifest, _ = verify_v1(ROOT)
    output = output.resolve()
    if not output.is_relative_to((ROOT / "runs/revision-v2").resolve()):
        raise ValueError("Destino fuera de V2")
    output.mkdir(parents=True, exist_ok=True)
    records = []
    for case in ("matricula_universitaria", "pedidos_tienda", "citas_clinica"):
        candidates = [x for x in rows if x["repetition"] == "1" and x["configuration"] == "qwen4b"
                      and x["case"] == case and x["mode"] == "single" and x["load_state"] == "cold"]
        if len(candidates) != 1:
            raise ValueError("Selección histórica no única")
        row = candidates[0]
        source = ROOT / row["evidence"]
        if hashlib.sha256(source.read_bytes()).hexdigest() != manifest[row["evidence"]]:
            raise ValueError("Hash histórico incorrecto")
        ddl = json.loads(source.read_text())["run"]["artifact"]["ddl"]
        target = output / f"{case}.sql"
        if target.exists():
            raise ValueError("Salida previa: no sobrescribir")
        with target.open("x") as handle:
            handle.write(ddl)
        records.append({"case": case, "run_id": row["run_id"], "evidence": row["evidence"],
                        "evidence_sha256": manifest[row["evidence"]], "ddl_sha256": hashlib.sha256(ddl.encode()).hexdigest()})
    with (output / "manifest.csv").open("x", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(records[0]))
        writer.writeheader()
        writer.writerows(records)
    return records


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(extract(args.output), ensure_ascii=False))


if __name__ == "__main__":
    main()
