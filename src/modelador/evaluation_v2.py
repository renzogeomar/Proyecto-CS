"""Métricas retrospectivas V2; no altera la puntuación histórica de V1."""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter

from .core import ModelError, audit_model, closure, names, parse_fds, synthesize_3nf
from .sql import derive_foreign_keys

VERSION = "2.0.0"
SEMANTIC_VERSION = "2.1.0"


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def _rules(raw, universe):
    return parse_fds(raw, universe)


def _render(rules):
    return [{"determinant": sorted(left), "dependent": right} for left, right in rules]


def evaluate_fds(reference, prediction, universe, *, predicted_universe=None):
    """None significa dato ausente; [] significa teoría vacía válida.

    La precisión literal sigue la política V1: predicción vacía da 0,
    incluso si ambas teorías están vacías. La precisión por implicación
    de dos teorías vacías es no aplicable; cobertura y equivalencia son 1.
    """
    if reference is None:
        return {"status": "reference_absent", "version": VERSION}
    if prediction is None:
        return {"status": "prediction_absent", "version": VERSION}
    try:
        universe = names(universe)
        if predicted_universe is not None and set(names(predicted_universe)) != set(universe):
            return {"status": "universe_mismatch", "version": VERSION, "reference_universe": sorted(universe),
                    "predicted_universe": sorted(predicted_universe)}
        want, got = _rules(reference, universe), _rules(prediction, universe)
    except (ModelError, KeyError, TypeError, ValueError) as exc:
        return {"status": "invalid_input", "version": VERSION, "error": str(exc)}
    want_set, got_set = set(want), set(got)
    literal_tp = len(want_set & got_set)
    implied_got = [fd for fd in got if fd[1] in closure(fd[0], want)]
    implied_want = [fd for fd in want if fd[1] in closure(fd[0], got)]
    return {
        "status": "evaluable", "version": VERSION,
        "reference_rules": _render(want), "predicted_rules": _render(got),
        "reference_count": len(want), "predicted_count": len(got),
        "literal_precision": literal_tp / len(got) if got else 0.0,
        "literal_recall": literal_tp / len(want) if want else 1.0,
        "entailment_precision": len(implied_got) / len(got) if got else (None if not want else 0.0),
        "entailment_recall": len(implied_want) / len(want) if want else 1.0,
        "equivalent": len(implied_got) == len(got) and len(implied_want) == len(want),
        "predicted_implied": _render(implied_got),
        "predicted_not_implied": _render([fd for fd in got if fd not in implied_got]),
        "reference_implied": _render(implied_want),
        "reference_not_implied": _render([fd for fd in want if fd not in implied_want]),
    }


def recover_proposal(run):
    """Recupera análisis válidos archivados sin llamar aceptado al diseño ausente."""
    artifact = run.get("artifact") or {}
    if isinstance(artifact.get("analysis"), dict):
        return {"status": "accepted" if run.get("status") == "ok" else "artifact_rejected",
                "analysis": artifact["analysis"], "tables": artifact.get("tables")}
    if run.get("mode") == "single":
        for step in reversed(run.get("trace") or []):
            output = step.get("output")
            if step.get("agent") == "single" and isinstance(output, dict):
                return {"status": "rejected_trace", "analysis": output, "tables": output.get("tables")}
    if run.get("mode") == "multi":
        for step in reversed(run.get("trace") or []):
            output = step.get("output")
            if step.get("agent") == "analyst" and step.get("status") == "ok" and isinstance(output, dict):
                return {"status": "analyst_only", "analysis": output, "tables": None}
    return {"status": "absent", "analysis": None, "tables": None}


def baseline(expected):
    if expected.get("reference_level") == "semantic_v2":
        parts = expected["entity_local_synthesis"]
        tables = [table for part in parts for table in part["tables"]]
        return {"tables": tables, "entity_local_audit": expected["entity_local_audit"],
                "global_universal_relation_audit": "not_claimed_for_multiple_entities",
                "baseline_policy": "entity_local_no_global_key_bridge",
                "published_fk_status": "requires_role_aware_compilation_and_sql_validation",
                "derived_foreign_keys": derive_foreign_keys(tables),
                "ddl_status": "not_compiled_no_verified_types", "type_policy": None}
    attrs, raw = expected["attributes"], expected["functional_dependencies"]
    tables = synthesize_3nf(attrs, parse_fds(raw, attrs))
    audit = audit_model(attrs, raw, tables)
    return {"tables": tables, "audit": audit, "derived_foreign_keys": derive_foreign_keys(tables),
            "ddl_status": "not_compiled_no_verified_types", "type_policy": None}


def audit_tables(attributes, raw_fds, tables):
    if not isinstance(tables, list) or not tables:
        return {"status": "tables_absent"}
    try:
        audit = audit_model(attributes, raw_fds, tables)
    except (ModelError, KeyError, TypeError, ValueError) as exc:
        return {"status": "invalid", "error": str(exc)}
    return {"status": "evaluable", "valid_3nf": audit["valid_3nf"],
            "missing_attributes": audit["missing_attributes"],
            "unpreserved_dependencies": audit["unpreserved_dependencies"],
            "lossless_join": audit["lossless_join"],
            "contains_candidate_key": audit["contains_candidate_key"]}


def retrospective_pair(proposal):
    analysis = proposal.get("analysis")
    if not isinstance(analysis, dict) or proposal.get("tables") is None:
        return {"status": "not_evaluable", "reason": "missing_analysis_or_tables"}
    attrs, raw = analysis.get("attributes"), analysis.get("functional_dependencies")
    if attrs is None or raw is None:
        return {"status": "not_evaluable", "reason": "missing_attributes_or_fds"}
    try:
        synth = synthesize_3nf(attrs, parse_fds(raw, attrs))
    except (ModelError, KeyError, TypeError, ValueError) as exc:
        return {"status": "not_evaluable", "reason": str(exc)}
    return {"status": "evaluable", "input_sha256": digest({"attributes": attrs, "functional_dependencies": raw}),
            "original": audit_tables(attrs, raw, proposal["tables"]),
            "synthesis": audit_tables(attrs, raw, synth), "synthesized_tables": synth}


def frozen_table_contract(attributes, raw_fds, table_builder):
    """Contrato futuro con insumos congelados; el doble recibe solo attrs y DF."""
    attrs = names(attributes)
    parsed = parse_fds(raw_fds, attrs)
    normalized = [{"determinant": sorted(left), "dependent": [right]} for left, right in parsed]
    frozen = digest({"attributes": attrs, "functional_dependencies": normalized})
    proposed = table_builder(tuple(attrs), tuple((tuple(rule["determinant"]), rule["dependent"][0]) for rule in normalized))
    synthesized = synthesize_3nf(attrs, parsed)
    return {"input_sha256": frozen, "proposal": audit_tables(attrs, normalized, proposed),
            "synthesis": audit_tables(attrs, normalized, synthesized)}


def _key_index(tables):
    mapping = {}
    for table in tables:
        # El orden de la PK no cambia el conjunto de atributos que identifica
        # la tabla; el orden de las columnas de cada FK sí se conserva abajo.
        key = tuple(sorted(table["primary_key"]))
        mapping.setdefault(key, []).append(table["name"])
    return mapping


_COMPILED_FK = re.compile(
    r'ALTER TABLE\s+"([a-z][a-z0-9_]*)"\s+ADD FOREIGN KEY\s*\(([^)]+)\)\s+'
    r'REFERENCES\s+"([a-z][a-z0-9_]*)"\s*\(([^)]+)\)', re.IGNORECASE,
)


def compiled_foreign_keys(ddl):
    """Lee solo FK ALTER TABLE emitidas por el compilador V1; no ejecuta SQL."""
    if ddl is None:
        return None
    def columns(raw):
        parts = [part.strip() for part in raw.split(",")]
        if any(not re.fullmatch(r'"[a-z][a-z0-9_]*"', part) for part in parts):
            raise ValueError("Columna compilada fuera de la gramática de identificadores")
        return [part[1:-1] for part in parts]
    return [dict(source_table=source, columns=columns(left), target_table=target,
                 referenced_columns=columns(right), fk_origin="compiled_ddl")
            for source, left, target, right in _COMPILED_FK.findall(ddl)]


def evaluate_foreign_keys(reference, prediction, tables, *, compiled=None):
    """Compara extremos completos tras alinear tablas por PK única.

    Referencia histórica source_key/target_key nombra PK, no columnas de FK.
    Las columnas de origen se derivan de la PK de destino solo cuando están
    presentes en la tabla de origen; de otro modo queda pendiente.
    """
    if reference is None:
        return {"status": "reference_absent", "version": VERSION}
    if prediction is None or tables is None:
        return {"status": "prediction_absent", "version": VERSION}
    try:
        index = _key_index(tables)
        table_by_name = {x["name"]: x for x in tables}
        if len(table_by_name) != len(tables):
            raise ValueError("duplicate_table_names")
        expected, actual, detail = set(), set(), []
        for item in reference:
            source_key, target_key = tuple(sorted(item["source_key"])), tuple(item["target_key"])
            sources, targets = index.get(source_key, []), index.get(tuple(sorted(target_key)), [])
            if len(sources) != 1 or len(targets) != 1:
                return {"status": "adjudication_required", "version": VERSION, "reason": "non_unique_or_missing_pk_alignment",
                        "source_key": source_key, "target_key": target_key}
            source, target = sources[0], targets[0]
            if not set(target_key) <= set(table_by_name[source]["columns"]):
                return {"status": "adjudication_required", "version": VERSION, "reason": "target_key_not_in_source",
                        "source_table": source, "target_table": target}
            expected.add((source, target_key, target, target_key))
        for item in prediction:
            source, target = item["source_table"], item["target_table"]
            columns, referenced = tuple(item["columns"]), tuple(item["referenced_columns"])
            if source not in table_by_name or target not in table_by_name:
                return {"status": "invalid_prediction", "version": VERSION, "reason": "unknown_endpoint"}
            if len(columns) != len(referenced) or not columns:
                return {"status": "invalid_prediction", "version": VERSION, "reason": "invalid_column_pairing"}
            actual.add((source, columns, target, referenced))
            detail.append({"source_table": source, "columns": list(columns), "target_table": target,
                           "referenced_columns": list(referenced), "origin": item.get("fk_origin", "declared")})
        tp, fp, fn = len(expected & actual), len(actual - expected), len(expected - actual)
        precision = tp / len(actual) if actual else (None if not expected else 0.0)
        recall = tp / len(expected) if expected else (None if not actual else 1.0)
        f1 = 2 * precision * recall / (precision + recall) if precision is not None and recall is not None and precision + recall else (None if not expected and not actual else 0.0)
        return {"status": "evaluable", "version": VERSION, "tp": tp, "fp": fp, "fn": fn,
                "precision": precision, "recall": recall, "f1": f1, "exact": expected == actual,
                "expected": [list(x[:1]) + [list(x[1])] + [x[2], list(x[3])] for x in sorted(expected)],
                "predicted": detail, "missing": [str(x) for x in sorted(expected - actual)],
                "extra": [str(x) for x in sorted(actual - expected)],
                "compiled_status": "absent" if compiled is None else "parsed_from_ddl",
                "compiled": compiled,
                "compiled_matches_predicted": None if compiled is None else {
                    (x["source_table"], tuple(x["columns"]), x["target_table"], tuple(x["referenced_columns"]))
                    for x in compiled
                } == actual}
    except (KeyError, TypeError, ValueError) as exc:
        return {"status": "invalid_input", "version": VERSION, "error": str(exc)}


def evaluate_foreign_keys_explicit(reference, prediction, tables):
    """Evalúa extremos adjudicados con columnas de origen y destino distintas.

    source_key/target_key identifican tablas por PK; source_columns y
    target_columns identifican cada rol de FK y conservan el orden.
    """
    if reference is None:
        return {"status": "reference_absent", "version": VERSION}
    if prediction is None or tables is None:
        return {"status": "prediction_absent", "version": VERSION}
    try:
        index = _key_index(tables)
        by_name = {table["name"]: table for table in tables}
        if len(by_name) != len(tables):
            raise ValueError("duplicate_table_names")
        expected = set()
        for item in reference:
            sources = index.get(tuple(sorted(item["source_key"])), [])
            targets = index.get(tuple(sorted(item["target_key"])), [])
            if len(sources) != 1 or len(targets) != 1:
                return {"status": "adjudication_required", "version": VERSION,
                        "reason": "non_unique_or_missing_pk_alignment"}
            source, target = sources[0], targets[0]
            left, right = tuple(item["source_columns"]), tuple(item["target_columns"])
            if not left or len(left) != len(right) or not set(left) <= set(by_name[source]["columns"]) or not set(right) <= set(by_name[target]["columns"]):
                return {"status": "adjudication_required", "version": VERSION,
                        "reason": "explicit_endpoint_not_in_aligned_table"}
            expected.add((source, left, target, right))
        actual = set()
        for item in prediction:
            value = (item["source_table"], tuple(item["columns"]),
                     item["target_table"], tuple(item["referenced_columns"]))
            if value[0] not in by_name or value[2] not in by_name or not value[1] or len(value[1]) != len(value[3]):
                return {"status": "invalid_prediction", "version": VERSION,
                        "reason": "invalid_endpoint"}
            actual.add(value)
        tp = len(expected & actual)
        precision = tp / len(actual) if actual else (None if not expected else 0.0)
        recall = tp / len(expected) if expected else (None if not actual else 1.0)
        return {"status": "evaluable", "version": VERSION, "tp": tp,
                "fp": len(actual - expected), "fn": len(expected - actual),
                "precision": precision, "recall": recall,
                "f1": 2 * precision * recall / (precision + recall) if precision is not None and recall is not None and precision + recall else (None if not expected and not actual else 0.0),
                "exact": expected == actual,
                "missing": [str(x) for x in sorted(expected - actual)],
                "extra": [str(x) for x in sorted(actual - expected)]}
    except (KeyError, TypeError, ValueError) as exc:
        return {"status": "invalid_input", "version": VERSION, "error": str(exc)}


def compare_external(reference, proposal, alignment=None, *, postgres_status="not_run", sql_data_status="not_run"):
    """Separa coincidencia literal y equivalencia tras alineación humana explícita.

    `alignment` traduce atributo generado -> atributo de la referencia. Una
    alineación ausente o incompleta queda pendiente, sin falsos negativos.
    """
    analysis = proposal.get("analysis") or {}
    generated = analysis.get("attributes")
    rules = analysis.get("functional_dependencies")
    literal = evaluate_fds(reference.get("functional_dependencies"), rules,
                           reference.get("attributes"), predicted_universe=generated)
    result = {"literal_fd": literal, "semantic_status": "pending_researcher_alignment",
              "formal_audit": {"status": "not_evaluated"}, "postgres_status": postgres_status,
              "sql_data_status": sql_data_status, "comparison_to_specialists": "not_performed"}
    if generated is None or rules is None or proposal.get("tables") is None:
        result["semantic_status"] = "prediction_absent"
        return result
    if alignment is None:
        return result
    if set(alignment) != set(generated) or len(set(alignment.values())) != len(alignment):
        return {**result, "semantic_status": "invalid_or_incomplete_alignment"}
    if set(alignment.values()) != set(reference["attributes"]):
        return {**result, "semantic_status": "attribute_universe_mismatch"}
    def translate(items):
        return [alignment[item] for item in items]
    try:
        translated_rules = [{"determinant": translate(rule["determinant"]),
                             "dependent": translate(rule["dependent"])} for rule in rules]
        translated_tables = [{**table, "columns": translate(table["columns"]),
                              "primary_key": translate(table["primary_key"])}
                             for table in proposal["tables"]]
        semantic_fd = evaluate_fds(reference["functional_dependencies"], translated_rules,
                                   reference["attributes"], predicted_universe=list(alignment.values()))
        result.update({"semantic_status": "evaluable", "semantic_fd": semantic_fd,
                       "formal_audit": audit_tables(reference["attributes"], translated_rules, translated_tables),
                       "reference_audit": audit_tables(reference["attributes"],
                                                       reference["functional_dependencies"], translated_tables),
                       "pk": _compare_key_sets(reference.get("expected_primary_keys"),
                                               [table["primary_key"] for table in translated_tables]),
                       "tables_equal_count": len(translated_tables) == reference.get("expected_table_count")})
        predicted_fks = proposal.get("foreign_keys")
        if predicted_fks is not None:
            translated_fks = [{**fk, "columns": translate(fk["columns"]),
                               "referenced_columns": translate(fk["referenced_columns"])}
                              for fk in predicted_fks]
            expected = {(tuple(x["source_columns"]), tuple(x["target_columns"]))
                        for x in reference.get("expected_foreign_keys", [])}
            actual = {(tuple(x["columns"]), tuple(x["referenced_columns"])) for x in translated_fks}
            tp = len(expected & actual)
            result["fk"] = {"status": "evaluable", "tp": tp, "fp": len(actual - expected),
                            "fn": len(expected - actual),
                            "precision": tp / len(actual) if actual else (None if not expected else 0.0),
                            "recall": tp / len(expected) if expected else (None if not actual else 0.0),
                            "exact": actual == expected}
        else:
            result["fk"] = {"status": "prediction_absent"}
        result["alternative_valid_design"] = bool(
            semantic_fd.get("equivalent") and result["formal_audit"].get("valid_3nf") and
            result["formal_audit"].get("lossless_join") and
            not result["formal_audit"].get("unpreserved_dependencies") and
            not result["tables_equal_count"])
    except (KeyError, ModelError, TypeError, ValueError) as exc:
        result.update({"semantic_status": "invalid_alignment_or_prediction", "error": str(exc)})
    return result


def _compare_key_sets(reference, prediction):
    if reference is None:
        return {"status": "reference_absent"}
    want, got = Counter(tuple(sorted(x)) for x in reference), Counter(tuple(sorted(x)) for x in prediction)
    tp = sum((want & got).values())
    return {"status": "evaluable", "tp": tp, "fp": sum((got - want).values()),
            "fn": sum((want - got).values()), "precision": tp / sum(got.values()) if got else None,
            "recall": tp / sum(want.values()) if want else None, "exact": want == got}


def compare_external_v2(reference, proposal, alignment=None):
    """Evaluación posterior con mapeo parcial explícito; no alinea por nombres automáticamente."""
    analysis = proposal.get("analysis") or {}
    generated = analysis.get("attributes")
    rules = analysis.get("functional_dependencies")
    tables = proposal.get("tables")
    predicted_fks = proposal.get("foreign_keys")
    literal = evaluate_fds(reference.get("functional_dependencies"), rules,
                           reference.get("attributes"), predicted_universe=generated)
    literal_overlap = (evaluate_fds(reference.get("functional_dependencies"), rules,
                                    sorted(set(reference.get("attributes") or []) | set(generated)))
                       if generated is not None else {"status": "prediction_absent"})
    result = {"status": "pending_alignment", "version": SEMANTIC_VERSION, "literal_fd": literal,
              "literal_cross_universe": literal_overlap,
              "semantic_fd": {"status": "pending_alignment"},
              "attributes": {"status": "pending_alignment"},
              "tables": {"status": "pending_alignment"},
              "pk": {"status": "pending_alignment"}, "fk": {"status": "pending_alignment"},
              "formal_audit": {"status": "pending_alignment"},
              "alternative_valid_design": None,
              "alternative_design_review": "pending_alignment"}
    if generated is None or rules is None or tables is None:
        result["status"] = "prediction_absent"
        return result
    if alignment is None:
        return result
    if "attributes" not in alignment:
        alignment = {"attributes": alignment, "tables": {}}
    attr_map = alignment["attributes"]
    table_map = alignment.get("tables", {})
    if not isinstance(attr_map, dict) or not isinstance(table_map, dict) or not set(attr_map) <= set(generated):
        result["status"] = "invalid_alignment"
        return result
    pending_attrs = sorted(set(generated) - set(attr_map))
    if pending_attrs:
        result["attributes"] = {"status": "pending_alignment", "unmapped_generated": pending_attrs}
        return result
    expected = set(reference["attributes"])
    if any(value is not None and value not in expected for value in attr_map.values()):
        result["status"] = "invalid_alignment"
        return result
    mapped = [value for value in attr_map.values() if value is not None]
    missing = sorted(expected - set(mapped))
    additional = sorted(key for key, value in attr_map.items() if value is None)
    support = alignment.get("additional_support", {})
    if not isinstance(support, dict) or not set(support) <= set(additional):
        result["status"] = "invalid_additional_support_alignment"
        return result
    supported, unsupported, pending_support = [], [], []
    for attribute in additional:
        evidence = support.get(attribute) or {}
        if (evidence.get("status") == "supported_by_requirement" and
                isinstance(evidence.get("quote"), str) and evidence["quote"] and
                evidence["quote"] in reference.get("question", "")):
            supported.append(attribute)
        elif evidence.get("status") == "unsupported_after_review" and evidence.get("rationale"):
            unsupported.append(attribute)
        else:
            pending_support.append(attribute)
    repeats = {value: sorted(key for key, mapped_value in attr_map.items() if mapped_value == value)
               for value in set(mapped) if mapped.count(value) > 1}
    result["attributes"] = {"status": "evaluable", "missing": missing,
                            "additional": additional, "repeated_representations": repeats,
                            "additional_supported_by_requirement": supported,
                            "additional_unsupported_after_review": unsupported,
                            "additional_support_pending": pending_support,
                            "mapped_occurrence_precision": len(mapped) / len(generated) if generated else None,
                            "requirement_adjusted_precision": (len(mapped) + len(supported)) / len(generated)
                                if generated and not pending_support else None,
                            "coverage": len(set(mapped)) / len(expected) if expected else None}
    translated_rules, unscored = [], []
    for rule in rules:
        terms = rule["determinant"] + rule["dependent"]
        if any(attr_map.get(item) is None for item in terms):
            unscored.append(rule)
        else:
            translated_rules.append({"determinant": sorted(set(attr_map[x] for x in rule["determinant"])),
                                     "dependent": sorted(set(attr_map[x] for x in rule["dependent"]))})
    fd = evaluate_fds(reference["functional_dependencies"], translated_rules, reference["attributes"])
    result["semantic_fd"] = {**fd, "unscored_rules_with_additional_attributes": len(unscored),
                             "status": "partial_additional_attributes" if unscored else fd["status"]}
    generated_tables = {table["name"] for table in tables}
    if not set(table_map) <= generated_tables or any(value is not None and
            value not in reference.get("published_schema", {}) for value in table_map.values()):
        result["status"] = "invalid_table_alignment"
        return result
    pending_tables = sorted(generated_tables - set(table_map))
    if pending_tables:
        result["tables"] = {"status": "pending_alignment", "unmapped_generated": pending_tables}
        result["status"] = "partial_attributes_pending_tables"
        return result
    result["tables"] = {"status": "evaluable", "additional": sorted(k for k, v in table_map.items() if v is None),
                        "mapped": table_map}
    if missing or additional:
        result["formal_audit"] = {"status": "pending_researcher_review_of_attribute_variation"}
    else:
        translated_tables = [{**table, "columns": sorted({attr_map[x] for x in table["columns"]}),
                              "primary_key": sorted({attr_map[x] for x in table["primary_key"]})}
                             for table in tables]
        result["formal_audit"] = audit_tables(reference["attributes"], translated_rules, translated_tables)
        result["reference_audit"] = audit_tables(reference["attributes"],
                                                 reference["functional_dependencies"], translated_tables)
    if reference.get("published_primary_keys"):
        wanted = {(item["table"], tuple(sorted(item["columns"])))
                  for item in reference["published_primary_keys"]}
        actual = {(table_map[table["name"]], tuple(sorted(attr_map[x] for x in table["primary_key"])))
                  for table in tables if table_map[table["name"]] is not None
                  and all(attr_map[x] is not None for x in table["primary_key"])}
        tp = len(wanted & actual)
        result["pk"] = {"status": "evaluable", "tp": tp, "fp": len(actual - wanted),
                        "fn": len(wanted - actual), "precision": tp / len(actual) if actual else None,
                        "recall": tp / len(wanted) if wanted else None, "exact": wanted == actual}
    if predicted_fks is None:
        result["fk"] = {"status": "prediction_absent"}
    else:
        expected_edges = [(item["source_table_original"], tuple(item["source_columns"]),
                           item["target_table_original"], tuple(item["target_columns"]), item["role"])
                          for item in reference.get("expected_foreign_keys", [])]
        roles_by_edge = {}
        for edge in expected_edges:
            roles_by_edge.setdefault(edge[:4], set()).add(edge[4])
        role_choices = alignment.get("fk_roles")
        if role_choices is not None and (not isinstance(role_choices, list) or len(role_choices) != len(predicted_fks)):
            result["status"] = "invalid_fk_role_alignment"
            return result
        actual, pending_fk = [], []
        for index, fk in enumerate(predicted_fks):
            if fk["source_table"] not in table_map or fk["target_table"] not in table_map or any(
                    attr_map.get(x) is None for x in fk["columns"] + fk["referenced_columns"]):
                pending_fk.append(fk)
                continue
            edge = (table_map[fk["source_table"]], tuple(attr_map[x] for x in fk["columns"]),
                    table_map[fk["target_table"]], tuple(attr_map[x] for x in fk["referenced_columns"]))
            roles = roles_by_edge.get(edge, set())
            if role_choices is None and len(roles) > 1:
                pending_fk.append(fk)
                continue
            role = role_choices[index] if role_choices is not None else next(iter(roles), None)
            actual.append((*edge, role))
        if pending_fk:
            result["fk"] = {"status": "pending_alignment", "unmapped_or_ambiguous_foreign_keys": len(pending_fk)}
        else:
            want_count, actual_count = Counter(expected_edges), Counter(actual)
            tp = sum((want_count & actual_count).values())
            result["fk"] = {"status": "evaluable", "tp": tp,
                            "fp": sum((actual_count - want_count).values()),
                            "fn": sum((want_count - actual_count).values()),
                            "precision": tp / len(actual) if actual else None,
                            "recall": tp / len(expected_edges) if expected_edges else None,
                            "exact": want_count == actual_count}
    result["status"] = "aligned_with_variations" if missing or additional else "aligned_complete"
    if pending_support:
        result["status"] = "pending_additional_support_review"
    if result["fk"]["status"] == "pending_alignment":
        result["status"] = "pending_fk_alignment"
    result["alternative_design_review"] = "no_formal_support_or_incomplete"
    if result["status"] == "aligned_complete" and result["semantic_fd"].get("equivalent") and \
            result["reference_audit"].get("valid_3nf") and result["reference_audit"].get("lossless_join") and \
            not result["reference_audit"].get("unpreserved_dependencies") and result["fk"].get("exact"):
        different_structure = not result["pk"].get("exact") or len(tables) != reference.get("expected_table_count")
        result["alternative_design_review"] = (
            "candidate_requires_researcher_review" if different_structure else "same_structure_formally_supported")
    return result
