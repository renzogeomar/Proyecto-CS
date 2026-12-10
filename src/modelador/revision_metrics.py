"""Métricas experimentales, independientes del criterio integral histórico."""
from collections import Counter

from .core import ModelError, audit_model, closure, parse_fds


def overlap(found, expected, matched):
    precision = matched / found if found else float(not expected)
    recall = matched / expected if expected else 1.0
    return {
        "found": found, "expected": expected, "matched": matched,
        "precision": precision, "recall": recall,
        "f1": 2 * precision * recall / (precision + recall) if precision + recall else 0.0,
    }


def compare_fds(found, expected, attributes):
    actual = set(parse_fds(found, attributes))
    reference = set(parse_fds(expected, attributes))

    def implied(rules, by):
        return sum(right in closure(left, by) for left, right in rules)

    sound = implied(actual, reference)
    complete = implied(reference, actual)
    return {
        "literal": overlap(len(actual), len(reference), len(actual & reference)),
        "entailed_precision": sound / len(actual) if actual else float(not reference),
        "entailed_recall": complete / len(reference) if reference else 1.0,
        "equivalent": sound == len(actual) and complete == len(reference),
    }


def compare_relations(tables, expected):
    """Compara estructura por firmas de columnas y PK, sin exigir nombres de tabla."""
    wanted = expected.get("tables")
    if wanted is None:
        return None

    def signature(table):
        return tuple(sorted(table["columns"])), tuple(sorted(table["primary_key"]))

    got = Counter(signature(table) for table in tables)
    gold = Counter(signature(table) for table in wanted)
    return overlap(sum(got.values()), sum(gold.values()), sum((got & gold).values()))


def table_aliases(tables, expected):
    """Alinea un nombre distinto cuando su conjunto de columnas y PK es único."""
    if not expected or not tables:
        return {}
    candidates = {}
    for table in expected:
        signature = frozenset(table["columns"]), frozenset(table["primary_key"])
        candidates.setdefault(signature, []).append(table["name"])
    reference_names = {table["name"] for table in expected}
    aliases = {}
    for table in tables:
        name = table["name"]
        signature = frozenset(table["columns"]), frozenset(table["primary_key"])
        matches = candidates.get(signature, [])
        if name not in reference_names and len(matches) == 1:
            aliases[name] = matches[0]
    return aliases


def compare_fks(tables, found, expected):
    # Las PK distinguen las tablas de los tres casos originales. RSchema
    # conserva extremos y pares de columnas, incluidos los nombres distintos.
    keys = {table["name"]: tuple(sorted(table["primary_key"])) for table in tables}
    if "foreign_keys" in expected:
        if not expected.get("foreign_keys_complete", True):
            return None

        aliases = table_aliases(tables, expected.get("tables"))

        def signature(fk, table_map):
            return (
                table_map.get(fk["source_table"], fk["source_table"]),
                table_map.get(fk["target_table"], fk["target_table"]),
                tuple(sorted(zip(fk["columns"], fk["referenced_columns"], strict=True))),
            )

        want = Counter(signature(fk, {}) for fk in expected["foreign_keys"])
        got = Counter(signature(fk, aliases) for fk in found)
    else:
        if len(set(keys.values())) != len(keys):
            return None
        want = Counter(
            (tuple(sorted(fk["source_key"])), tuple(sorted(fk["target_key"])))
            for fk in expected["expected_foreign_keys"]
        )
        got = Counter((keys[fk["source_table"]], keys[fk["target_table"]]) for fk in found)
    return overlap(sum(got.values()), sum(want.values()), sum((got & want).values()))


def measure(result, expected, postgres_status):
    artifact = result.get("artifact") or {}
    answer = artifact.get("analysis")
    if not answer:
        for step in reversed(result.get("trace", [])):
            output = step.get("output")
            if step.get("agent") in ("single", "analyst") and isinstance(output, dict):
                if "functional_dependencies" in output:
                    answer = output
                    break
    tables = artifact.get("tables", [])
    fds = None
    reference_audit = None
    attr_metrics = None
    issue = None
    if answer:
        universe = set(expected["attributes"])
        observed = set(answer.get("attributes", []))
        attr_metrics = overlap(len(observed), len(universe), len(observed & universe))
        if expected["fd_authority"] != "unscored":
            try:
                fds = compare_fds(answer["functional_dependencies"], expected["functional_dependencies"],
                                  sorted(universe | observed))
                if tables and observed == universe:
                    reference_audit = audit_model(sorted(universe), expected["functional_dependencies"], tables)
            except ModelError as exc:
                issue = str(exc)
    fk = compare_fks(tables, artifact.get("foreign_keys", []), expected) if tables else None
    local = artifact.get("audit") or {}
    structurally_valid = (
        local.get("valid_3nf") is True and local.get("lossless_join") is True
        and not local.get("missing_attributes") and not local.get("unpreserved_dependencies")
    )
    reference_valid = bool(reference_audit and reference_audit["valid_3nf"]
                           and reference_audit["lossless_join"] is True
                           and not reference_audit["missing_attributes"]
                           and not reference_audit["unpreserved_dependencies"])
    applicable = expected["fd_authority"] != "unscored" and expected.get("foreign_keys_complete", True)
    return {
        "attributes": attr_metrics, "functional_dependencies": fds, "foreign_keys": fk,
        "relations": compare_relations(tables, expected),
        "reference_audit": reference_audit, "structural_success": structurally_valid, "metric_error": issue,
        "integral_v2_applicable": applicable,
        "integral_v2": bool(fds and fds["equivalent"] and fk and fk["f1"] == 1
                            and structurally_valid and reference_valid and postgres_status == "passed")
        if applicable else None,
    }
