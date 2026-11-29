"""Mide síntesis y auditoría 3FN con casos sintéticos, sin consultar un LLM."""

import argparse
import csv
import hashlib
import sys
from pathlib import Path
from statistics import median
from time import perf_counter

from modelador import core


def chain(size, *, closed=False):
    attrs = [f"a{index:02d}" for index in range(size)]
    edges = list(zip(attrs, attrs[1:]))
    if closed:
        edges.append((attrs[-1], attrs[0]))
    return attrs, [{"determinant": [left], "dependent": [right]} for left, right in edges]


def evaluate(profile, size):
    dense = profile == "audit_cycle"
    attributes, dependencies = chain(size, closed=dense)
    fds = core.parse_fds(dependencies, attributes)
    started = perf_counter()
    if dense:
        audit = core.audit_3nf({"name": "dense", "columns": attributes, "primary_key": attributes[:1]}, fds)
        valid = audit["valid"] and audit["primary_key_is_candidate"]
    else:
        tables = core.synthesize_3nf(attributes, fds)
        audit = core.audit_model(attributes, dependencies, tables)
        valid = audit["valid_3nf"] and audit["contains_candidate_key"] and not audit["unpreserved_dependencies"]
    return "ok" if valid else "invalid", perf_counter() - started


def measure(profile, size, repetitions):
    times, outcomes = [], set()
    for _ in range(repetitions):
        started = perf_counter()
        try:
            status, elapsed = evaluate(profile, size)
        except core.ModelLimitError as exc:
            status, elapsed = exc.code, perf_counter() - started
        times.append(elapsed)
        outcomes.add(status)
    if len(outcomes) != 1 or "invalid" in outcomes:
        raise RuntimeError(f"Resultado inconsistente para {profile} de {size} atributos: {outcomes}")
    return next(iter(outcomes)), *(f"{value:.6f}" for value in (min(times), median(times), max(times)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repetitions", type=int, default=5)
    args = parser.parse_args()
    if args.repetitions < 1:
        parser.error("--repetitions debe ser mayor que cero")
    fingerprint = hashlib.sha256(Path(core.__file__).read_bytes()).hexdigest()
    writer = csv.writer(sys.stdout)
    writer.writerow(("profile", "attributes", "repetitions", "status", "min_s", "median_s", "max_s", "core_sha256"))
    for profile, sizes in (("synthesis_chain", (6, 14, 22, 30, 31, 39)), ("audit_cycle", (6, 8, 10, 14, 15))):
        for size in sizes:
            row = measure(profile, size, args.repetitions)
            writer.writerow((profile, size, args.repetitions, *row, fingerprint))


if __name__ == "__main__":
    main()
