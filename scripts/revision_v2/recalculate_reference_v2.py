"""Recalcula propiedades matemáticas de una ficha revisada en un archivo nuevo."""

import argparse
import json
from pathlib import Path

from draft_references_semantic_v2 import global_candidate_keys
from draft_references_v2 import normalize
from pilot_ollama import ROOT, atomic_json

from modelador.core import (
    audit_model,
    candidate_keys,
    canonical_cover,
    closure,
    parse_fds,
    projected_fds,
    synthesize_3nf,
)


def recalculate(reference):
    item = json.loads(json.dumps(reference))
    source = item["published_schema"]
    occurrences = item["physical_attribute_occurrences"]
    lookup = {(x["table"], x["column"]): x["semantic_id"] for x in occurrences}
    physical = {(table, column) for table, info in source.items() for column in info["Attributes"]}
    if set(lookup) != physical or len(lookup) != len(occurrences):
        raise ValueError("Correspondencia física no reversible o incompleta")
    attrs = sorted(set(lookup.values()))
    published_keys = [{"table": table, "columns": sorted({lookup[table, col] for col in info["Primary key"]}),
                       "origin": "published_primary_key"} for table, info in source.items()]
    if item["published_primary_keys"] != published_keys or item["expected_primary_keys"] != [
            row["columns"] for row in published_keys]:
        raise ValueError("Las PK publicadas no coinciden con el mapeo físico; documenta variantes aparte")
    published_edges = {(table, col, target, target_col)
        for table, info in source.items() for col, endpoint in info.get("Foreign key", {}).items()
        for target, target_col in endpoint.items()}
    recorded_edges = {(fk["source_table_original"], fk["source_column_original"],
                       fk["target_table_original"], fk["target_column_original"])
                      for fk in item["expected_foreign_keys"]}
    if recorded_edges != published_edges or len(item["expected_foreign_keys"]) != len(published_edges):
        raise ValueError("Las FK no corresponden exactamente al esquema publicado")
    for fk in item["expected_foreign_keys"]:
        origin = (fk["source_table_original"], fk["source_column_original"])
        target = (fk["target_table_original"], fk["target_column_original"])
        if (fk["source_columns"] != [lookup[origin]] or fk["target_columns"] != [lookup[target]] or
                fk["identity_shared"] != (lookup[origin] == lookup[target])):
            raise ValueError("Extremos FK incompatibles con las identidades semánticas")
        role = "same_identifier_candidate" if origin[1] == target[1] else origin[1]
        if fk["role"] != role:
            raise ValueError("Rol FK publicado alterado")
    item["attributes"] = attrs
    item["semantic_attribute_count"] = len(attrs)
    item["physical_occurrence_count"] = len(occurrences)
    entity_attrs = {table: sorted({lookup[table, col] for col in info["Attributes"]})
                    for table, info in source.items()}
    item["entity_attributes"] = entity_attrs
    parsed = parse_fds(item["functional_dependencies"], attrs)
    item["minimal_cover"] = [{"determinant": sorted(left), "dependent": [right]}
                             for left, right in canonical_cover(parsed)]
    item["global_candidate_keys"] = global_candidate_keys(attrs, parsed)
    item["key_closures"] = [{"table": key["table"], "key": key["columns"],
                             "closure": sorted(closure(key["columns"], parsed))}
                            for key in item["published_primary_keys"]]
    item["local_candidate_keys"] = [{"table": table,
        "keys": [sorted(key) for key in candidate_keys(columns, projected_fds(columns, parsed))],
        "method": "computed_from_projected_fds"} for table, columns in entity_attrs.items()]
    item["deterministic_synthesis"] = synthesize_3nf(attrs, parsed)
    audit = audit_model(attrs, item["functional_dependencies"], item["deterministic_synthesis"])
    item["deterministic_audit"] = {key: audit[key] for key in
        ("valid_3nf", "missing_attributes", "unpreserved_dependencies", "lossless_join")}
    parts, audits = [], []
    for table, columns in entity_attrs.items():
        local = projected_fds(columns, parsed)
        rules = [{"determinant": sorted(left), "dependent": [right]} for left, right in local]
        tables = synthesize_3nf(columns, local)
        for index, candidate in enumerate(tables, 1):
            candidate["name"] = f"{normalize(table, 'entity')}_{index}"
        local_audit = audit_model(columns, rules, tables)
        parts.append({"entity": table, "tables": tables})
        audits.append({"entity": table, "valid_3nf": local_audit["valid_3nf"],
                       "preserved": not local_audit["unpreserved_dependencies"],
                       "lossless_join": local_audit["lossless_join"]})
    item["entity_local_synthesis"] = parts
    item["entity_local_audit"] = audits
    return item


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    output = args.output.resolve()
    if output.exists() or not output.is_relative_to((ROOT / "runs/revision-v2").resolve()):
        parser.error("Salida privada nueva bajo V2 obligatoria")
    output.parent.mkdir(parents=True, exist_ok=True)
    item = recalculate(json.loads(args.input.read_text()))
    atomic_json(output, item)
    print(json.dumps({"attributes": len(item["attributes"]), "tables": len(item["entity_local_synthesis"])}))
