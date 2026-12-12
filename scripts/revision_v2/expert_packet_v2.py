"""Genera instrumentos privados e independientes para adjudicar seis casos RSchema."""

import argparse
import json
from pathlib import Path

from select_rschema import load


def generate(schemas_path, manifest_path, catalog_path, output):
    rows = load(schemas_path)
    ids = json.loads(manifest_path.read_text())["selection"]["six"]
    catalog = {row["id"]: row for row in json.loads(catalog_path.read_text())}
    if len(ids) != 6 or len(set(ids)) != 6 or set(ids) - rows.keys() or set(ids) - catalog.keys():
        raise ValueError("Selección o catálogo incompleto")
    output = output.resolve()
    if not output.is_relative_to(Path("runs/revision-v2").resolve()) or output.exists():
        raise ValueError("Se requiere carpeta privada nueva bajo runs/revision-v2")
    output.mkdir(parents=True)
    for identifier in ids:
        row, meta = rows[identifier], catalog[identifier]
        original = json.dumps(row["answer"], ensure_ascii=False, indent=2)
        aliases = [x for x in meta["foreign_key_endpoints"] if x["role_alias"]]
        for reviewer in ("revisor_1", "revisor_2"):
            text = [f"# {identifier} — {reviewer}", "", "BORRADOR DE APOYO. Sin revisión humana ni adjudicación.",
                    "", "## Requisito original", "", row["question"], "",
                    "## Esquema fuente RSchema, referencia técnica sin validar", "", "```json", original, "```", "",
                    "## Universo semántico de atributos", "", "| Tabla.columna fuente | Identidad de dominio | Rol | Evidencia textual | Supuesto |",
                    "|---|---|---|---|---|", "| ___ | ___ | ___ | ___ | ___ |", "",
                    "## Dependencias funcionales", "", "| Determinante | Dependiente | Evidencia textual o supuesto | Certeza |",
                    "|---|---|---|---|", "| ___ | ___ | ___ | ___ |", "",
                    "## PK y todas las claves candidatas", "", "| Relación | PK propuesta | Claves candidatas | Justificación |",
                    "|---|---|---|---|", "| ___ | ___ | ___ | ___ |", "",
                    "## FK con extremos y roles", "", "| Origen y columnas ordenadas | Destino y columnas ordenadas | Rol | Cardinalidad | Evidencia |",
                    "|---|---|---|---|---|", "| ___ | ___ | ___ | ___ | ___ |", "",
                    "### Alias de rol detectados automáticamente; confirmar identidad semántica", ""]
            text += [f"- {x['source_table']}.{x['source_column']} → {x['target_table']}.{x['target_column']}"
                     for x in aliases] or ["- Ninguno en el catálogo técnico."]
            text += ["", "## Restricciones de negocio", "", "- ___", "",
                     "## Supuestos y ambigüedades", "", "- ___", "",
                     "## Datos sintéticos válidos e inválidos", "", "| Operación | Tabla/valores | Regla probada | SQLSTATE esperado |",
                     "|---|---|---|---|", "| ___ | ___ | ___ | ___ |", "",
                     "## Decisión individual", "", "Revisor: ___  Fecha: ___  Estado: pendiente", ""]
            (output / f"{identifier}-{reviewer}.md").write_text("\n".join(text))
        (output / f"{identifier}-adjudicacion.md").write_text(
            f"# Desacuerdos y adjudicación — {identifier}\n\nEstado: pendiente\n\n"
            "| Elemento | Revisor 1 | Revisor 2 | Acuerdo / justificación | Adjudicador |\n"
            "|---|---|---|---|---|\n| ___ | ___ | ___ | ___ | ___ |\n\n"
            "Hash de referencia adjudicada: ___\nFecha y firmas: ___\n")
        (output / f"{identifier}-diseno-experto.md").write_text(
            f"# Diseño experto independiente — {identifier}\n\nEstado: pendiente\n\n"
            "Diseñador: ___  Fecha: ___\n\nTablas, columnas, PK, claves candidatas y FK: ___\n\n"
            "DF y evidencia textual: ___\n\nDDL y pruebas con datos sintéticos: ___\n\n"
            "Supuestos y decisiones independientes del modelo: ___\n")
    return {"cases": len(ids), "reviewer_forms": len(ids) * 2, "adjudication_forms": len(ids),
            "expert_design_forms": len(ids), "status": "pending_human_review"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--schemas", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--catalog", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(generate(args.schemas, args.manifest, args.catalog, args.output)))


if __name__ == "__main__":
    main()
