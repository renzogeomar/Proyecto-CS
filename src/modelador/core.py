"""Dependencias funcionales, síntesis 3FN y auditoría formal.

La prueba de 3FN es relativa a las dependencias declaradas. Ningún algoritmo
puede demostrar que las dependencias inferidas de lenguaje natural son ciertas.
"""

from __future__ import annotations

import re
from itertools import combinations

IDENT = re.compile(r"^[a-z][a-z0-9_]*$")
MAX_CASE_ATTRIBUTES = 30
MAX_TABLE_ATTRIBUTES = 14


class ModelError(ValueError):
    pass


class PrimaryKeyError(ModelError):
    code = "inconsistent_primary_key"


class ModelLimitError(ModelError):
    """El núcleo se detuvo ante un límite de cálculo del esquema."""

    def __init__(self, scope, actual, maximum, table=None):
        self.code = f"{scope}_attribute_limit"
        self.details = {"scope": scope, "actual_attributes": actual, "max_attributes": maximum}
        if table is not None:
            self.details["table"] = table
        subject = "El caso de síntesis" if scope == "case" else (f"La tabla {table}" if table else "La tabla")
        super().__init__(
            f"{subject} tiene {actual} atributos y admite hasta {maximum}. "
            "Divide el dominio en módulos acotados o aclara el alcance y las relaciones en los requisitos."
        )


def _check_table_width(attributes, table=None):
    if len(attributes) > MAX_TABLE_ATTRIBUTES:
        raise ModelLimitError("table", len(attributes), MAX_TABLE_ATTRIBUTES, table)


def names(items):
    result = [] if isinstance(items, str) else list(items)
    if not result or any(not isinstance(x, str) or not IDENT.fullmatch(x) for x in result) or len(result) != len(set(result)):
        raise ModelError("Los atributos deben ser identificadores snake_case únicos y no vacíos")
    return result


def parse_fds(raw, universe):
    universe = set(universe)
    if not isinstance(raw, list):
        raise ModelError("Las dependencias funcionales deben ser una lista")
    result = []
    for item in raw:
        if not isinstance(item, dict) or any(not isinstance(item.get(side), list) for side in ("determinant", "dependent")):
            raise ModelError("Cada dependencia funcional requiere listas determinant y dependent")
        left = frozenset(names(item["determinant"]))
        right = names(item["dependent"])
        if not left <= universe or not set(right) <= universe:
            raise ModelError(f"Dependencia fuera del universo: {item}")
        for attribute in right:
            if attribute not in left:
                result.append((left, attribute))
    return sorted(set(result), key=lambda x: (tuple(sorted(x[0])), x[1]))


def closure(seed, fds):
    found = set(seed)
    while True:
        previous = len(found)
        for left, right in fds:
            if left <= found:
                found.add(right)
        if len(found) == previous:
            return frozenset(found)


def canonical_cover(fds):
    cover = list(dict.fromkeys(fds))
    changed = True
    while changed:
        changed = False
        for index, (left, right) in enumerate(cover):
            for attr in sorted(left):
                if len(left) > 1 and right in closure(left - {attr}, cover):
                    cover[index] = (left - {attr}, right)
                    changed = True
                    break
            if changed:
                break
    for fd in list(cover):
        trial = cover.copy()
        trial.remove(fd)
        if fd[1] in closure(fd[0], trial):
            cover.remove(fd)
    return sorted(set(cover), key=lambda x: (tuple(sorted(x[0])), x[1]))


def candidate_keys(attributes, fds):
    attributes = frozenset(attributes)
    _check_table_width(attributes)
    mandatory = attributes - {right for _, right in fds}
    optional = sorted(attributes - mandatory)
    keys = []
    for count in range(len(optional) + 1):
        for extra in combinations(optional, count):
            trial = mandatory | set(extra)
            if not any(key <= trial for key in keys) and attributes <= closure(trial, fds):
                keys.append(frozenset(trial))
    return keys


def projected_fds(attributes, fds):
    """Proyección exacta, incluso para dependencias derivadas indirectamente."""
    attributes = frozenset(attributes)
    _check_table_width(attributes)
    output = []
    ordered = sorted(attributes)
    for count in range(len(ordered) + 1):
        for subset in combinations(ordered, count):
            left = frozenset(subset)
            for right in (closure(left, fds) & attributes) - left:
                output.append((left, right))
    return output


def audit_3nf(table, fds):
    attributes = frozenset(names(table["columns"]))
    _check_table_width(attributes, table["name"])
    try:
        primary = frozenset(names(table["primary_key"]))
    except (ModelError, TypeError) as exc:
        raise PrimaryKeyError(f"Clave primaria vacía o inválida en {table['name']}") from exc
    if not primary <= attributes:
        raise PrimaryKeyError(f"Clave primaria con atributos ajenos a la tabla {table['name']}")
    projected = projected_fds(attributes, fds)
    keys = candidate_keys(attributes, projected)
    prime = set().union(*keys) if keys else set()
    violations = []
    for left, right in projected:
        if right not in left and not attributes <= closure(left, projected) and right not in prime:
            violations.append({"determinant": sorted(left), "dependent": right})
    # Solo se muestran las violaciones mínimas para evitar listas exponenciales.
    minimal = []
    for item in sorted(violations, key=lambda x: (len(x["determinant"]), x["determinant"], x["dependent"])):
        if not any(old["dependent"] == item["dependent"] and set(old["determinant"]) <= set(item["determinant"]) for old in minimal):
            minimal.append(item)
    determined = closure(primary, projected)
    missing = sorted(attributes - determined)
    return {
        "table": table["name"], "columns": sorted(attributes), "valid": not minimal,
        "primary_key": list(table["primary_key"]), "primary_key_closure": sorted(determined),
        "primary_key_missing_attributes": missing,
        "candidate_keys": [sorted(key) for key in keys], "violations": minimal,
        "primary_key_is_candidate": primary in keys,
    }


def synthesize_3nf(attributes, fds):
    """Síntesis clásica: cobertura mínima, una relación por determinante y clave."""
    attributes = names(attributes)
    if len(attributes) > MAX_CASE_ATTRIBUTES:
        raise ModelLimitError("case", len(attributes), MAX_CASE_ATTRIBUTES)
    cover = canonical_cover(fds)
    groups = {}
    for left, right in cover:
        groups.setdefault(left, set(left)).add(right)
    relations = [(key, frozenset(value)) for key, value in groups.items()]
    relations = [(key, value) for key, value in relations if not any(value < other for _, other in relations)]
    all_keys = candidate_keys(attributes, fds) if len(attributes) <= MAX_TABLE_ATTRIBUTES else None
    if all_keys is None:
        # Para universos grandes, buscar una clave mediante reducción codiciosa.
        key = set(attributes)
        for attr in sorted(attributes):
            if set(attributes) <= closure(key - {attr}, fds):
                key.remove(attr)
        all_keys = [frozenset(key)]
    key = min(all_keys, key=lambda x: (len(x), sorted(x)))
    if not any(key <= value for _, value in relations):
        relations.append((key, key))
    if not relations:
        relations = [(key, frozenset(attributes))]
    tables = []
    used = set()
    for index, (determinant, columns) in enumerate(relations, 1):
        base = sorted(determinant)[0] if determinant else "relation"
        name = f"{base}_data"
        if name in used:
            name = f"{name}_{index}"
        used.add(name)
        _check_table_width(columns, name)
        local = projected_fds(columns, fds)
        local_keys = candidate_keys(columns, local)
        primary_key = min(local_keys, key=lambda x: (len(x), sorted(x)))
        tables.append({"name": name, "columns": sorted(columns), "primary_key": sorted(primary_key)})
    return tables


def audit_model(attributes, raw_fds, tables):
    attributes = names(attributes)
    fds = parse_fds(raw_fds, attributes)
    table_names = names([table["name"] for table in tables])
    if not table_names:
        raise ModelError("El esquema no tiene tablas")
    for table in tables:
        if not set(table["columns"]) <= set(attributes):
            raise ModelError(f"La tabla {table['name']} contiene atributos desconocidos")
    checks = [audit_3nf(table, fds) for table in tables]
    covered = set().union(*(set(t["columns"]) for t in tables))
    missing = sorted(set(attributes) - covered)
    # Comprobar preservación de cada FD mediante las dependencias proyectadas.
    union = []
    for table in tables:
        union.extend(projected_fds(table["columns"], fds))
    unpreserved = [{"determinant": sorted(left), "dependent": right} for left, right in fds if right not in closure(left, union)]
    # Toda superclave contiene una clave candidata. El cierre evita enumerar las claves del universo.
    universe = set(attributes)
    key_relation = any(universe <= closure(table["columns"], fds) for table in tables)
    return {
        "valid_3nf": all(t["valid"] and t["primary_key_is_candidate"] for t in checks),
        "tables": checks, "missing_attributes": missing,
        "unpreserved_dependencies": unpreserved,
        "contains_candidate_key": key_relation,
        "note": "La 3FN se verifica respecto de las dependencias declaradas, no de toda la semántica del negocio.",
    }


def require_coverage(audit):
    if audit["missing_attributes"] or audit["unpreserved_dependencies"]:
        raise ModelError(
            f"Atributos declarados ausentes: {audit['missing_attributes']}. "
            f"Dependencias declaradas no preservadas: {audit['unpreserved_dependencies']}"
        )


def audited_candidate_keys(tables, audit):
    """Vincula la auditoría con las tablas que van a convertirse en SQL."""
    checks = {item["table"]: item for item in audit["tables"]}
    if checks.keys() != {table["name"] for table in tables} or len(checks) != len(audit["tables"]):
        raise PrimaryKeyError("Las tablas a compilar no coinciden con las auditadas")
    for table in tables:
        name = table["name"]
        check = checks[name]
        columns, primary = set(table["columns"]), set(table["primary_key"])
        keys = [set(names(key)) for key in check["candidate_keys"]]
        if ("columns" in check and set(check["columns"]) != columns) or not keys or any(not key <= columns for key in keys):
            raise PrimaryKeyError(f"La auditoría de claves no corresponde a las columnas de {name}")
        if primary not in keys:
            missing = check.get("primary_key_missing_attributes") if set(check.get("primary_key", ())) == primary else None
            reason = f" no determina {', '.join(missing)}" if missing else " no es una clave candidata"
            candidates = "; ".join(f"({', '.join(key)})" for key in check["candidate_keys"])
            raise PrimaryKeyError(
                f"La PK ({', '.join(table['primary_key'])}) de {name}{reason}. Claves candidatas: {candidates}"
            )
    return {name: check["candidate_keys"] for name, check in checks.items()}
