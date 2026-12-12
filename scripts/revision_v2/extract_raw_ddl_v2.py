"""Extrae DDL idénticos de dos puestos aceptados sin modificar el piloto."""

import argparse
import hashlib
import json
from pathlib import Path

SLOTS = ("deepseek-raw-prefill-1536-single", "deepseek-raw-prefill-8192-single")


def extract(source, output):
    output = output.resolve()
    if not output.is_relative_to(Path("runs/revision-v2").resolve()) or output.exists():
        raise ValueError("Destino V2 nuevo obligatorio")
    records = [json.loads((source / f"{slot}.json").read_text()) for slot in SLOTS]
    if any(x["run"]["status"] != "ok" for x in records):
        raise ValueError("Diseño fuente no aceptado")
    ddls = [x["run"]["artifact"]["ddl"] for x in records]
    if not ddls[0] or ddls[0] != ddls[1]:
        raise ValueError("Los DDL raw-prefill no son idénticos")
    output.mkdir(parents=True)
    manifest = {}
    for slot, ddl in zip(SLOTS, ddls, strict=True):
        (output / f"{slot}.sql").write_text(ddl)
        manifest[slot] = {"source_sha256": hashlib.sha256((source / f"{slot}.json").read_bytes()).hexdigest(),
                          "ddl_sha256": hashlib.sha256(ddl.encode()).hexdigest(),
                          "status": "extracted_not_executed"}
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(extract(args.source, args.output)))


if __name__ == "__main__":
    main()
