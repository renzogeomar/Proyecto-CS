"""Crea fichas locales de seis casos; no distribuir textos RSchema."""

import argparse
import json
from pathlib import Path

from select_rschema import load


def make_forms(schema_path, manifest_path, output):
    schemas = load(schema_path)
    manifest = json.loads(manifest_path.read_text())
    ids = manifest["selection"]["six"]
    if len(ids) != 6 or len(set(ids)) != 6:
        raise ValueError("La selección debe tener seis ID únicos")
    output = output.resolve()
    if not output.is_relative_to(Path("runs/revision-v2").resolve()):
        raise ValueError("Fichas fuera del área privada V2")
    output.mkdir(parents=True, exist_ok=True)
    for identifier in ids:
        row = schemas[identifier]
        target = output / f"{identifier}.md"
        if target.exists():
            raise ValueError("Ficha previa: no sobrescribir")
        parts = [f"# Ficha privada RSchema {identifier}", "", "**No redistribuir. Pendiente de revisión experta.**", "",
                 "## Requisito original", "", row["question"], "", "## Catálogo original de tablas y FK", "",
                 "```json", json.dumps(row["answer"], ensure_ascii=False, indent=2), "```", "",
                 "## Correspondencia semántica de atributos globales", "",
                 "| Tabla y columna original | Atributo de dominio propuesto | Evidencia / rol | Revisor |", "|---|---|---|---|",
                 "| ___ | ___ | ___ | ___ |", "", "## DF y claves", "",
                 "| Determinante | Dependiente | Frase justificativa | Certeza |", "|---|---|---|---|",
                 "| ___ | ___ | ___ | ___ |", "", "## FK compuestas y cardinalidad", "",
                 "| Origen/columnas ordenadas | Destino/columnas ordenadas | Rol | Evidencia |", "|---|---|---|---|",
                 "| ___ | ___ | ___ | ___ |", "", "## Operaciones SQL válidas e inválidas", "", "___", "",
                 "Revisor 1: ___  Fecha: ___", "", "Revisor 2: ___  Fecha: ___", "",
                 "Adjudicación: **pendiente**  Responsable: ___  Fecha: ___", ""]
        with target.open("x") as handle:
            handle.write("\n".join(parts))
    return len(ids)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--schemas", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(make_forms(args.schemas, args.manifest, args.output))


if __name__ == "__main__":
    main()
