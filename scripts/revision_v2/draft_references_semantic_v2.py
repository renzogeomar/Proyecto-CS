"""Borradores privados V2.1: apariciones reversibles e identidades semánticas separadas."""

import argparse
import hashlib
import json
from itertools import combinations
from pathlib import Path

from draft_references_v2 import AMBIGUITIES, EVIDENCE, SOURCE, card, normalize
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

ALTERNATIVES = {
    "67552f0a13602ec03b41a7dc": "PK publicada (Project ID, Inspector ID, Inspection Date); alternativa InspectionID como clave de evento, con UNIQUE compuesto solo si la regla de negocio la justifica.",
    "67552f0a13602ec03b41a7ee": "PK de aprobación publicada (Approver ID, Application Number, Approval Date); alternativa ApprovalActionID para etapas repetidas en una fecha.",
    "67552f0a13602ec03b41a8ff": "Phone: PK compuesta publicada; confirmar si se repiten números entre personas. Driver ID y User ID conservan roles separados aunque referencien Personnel ID.",
    "67552f0a13602ec03b41a938": "PK de Operation Log publicada (Log ID, User ID, Operation Time); alternativa OperationID si hay operaciones simultáneas; completar permisos y rol ausentes.",
    "67552f0b13602ec03b41aaec": "PK publicada de Registration (Student ID, Course ID); alternativa RegistrationID o incluir periodo si se permiten reinscripciones.",
    "67552f0a13602ec03b41a7c8": "PK compuestas de producción/venta publicadas; alternativas RecordID para eventos simultáneos. Storage Time está ausente del esquema fuente.",
}


def global_candidate_keys(attributes, rules):
    """Enumera claves mínimas del universo sin aplicar el límite de ancho de una tabla."""
    universe = set(attributes)
    mandatory = universe - {right for _, right in rules}
    optional = sorted(universe - mandatory)
    if len(optional) > 18:
        raise ValueError("Enumeración global demasiado amplia; registrar límite explícito")
    keys = []
    for width in range(len(optional) + 1):
        for extra in combinations(optional, width):
            candidate = frozenset(mandatory | set(extra))
            if not any(key <= candidate for key in keys) and universe <= closure(candidate, rules):
                keys.append(candidate)
    return [sorted(key) for key in keys]


def build(case):
    source_path, question, published = card(case)
    physical = {(table, col): normalize(table, col) for table, info in published.items()
                for col in info["Attributes"]}
    semantic = dict(physical)
    fks = []
    for table, info in published.items():
        for col, endpoint in info.get("Foreign key", {}).items():
            target, target_col = next(iter(endpoint.items()))
            # Igual nombre y FK explícita: identidad compartida candidata.
            # El alias con nombre diferente permanece como atributo de rol.
            shared = col == target_col and target_col in published[target]["Primary key"]
            if shared:
                semantic[(table, col)] = semantic[(target, target_col)]
            fks.append({"source_table_original": table, "source_column_original": col,
                        "target_table_original": target, "target_column_original": target_col,
                        "role": "same_identifier_candidate" if shared else col,
                        "identity_shared": shared,
                        "value_equality": "foreign_key_on_non_null_value",
                        "entity_identity": normalize(target, target_col),
                        "status": "published_fk_researcher_review_pending"})
    occurrences = [{"table": table, "column": col, "physical_id": identifier,
                    "semantic_id": semantic[(table, col)], "identity_kind":
                        "shared_fk_candidate" if semantic[(table, col)] != identifier else "own_or_role"}
                   for (table, col), identifier in physical.items()]
    attrs = sorted(set(semantic.values()))
    rules, pks, local_keys, evidence, table_attrs = [], [], [], [], {}
    for table, info in published.items():
        columns = sorted({semantic[(table, col)] for col in info["Attributes"]})
        table_attrs[table] = columns
        pk = sorted({semantic[(table, col)] for col in info["Primary key"]})
        pks.append({"table": table, "columns": pk, "origin": "published_primary_key"})
        citation = next((phrase for name, phrase in EVIDENCE[case] if name == table), None)
        if citation and citation not in question:
            raise ValueError("Evidencia textual ausente")
        evidence.append({"table": table, "phrase": citation,
                         "status": "explicit_text" if citation else "published_structure_only"})
        for dependent in columns:
            if dependent not in pk:
                rules.append({"determinant": pk, "dependent": [dependent],
                              "origin": "published_primary_key", "table": table,
                              "text_evidence": citation})
    parsed = parse_fds(rules, attrs)
    for table, columns in table_attrs.items():
        projected = projected_fds(columns, parsed)
        local_keys.append({"table": table,
                           "keys": [sorted(key) for key in candidate_keys(columns, projected)],
                           "method": "computed_from_projected_fds"})
    global_keys = global_candidate_keys(attrs, parsed)
    synthesized = synthesize_3nf(attrs, parsed)
    audit = audit_model(attrs, rules, synthesized)
    entity_synthesis = []
    entity_audits = []
    for table, columns in table_attrs.items():
        local = projected_fds(columns, parsed)
        local_rules = [{"determinant": sorted(left), "dependent": [right]} for left, right in local]
        local_tables = synthesize_3nf(columns, local)
        for index, candidate in enumerate(local_tables, 1):
            candidate["name"] = f"{normalize(table, 'entity')}_{index}"
        local_audit = audit_model(columns, local_rules, local_tables)
        entity_synthesis.append({"entity": table, "tables": local_tables})
        entity_audits.append({"entity": table, "valid_3nf": local_audit["valid_3nf"],
                              "preserved": not local_audit["unpreserved_dependencies"],
                              "lossless_join": local_audit["lossless_join"]})
    for fk in fks:
        source, target = fk["source_table_original"], fk["target_table_original"]
        fk.update({"source_key": next(x["columns"] for x in pks if x["table"] == source),
                   "target_key": next(x["columns"] for x in pks if x["table"] == target),
                   "source_columns": [semantic[(source, fk["source_column_original"])]],
                   "target_columns": [semantic[(target, fk["target_column_original"])]]})
    return {"case": case, "reference_level": "semantic_v2", "adjudication_status":
            "draft_pending_researcher_review", "source_card_sha256": hashlib.sha256(source_path.read_bytes()).hexdigest(),
            "question_sha256": hashlib.sha256(question.encode()).hexdigest(),
            "published_schema_sha256": hashlib.sha256(json.dumps(published, sort_keys=True,
                                                 ensure_ascii=False).encode()).hexdigest(),
            "upstream_commit": json.loads((SOURCE / "manifest.json").read_text())["upstream_commit"],
            "question": question, "published_schema": published,
            "physical_attribute_occurrences": occurrences, "attribute_mapping": occurrences,
            "physical_occurrence_count": len(occurrences), "semantic_attribute_count": len(attrs),
            "attributes": attrs, "entity_attributes": table_attrs,
            "functional_dependencies": rules, "fd_evidence": evidence,
            "published_primary_keys": pks,
            "expected_primary_keys": [item["columns"] for item in pks],
            "local_candidate_keys": local_keys, "global_candidate_keys": global_keys,
            "expected_foreign_keys": fks, "expected_table_count": len(published),
            "minimal_cover": [{"determinant": sorted(left), "dependent": [right]}
                              for left, right in canonical_cover(parsed)],
            "key_closures": [{"table": item["table"], "key": item["columns"],
                              "closure": sorted(closure(item["columns"], parsed))} for item in pks],
            "deterministic_synthesis": synthesized,
            "entity_local_synthesis": entity_synthesis, "entity_local_audit": entity_audits,
            "baseline_policy": "entity_local_no_global_key_bridge",
            "deterministic_audit": {key: audit[key] for key in
                ("valid_3nf", "missing_attributes", "unpreserved_dependencies", "lossless_join")},
            "ambiguities": AMBIGUITIES[case], "structural_alternative": ALTERNATIVES[case],
            "researcher_decisions": {"textual_fds": None, "schema_pk_as_domain_rule": None,
                                     "role_aliases": None, "ambiguities": None,
                                     "alternatives": None, "approval": None}}


def write(output):
    output = output.resolve()
    if output.exists() or not output.is_relative_to((ROOT / "runs/revision-v2").resolve()):
        raise ValueError("Carpeta privada nueva bajo V2 requerida")
    output.mkdir(parents=True)
    rows = []
    for case in EVIDENCE:
        item = build(case)
        target = output / f"{case}.json"
        atomic_json(target, item)
        links = "\n".join(f"- `{x['table']}.{x['column']}` → `{x['semantic_id']}`"
                          + (" (FK, identidad compartida candidata)" if x["identity_kind"] == "shared_fk_candidate" else "")
                          for x in item["physical_attribute_occurrences"])
        md = f"""# Borrador semántico privado {case} — sin aprobación

SHA ficha fuente `{item['source_card_sha256']}`; requisito `{item['question_sha256']}`; esquema `{item['published_schema_sha256']}`. Procedencia RSchema/Text2Schema `{item['upstream_commit']}`.

## Requisito original

{item['question']}

## Apariciones físicas y atributos globales

{item['physical_occurrence_count']} apariciones; {item['semantic_attribute_count']} identidades semánticas candidatas. Cada aparición conserva tabla y columna originales.

{links}

## Evidencia y restricciones

Las PK y FK publicadas están en el JSON. `fd_evidence` distingue frases explícitas de estructura publicada. Una FK impone igualdad de valores no nulos y referencia a entidad; no implica que dos nombres de rol tengan igual identidad de atributo. `local_candidate_keys` y `global_candidate_keys` se calcularon, no se copiaron de las PK.

## Variante estructural

{item['structural_alternative']}

## Ambigüedades

""" + "\n".join(f"- {x}" for x in item["ambiguities"]) + """

## Verificación y revisión propia

`minimal_cover`, `key_closures`, `deterministic_synthesis` y `deterministic_audit` están en el JSON. La auditoría matemática no confirma que las DF estructurales sean verdades del dominio. Revisar identidad compartida, PK local, variantes de sensibilidad y datos válidos/invalidos antes de completar `researcher_decisions`. No hay firma ni dictamen de especialistas.
"""
        (output / f"{case}.md").write_text(md)
        rows.append({"case": case, "sha256": hashlib.sha256(target.read_bytes()).hexdigest(),
                     "status": "draft_pending_researcher_review"})
    atomic_json(output / "manifest.json", {"rows": rows, "status": "six_private_drafts_unapproved"})
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps({"drafts": len(write(args.output))}))
