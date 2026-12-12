"""Selecciona ID públicos sin copiar textos ni referencias de RSchema al repositorio."""

import argparse
import hashlib
import json
import re
from collections import Counter
from pathlib import Path

COMMIT = "5eda099db3d9b768e5b532b5abc9f8fe117be85f"
HASHES = {"annotation.jsonl": "3ab18c248076f2df7ed4f82b3f8e4dc670b6973a1ce5d65caf3930aed9b7c4e4",
          "annotation_ddl.jsonl": "ce17d9aac0acba21b6d91aff9af1d3663ce1598176dea391b04dbfcb16a4f2e6"}


def load(path, *, verify=True):
    if verify and hashlib.sha256(path.read_bytes()).hexdigest() != HASHES[path.name]:
        raise ValueError(f"Hash RSchema incorrecto: {path.name}")
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if len({row["id"] for row in rows}) != len(rows):
        raise ValueError("ID duplicado")
    return {row["id"]: row for row in rows}


def inspect(schemas, ddls):
    candidates, exclusions = [], []
    for identifier in sorted(set(schemas) | set(ddls), key=str):
        reasons = []
        left, right = schemas.get(identifier), ddls.get(identifier)
        if left is None or right is None:
            reasons.append("unpaired_id")
        if left and right and left.get("question") != right.get("question"):
            reasons.append("question_mismatch")
        tables = left.get("answer") if left else None
        if not isinstance(tables, dict):
            reasons.append("schema_shape_unverified")
            tables = {}
        appearances = 0
        universe = set()
        catalog = []
        fk_catalog = []
        fk_count = 0
        for table_name, table in tables.items():
            if not isinstance(table, dict) or not isinstance(table.get("Attributes"), list):
                reasons.append("invalid_table_attributes")
                continue
            columns = table["Attributes"]
            if any(not isinstance(x, str) or not x for x in columns) or len(set(columns)) != len(columns):
                reasons.append("invalid_or_duplicate_columns")
                continue
            if not isinstance(table.get("Primary key"), list) or not set(table["Primary key"]) <= set(columns):
                reasons.append("invalid_primary_key")
            appearances += len(columns)
            for column in columns:
                universe.add((str(table_name), column))
                normalized = re.sub(r"[^a-z0-9]+", "_", f"{table_name}__{column}".lower()).strip("_")
                if not re.fullmatch(r"[a-z][a-z0-9_]*", normalized):
                    reasons.append("name_not_reversibly_normalizable")
                catalog.append({"table": str(table_name), "column": column, "normalized": normalized})
            foreign = table.get("Foreign key")
            fk_count += len(foreign) if isinstance(foreign, (dict, list)) else int(bool(foreign))
            if not isinstance(foreign, dict):
                reasons.append("invalid_fk_shape")
            else:
                for source_column, destination in foreign.items():
                    if not isinstance(destination, dict) or len(destination) != 1:
                        reasons.append("ambiguous_fk_endpoints")
                        continue
                    target_table, target_column = next(iter(destination.items()))
                    if (source_column not in columns or target_table not in tables
                            or target_column not in tables[target_table].get("Attributes", [])):
                        reasons.append("invalid_fk_endpoint")
                        continue
                    fk_catalog.append({"source_table": str(table_name), "source_column": source_column,
                        "target_table": target_table, "target_column": target_column,
                        "role_alias": source_column != target_column,
                        "self_reference": str(table_name) == target_table})
        if not 2 <= len(tables) <= 6:
            reasons.append("table_count")
        if len(universe) > 30:
            reasons.append("universe_over_30")
        if appearances > 30:
            reasons.append("appearances_over_30")
        if any(len(v.get("Attributes", [])) > 14 for v in tables.values() if isinstance(v, dict)):
            reasons.append("table_over_14")
        if any(not isinstance(v, dict) or not v.get("Primary key") for v in tables.values()):
            reasons.append("missing_pk")
        if fk_count == 0:
            reasons.append("no_reference_fk")
        if len({item["normalized"] for item in catalog}) != len(catalog):
            reasons.append("normalized_name_collision")
        if not left or not isinstance(left.get("question"), str) or not left["question"].strip():
            reasons.append("empty_question")
        domain = right.get("domain") if right else None
        sector = domain[0] if isinstance(domain, list) and domain else str(domain)
        record = {"id": identifier, "domain": domain, "sector": sector,
                  "tables": len(tables), "attribute_appearances": appearances,
                  "attribute_universe": len(universe), "foreign_keys_declared": fk_count,
                  "foreign_key_endpoints": fk_catalog if not reasons else [],
                  "role_aware_fk_count": sum(x["role_alias"] for x in fk_catalog),
                  "self_reference_count": sum(x["self_reference"] for x in fk_catalog),
                  "catalog": catalog if not reasons else [], "reasons": sorted(set(reasons))}
        (exclusions if reasons else candidates).append(record)
    return candidates, exclusions


def select(candidates):
    # Tamaños predefinidos; primero seis sectores distintos y 2/2/2 tamaños.
    strata = {"small": [], "medium": [], "large": []}
    for row in candidates:
        key = "small" if row["tables"] <= 3 else "medium" if row["tables"] <= 4 else "large"
        strata[key].append(row)
    for group in strata.values():
        group.sort(key=lambda row: hashlib.sha256(f"revision-v2|{row['id']}".encode()).hexdigest())
    ordered, used_ids, used_sectors = [], set(), set()
    order = ("small", "medium", "large") * 4
    for size in order:
        available = [x for x in strata[size] if x["id"] not in used_ids]
        distinct = [x for x in available if x["sector"] not in used_sectors]
        if not available:
            break
        chosen = (distinct or available)[0]
        ordered.append(chosen)
        used_ids.add(chosen["id"])
        used_sectors.add(chosen["sector"])
    remaining = [x for group in strata.values() for x in group if x["id"] not in used_ids]
    remaining.sort(key=lambda row: hashlib.sha256(f"revision-v2|{row['id']}".encode()).hexdigest())
    ordered.extend(remaining)
    six = ordered[:6]
    twelve = ordered[:12]
    return {"six": [x["id"] for x in ordered[:6]], "twelve": [x["id"] for x in ordered[:12]],
            "alternates": [x["id"] for x in ordered[12:24]],
            "six_sectors": [x["sector"] for x in six],
            "twelve_sectors": [x["sector"] for x in twelve],
            "size_policy": "small=2-3, medium=4, large=5-6; first six 2/2/2; next six 2/2/2",
            "tie_break": "SHA-256(revision-v2|ID) ascendente; preferir sector principal no usado",
            "strata_counts": dict(Counter("small" if x["tables"] <= 3 else "medium" if x["tables"] <= 4 else "large"
                                          for x in candidates))}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--schemas", type=Path, required=True)
    parser.add_argument("--ddl", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=Path("runs/revision-v2/rschema-candidates"))
    args = parser.parse_args()
    if args.schemas.name != "annotation.jsonl" or args.ddl.name != "annotation_ddl.jsonl":
        parser.error("Se esperan los nombres originales de RSchema")
    candidates, exclusions = inspect(load(args.schemas), load(args.ddl))
    output = args.output.resolve()
    allowed = Path("runs/revision-v2").resolve()
    if not output.is_relative_to(allowed):
        parser.error("La salida debe quedar bajo runs/revision-v2")
    output.mkdir(parents=True, exist_ok=True)
    data = {"upstream_commit": COMMIT, "source_sha256": HASHES, "selection": select(candidates),
            "eligible_count": len(candidates), "exclusions": exclusions,
            "status": "technical_candidates_not_expert_adjudicated"}
    if (output / "manifest.json").exists():
        parser.error("La selección ya existe; usa un directorio nuevo")
    selected = set(data["selection"]["twelve"] + data["selection"]["alternates"])
    local_catalog = [item for item in candidates if item["id"] in selected]
    (output / "catalog_local.json").write_text(json.dumps(local_catalog, indent=2, ensure_ascii=False) + "\n")
    (output / "manifest.json").write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps({"eligible": len(candidates), "excluded": len(exclusions), "selection": data["selection"]}))


if __name__ == "__main__":
    main()
