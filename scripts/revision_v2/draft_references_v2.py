"""Prepara borradores PRIVADOS de seis referencias; ninguna queda aprobada."""

import argparse
import hashlib
import json
import re
from pathlib import Path

from pilot_ollama import ROOT, atomic_json

from modelador.core import (
    audit_model,
    canonical_cover,
    closure,
    parse_fds,
    synthesize_3nf,
)

SOURCE = ROOT / "runs/revision-v2/rschema-candidatos-v2"
EVIDENCE = {
    "67552f0a13602ec03b41a7dc": [],
    "67552f0a13602ec03b41a7ee": [("Loan Application", "Each loan application shall include a unique Application Number")],
    "67552f0a13602ec03b41a8ff": [
        ("Personnel", "Each employee is identified by a unique ID"),
        ("Vehicle", "Each vehicle is identified by a unique VIN"),
        ("User Phone Table", "uniquely identified by a composite Primary key of ID and Number"),
    ],
    "67552f0a13602ec03b41a938": [],
    "67552f0b13602ec03b41aaec": [],
    "67552f0a13602ec03b41a7c8": [],
}
AMBIGUITIES = {
    "67552f0a13602ec03b41a7dc": ["La fecha no necesariamente distingue dos inspecciones del mismo inspector y proyecto."],
    "67552f0a13602ec03b41a7ee": ["Etapas múltiples del mismo aprobador en una fecha podrían colisionar con la PK publicada."],
    "67552f0a13602ec03b41a8ff": ["Driver ID y User ID son roles de Personnel ID, no identidades de dominio nuevas; la unicidad del teléfono se expresa en el requisito."],
    "67552f0a13602ec03b41a938": ["El requisito pide permisos y rol del operador, ausentes en la tabla publicada; varias operaciones simultáneas podrían colisionar."],
    "67552f0b13602ec03b41aaec": ["La PK Student ID + Course ID impide reinscripciones del mismo estudiante al mismo curso pese a Registration Time."],
    "67552f0a13602ec03b41a7c8": ["El requisito menciona storage time; la referencia publicada solo contiene Inventory. Los roles producer y salesperson apuntan a Employee ID."],
}


def normalize(table, column):
    return re.sub(r"[^a-z0-9]+", "_", f"{table}__{column}".lower()).strip("_")


def card(case):
    path = SOURCE / "fichas_privadas" / f"{case}.md"
    raw = path.read_text()
    question = raw.split("## Requisito original\n\n", 1)[1].split("\n\n## Catálogo original", 1)[0]
    source = json.loads(raw.split("```json\n", 1)[1].split("\n```", 1)[0])
    return path, question, source


def build(case):
    path, question, source = card(case)
    mapping = [{"table": table, "column": column, "attribute": normalize(table, column)}
               for table, info in source.items() for column in info["Attributes"]]
    attributes = [row["attribute"] for row in mapping]
    if len(set(attributes)) != len(attributes):
        raise ValueError("Colisión de correspondencia reversible")
    raw_fds, keys, fks, key_evidence = [], [], [], []
    for table, info in source.items():
        pk = [normalize(table, column) for column in info["Primary key"]]
        keys.append(pk)
        evidence = next((phrase for name, phrase in EVIDENCE[case] if name == table), None)
        if evidence and evidence not in question:
            raise ValueError("La evidencia textual no aparece en el requisito original")
        key_evidence.append({"table": table, "key": pk, "source": "requirement_explicit" if evidence else "published_schema_only",
                             "text": evidence})
        for column in info["Attributes"]:
            attr = normalize(table, column)
            if attr not in pk:
                raw_fds.append({"determinant": pk, "dependent": [attr],
                                "provenance": "published_primary_key", "table": table,
                                "text_support": evidence})
        for column, destination in info.get("Foreign key", {}).items():
            target, target_column = next(iter(destination.items()))
            fks.append({"source_key": pk,
                        "target_key": [normalize(target, x) for x in source[target]["Primary key"]],
                        "source_columns": [normalize(table, column)],
                        "target_columns": [normalize(target, target_column)],
                        "source_table_original": table, "target_table_original": target,
                        "role": column if column != target_column else "same_name_reference",
                        "origin": "published_schema"})
    rules = [{"determinant": x["determinant"], "dependent": x["dependent"]} for x in raw_fds]
    parsed = parse_fds(rules, attributes)
    cover = canonical_cover(parsed)
    synthesis = synthesize_3nf(attributes, parsed)
    audit = audit_model(attributes, rules, synthesis)
    return {
        "case": case, "adjudication_status": "draft_pending_researcher_review",
        "upstream_commit": json.loads((SOURCE / "manifest.json").read_text())["upstream_commit"],
        "source_card_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "question_sha256": hashlib.sha256(question.encode()).hexdigest(),
        "published_schema_sha256": hashlib.sha256(json.dumps(source, sort_keys=True, ensure_ascii=False).encode()).hexdigest(),
        "question": question, "published_schema": source, "attribute_mapping": mapping,
        "attributes": attributes, "functional_dependencies": rules,
        "fd_provenance": raw_fds, "key_evidence": key_evidence,
        "expected_primary_keys": keys, "candidate_keys": keys,
        "expected_foreign_keys": fks, "expected_table_count": len(source),
        "ambiguous_or_missing": AMBIGUITIES[case],
        "minimal_cover": [{"determinant": sorted(left), "dependent": [right]} for left, right in cover],
        "key_closures": [{"table": item["table"], "key": item["key"],
                          "closure": sorted(closure(item["key"], parsed))} for item in key_evidence],
        "deterministic_synthesis": synthesis,
        "deterministic_audit": {key: audit[key] for key in
                                ("valid_3nf", "unpreserved_dependencies", "lossless_join", "missing_attributes")},
        "synthetic_data_plan": {
            "valid": "Insertar una fila de cada entidad padre y una fila hija con FK existentes y PK única; tipos por decidir.",
            "invalid": "Duplicar cada PK; usar FK inexistente con PK nueva; insertar NULL en PK; comprobar otras restricciones solo si se justifican."},
        "researcher_decisions": {"textual_fds": None, "schema_pk_as_domain_rule": None,
                                 "role_aliases": None, "ambiguities": None, "alternatives": None,
                                 "approval": None},
    }


def write(output):
    if output.exists() or not output.resolve().is_relative_to((ROOT / "runs/revision-v2").resolve()):
        raise ValueError("Se exige carpeta privada nueva bajo runs/revision-v2")
    output.mkdir(parents=True)
    rows = []
    for case in EVIDENCE:
        record = build(case)
        target = output / f"{case}.json"
        atomic_json(target, record)
        table_lines = "\n".join(f"- {item['table']}: {', '.join(item['key'])} — {item['source']}"
                                + (f"; «{item['text']}»" if item["text"] else "")
                                for item in record["key_evidence"])
        fk_lines = "\n".join(f"- {item['source_table_original']}.{item['role']} → "
                             f"{item['target_table_original']}.{item['target_columns'][0]}"
                             for item in record["expected_foreign_keys"])
        md = f"""# Borrador privado {case} — revisión del investigador pendiente

Procedencia: RSchema/Text2Schema, commit `{record['upstream_commit']}`. Hash ficha `{record['source_card_sha256']}`; requisito `{record['question_sha256']}`; esquema publicado `{record['published_schema_sha256']}`.

## Requisito original

{record['question']}

## Universo y correspondencia reversible

Cada atributo global tiene forma `tabla__columna`; la lista completa con tabla y columna originales está en `{case}.json` → `attribute_mapping`. Son {len(record['attributes'])} apariciones; un alias FK no se fusiona automáticamente con el atributo referenciado.

## Claves y DF

{table_lines}

Las DF `PK → atributo no clave` de `{case}.json` proceden del **esquema publicado**. Solo las claves con cita textual anterior tienen apoyo explícito en el requisito. No se presupone que toda PK publicada sea la única solución semántica. Cobertura mínima y clausuras: ver campos `minimal_cover` y `key_closures` del JSON.

## FK y roles publicados

{fk_lines}

Los extremos, columnas originales y nombres reversibles están en el JSON. Una columna de rol puede tener nombre distinto de la PK destino.

## Ambigüedades y discrepancias

""" + "\n".join(f"- {x}" for x in record["ambiguous_or_missing"]) + f"""

## Síntesis y comprobación matemática

El JSON contiene `deterministic_synthesis` y `deterministic_audit` calculados con las DF estructurales candidatas. Esto comprueba propiedades de **esas DF**, no valida su verdad en el dominio.

## Datos sintéticos

- Válidos: {record['synthetic_data_plan']['valid']}
- Inválidos: {record['synthetic_data_plan']['invalid']}

## Decisiones personales pendientes

- [ ] Confirmar/corregir DF textuales frente a estructurales.
- [ ] Aceptar, modificar o rechazar cada PK/FK, cardinalidad y alias de rol.
- [ ] Decidir alternativas ante ambigüedades, atributos faltantes y reglas de negocio.
- [ ] Definir tipos y datos SQL por caso.
- [ ] Registrar revisión propia y congelar hash del JSON final. Sin aprobación por especialistas.
"""
        (output / f"{case}.md").write_text(md)
        rows.append({"case": case, "question_sha256": record["question_sha256"],
                     "candidate_sha256": hashlib.sha256(target.read_bytes()).hexdigest(),
                     "status": record["adjudication_status"]})
    atomic_json(output / "manifest.json", {"status": "six_private_drafts_not_approved", "rows": rows})
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps({"drafts": len(write(args.output))}))
