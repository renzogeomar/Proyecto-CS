"""Dependencias funcionales, síntesis 3FN y auditoría formal.

La prueba de 3FN es relativa a las dependencias declaradas. Ningún algoritmo
puede demostrar que las dependencias inferidas de lenguaje natural son ciertas.
"""

from __future__ import annotations

import re
from collections import defaultdict
from itertools import combinations

IDENT = re.compile(r"^[a-z][a-z0-9_]*$")
MAX_CASE_ATTRIBUTES = 30
MAX_TABLE_ATTRIBUTES = 14
MAX_CHASE_WORK = 250_000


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


class _Closure:
    """Índice de reglas reutilizable para expandir distintos determinantes."""

    def __init__(self, fds):
        self.dependents = []
        self.lengths = []
        self.by_attribute = defaultdict(list)
        self.from_empty = set()
        for left, right in fds:
            index = len(self.dependents)
            self.dependents.append(right)
            self.lengths.append(len(left))
            for attr in left:
                self.by_attribute[attr].append(index)
            if not left:
                self.from_empty.add(right)

    def __call__(self, seed):
        found = set(seed) | self.from_empty
        pending = list(found)
        remaining = self.lengths.copy()
        while pending:
            for index in self.by_attribute.get(pending.pop(), ()):
                remaining[index] -= 1
                if remaining[index] == 0:
                    right = self.dependents[index]
                    if right not in found:
                        found.add(right)
                        pending.append(right)
        return frozenset(found)


def closure(seed, fds):
    return _Closure(fds)(seed)


def canonical_cover(fds):
    cover = list(dict.fromkeys(fds))
    expand = _Closure(cover)
    for index, (left, right) in enumerate(cover):
        for attr in sorted(left):
            if len(left) > 1 and right in expand(left - {attr}):
                left = left - {attr}
        # Cada reducción conserva la teoría, por lo que el índice inicial sigue siendo válido.
        cover[index] = (left, right)
    for fd in list(cover):
        trial = cover.copy()
        trial.remove(fd)
        if fd[1] in closure(fd[0], trial):
            cover.remove(fd)
    return sorted(set(cover), key=lambda x: (tuple(sorted(x[0])), x[1]))


def candidate_keys(attributes, fds):
    attributes = frozenset(attributes)
    _check_table_width(attributes)
    fds = tuple(fds)
    return _candidate_keys(attributes, fds, _Closure(fds))


def _candidate_keys(attributes, fds, expand):
    mandatory = attributes - {right for _, right in fds}
    optional = sorted(attributes - mandatory)
    keys = []
    for count in range(len(optional) + 1):
        for extra in combinations(optional, count):
            trial = mandatory | set(extra)
            if not any(key <= trial for key in keys) and attributes <= expand(trial):
                keys.append(frozenset(trial))
    return keys


def projected_fds(attributes, fds):
    """Base exacta de la proyección sobre una tabla."""
    attributes = frozenset(attributes)
    _check_table_width(attributes)
    return _projected_basis(attributes, _Closure(fds))


def _projected_basis(attributes, expand):
    # Los atributos ajenos a todos los lados izquierdos no disparan reglas.
    active = sorted(attributes & expand.by_attribute.keys())
    local_closures = {}
    basis = []
    for count in range(len(active) + 1):
        for subset in combinations(active, count):
            left = frozenset(subset)
            inherited = set(left)
            for attr in subset:
                inherited.update(local_closures[left - {attr}])
            # Toda consecuencia de un subconjunto ya tiene un determinante menor.
            if inherited == attributes:
                local_closures[left] = attributes
                continue
            found = expand(inherited) & attributes
            local_closures[left] = found
            basis.extend((left, right) for right in sorted(found - inherited))
    return basis


def audit_3nf(table, fds):
    attributes = frozenset(names(table["columns"]))
    _check_table_width(attributes, table["name"])
    expand = _Closure(fds)
    audit, _ = _audit_table(table, attributes, expand)
    return audit


def _audit_table(table, attributes, expand):
    try:
        primary = frozenset(names(table["primary_key"]))
    except (ModelError, TypeError) as exc:
        raise PrimaryKeyError(f"Clave primaria vacía o inválida en {table['name']}") from exc
    if not primary <= attributes:
        raise PrimaryKeyError(f"Clave primaria con atributos ajenos a la tabla {table['name']}")
    projected = _projected_basis(attributes, expand)
    keys = _candidate_keys(attributes, projected, expand)
    prime = set().union(*keys)
    superkeys = {}
    violations = []
    for left, right in projected:
        if right in prime:
            continue
        if left not in superkeys:
            superkeys[left] = attributes <= expand(left)
        if not superkeys[left]:
            violations.append({"determinant": sorted(left), "dependent": right})
    determined = expand(primary) & attributes
    missing = sorted(attributes - determined)
    return {
        "table": table["name"], "columns": sorted(attributes), "valid": not violations,
        "primary_key": list(table["primary_key"]), "primary_key_closure": sorted(determined),
        "primary_key_missing_attributes": missing,
        "candidate_keys": [sorted(key) for key in keys], "violations": violations,
        "primary_key_is_candidate": primary in keys,
    }, projected


def synthesize_3nf(attributes, fds):
    """Síntesis clásica: cobertura mínima, una relación por determinante y clave."""
    attributes = names(attributes)
    if len(attributes) > MAX_CASE_ATTRIBUTES:
        raise ModelLimitError("case", len(attributes), MAX_CASE_ATTRIBUTES)
    fds = tuple(fds)
    expand = _Closure(fds)
    universe = set(attributes)
    cover = canonical_cover(fds)
    groups = {}
    for left, right in cover:
        groups.setdefault(left, set(left)).add(right)
    relations = [(key, frozenset(value)) for key, value in groups.items()]
    relations = [(key, value) for key, value in relations if not any(value < other for _, other in relations)]
    # La síntesis clásica solo necesita añadir una relación si ninguna contiene una clave.
    if not any(universe <= expand(columns) for _, columns in relations):
        if len(attributes) <= MAX_TABLE_ATTRIBUTES:
            key = min(_candidate_keys(universe, fds, expand), key=lambda x: (len(x), sorted(x)))
        else:
            # Para universos grandes, reducir una superclave hasta hacerla mínima.
            key = universe.copy()
            for attr in sorted(universe):
                if universe <= expand(key - {attr}):
                    key.remove(attr)
            key = frozenset(key)
        relations.append((key, key))
    tables = []
    used = set()
    for index, (determinant, columns) in enumerate(relations, 1):
        base = sorted(determinant)[0] if determinant else "relation"
        name = f"{base}_data"
        if name in used:
            name = f"{name}_{index}"
        used.add(name)
        _check_table_width(columns, name)
        local = _projected_basis(columns, expand)
        local_keys = _candidate_keys(columns, local, expand)
        primary_key = min(local_keys, key=lambda x: (len(x), sorted(x)))
        tables.append({"name": name, "columns": sorted(columns), "primary_key": sorted(primary_key)})
    return tables


def _lossless_join(attributes, relations, fds):
    """Chase de DF: un cero en una columna representa su símbolo distinguido."""
    column_index = {name: index for index, name in enumerate(attributes)}
    rules = [(tuple(column_index[name] for name in sorted(left)), column_index[right]) for left, right in fds]
    work_per_pass = len(relations) * (len(attributes) + sum(len(left) + 1 for left, _ in rules))
    if work_per_pass > MAX_CHASE_WORK:
        return None, "work_limit"
    rows = [tuple(0 if name in columns else index for name in attributes)
            for index, columns in enumerate(relations, 1)]
    parents = [list(range(len(rows) + 1)) for _ in attributes]

    def root(column, symbol):
        tree = parents[column]
        while tree[symbol] != symbol:
            tree[symbol] = tree[tree[symbol]]
            symbol = tree[symbol]
        return symbol

    work = 0
    while work + work_per_pass <= MAX_CHASE_WORK:
        work += work_per_pass
        if any(all(root(column, symbol) == 0 for column, symbol in enumerate(row)) for row in rows):
            return True, "distinguished_row"
        changed = False
        for left, right in rules:
            groups = {}
            for row in rows:
                signature = tuple(root(column, row[column]) for column in left)
                symbol = root(right, row[right])
                other = root(right, groups.setdefault(signature, symbol))
                if symbol != other:
                    parents[right][max(symbol, other)] = min(symbol, other)
                    changed = True
        if not changed:
            return False, "fixed_point"
    return None, "work_limit"


def audit_model(attributes, raw_fds, tables):
    attributes = names(attributes)
    fds = parse_fds(raw_fds, attributes)
    names(table["name"] for table in tables)
    universe = set(attributes)
    relations = []
    for table in tables:
        columns = frozenset(names(table["columns"]))
        _check_table_width(columns, table["name"])
        if not columns <= universe:
            raise ModelError(f"La tabla {table['name']} contiene atributos desconocidos")
        relations.append((table, columns))

    expand = _Closure(fds)
    checks, union, covered = [], set(), set()
    for table, columns in relations:
        check, projected = _audit_table(table, columns, expand)
        checks.append(check)
        union.update(projected)
        covered.update(columns)
    missing = sorted(universe - covered)
    preservation = _Closure(union)
    unpreserved = [{"determinant": sorted(left), "dependent": right} for left, right in fds if right not in preservation(left)]
    # Toda superclave contiene una clave candidata.
    key_relation = any(universe <= expand(columns) for _, columns in relations)
    lossless, reason = (None, "missing_attributes") if missing else _lossless_join(
        attributes, [columns for _, columns in relations], fds,
    )
    return {
        "lossless_join": lossless, "lossless_join_reason": reason,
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


def require_synthesis_audit(audit):
    require_coverage(audit)
    if not audit["valid_3nf"] or audit["lossless_join"] is False:
        raise ModelError(f"Auditoría de la síntesis fallida: {audit}")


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
