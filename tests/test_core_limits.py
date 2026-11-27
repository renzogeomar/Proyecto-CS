"""Equivalencia exacta y límites del cálculo determinista."""

import itertools
import random
import unittest
from unittest.mock import patch

import _bootstrap  # noqa: F401

from modelador.core import (
    MAX_CASE_ATTRIBUTES,
    MAX_TABLE_ATTRIBUTES,
    ModelLimitError,
    _projected_basis,
    audit_3nf,
    audit_model,
    candidate_keys,
    canonical_cover,
    closure,
    parse_fds,
    projected_fds,
    synthesize_3nf,
)


def subsets(attributes):
    ordered = sorted(attributes)
    return [frozenset(subset) for size in range(len(ordered) + 1) for subset in itertools.combinations(ordered, size)]


def slow_closure(seed, fds):
    """Oráculo directo por punto fijo."""
    found = set(seed)
    while True:
        updated = found | {right for left, right in fds if left <= found}
        if updated == found:
            return found
        found = updated


def chain(size):
    attributes = [f"a{i:02d}" for i in range(size)]
    dependencies = [{"determinant": [a], "dependent": [b]} for a, b in zip(attributes, attributes[1:])]
    return attributes, dependencies


class CoreLimitsTests(unittest.TestCase):
    def test_small_theories_have_equivalent_closures_keys_and_3nf_violations(self):
        rng = random.Random(42)
        universe = set("abcdef")
        determinants = [seed for seed in subsets(universe) if seed]
        for trial in range(20):
            with self.subTest(theory=trial):
                fds = [(left, right) for left in rng.sample(determinants, 15)
                       for right in sorted(universe - left) if rng.random() < 0.35]
                relation = set(rng.sample(sorted(universe), rng.randint(2, 5)))
                projected = projected_fds(relation, fds)
                cover = canonical_cover(fds)
                for seed in subsets(universe):
                    expected = slow_closure(seed, fds)
                    self.assertEqual(closure(seed, fds), expected)
                    self.assertEqual(closure(seed, cover), expected)
                relation_subsets = subsets(relation)
                projections = {seed: slow_closure(seed, fds) & relation for seed in relation_subsets}
                self.assertTrue(all(closure(seed, projected) == expected for seed, expected in projections.items()))
                keys = [seed for seed, determined in projections.items() if determined == relation
                        and not any(other < seed and projected_set == relation for other, projected_set in projections.items())]
                self.assertEqual(candidate_keys(relation, projected), keys)
                prime = set().union(*keys)
                violations = [(left, right) for left, determined in projections.items() if determined != relation
                              for right in sorted(determined - left - prime)
                              if not any(right in known for other, known in projections.items() if other < left)]
                report = audit_3nf({"name": "r", "columns": sorted(relation), "primary_key": sorted(keys[0])}, fds)
                self.assertEqual(report["violations"], [{"determinant": sorted(left), "dependent": right} for left, right in violations])

    def test_projection_follows_dependencies_through_attributes_outside_the_table(self):
        fds = [(frozenset("a"), "bridge"), (frozenset(["bridge"]), "b")]
        self.assertEqual(projected_fds({"a", "b"}, fds), [(frozenset("a"), "b")])

    def test_audit_considers_dependencies_crossing_tables(self):
        attributes = list("abcd")
        local = [{"determinant": ["a"], "dependent": ["b", "c"]},
                 {"determinant": ["b"], "dependent": ["d"]}]
        tables = [{"name": "first", "columns": list("abc"), "primary_key": ["a"]},
                  {"name": "second", "columns": list("bd"), "primary_key": ["b"]}]
        self.assertTrue(audit_model(attributes, local, tables)["valid_3nf"])
        global_fds = [*local, {"determinant": ["d"], "dependent": ["c"]}]
        audit = audit_model(attributes, global_fds, tables)
        self.assertFalse(audit["valid_3nf"])
        self.assertIn({"determinant": ["b"], "dependent": "c"}, audit["tables"][0]["violations"])
        self.assertEqual(audit["unpreserved_dependencies"], [{"determinant": ["d"], "dependent": "c"}])

    def test_sparse_synthesis_and_audit_at_several_sizes(self):
        for size in (4, MAX_TABLE_ATTRIBUTES, 22, MAX_CASE_ATTRIBUTES):
            with self.subTest(size=size):
                attributes, dependencies = chain(size)
                tables = synthesize_3nf(attributes, parse_fds(dependencies, attributes))
                with patch("modelador.core._projected_basis", wraps=_projected_basis) as project:
                    audit = audit_model(attributes, dependencies, tables)
                self.assertEqual(project.call_count, len(tables))
                self.assertTrue(audit["valid_3nf"])
                self.assertTrue(audit["contains_candidate_key"])
                self.assertEqual(audit["unpreserved_dependencies"], [])

    def test_dense_projection_at_exact_table_limit_keeps_minimal_basis(self):
        attrs, dependencies = chain(MAX_TABLE_ATTRIBUTES)
        dependencies.append({"determinant": [attrs[-1]], "dependent": [attrs[0]]})
        fds = parse_fds(dependencies, attrs)
        projection = projected_fds(attrs, fds)
        self.assertEqual(len(projection), len(attrs) * (len(attrs) - 1))
        self.assertTrue(all(len(left) == 1 for left, _ in projection))
        check = audit_3nf({"name": "dense", "columns": attrs, "primary_key": attrs[:1]}, fds)
        self.assertTrue(check["valid"])
        self.assertEqual(check["candidate_keys"], [[attr] for attr in attrs])

    def test_domain_and_table_limits_stop_before_exact_enumeration(self):
        for size in (MAX_CASE_ATTRIBUTES + 1, 39):
            attrs, dependencies = chain(size)
            with self.subTest(size=size), patch("modelador.core.canonical_cover") as cover:
                with self.assertRaises(ModelLimitError) as caught:
                    synthesize_3nf(attrs, parse_fds(dependencies, attrs))
                self.assertEqual(caught.exception.code, "case_attribute_limit")
                cover.assert_not_called()
        attrs, dependencies = chain(MAX_TABLE_ATTRIBUTES + 1)
        with patch("modelador.core._projected_basis") as project, self.assertRaises(ModelLimitError) as caught:
            audit_model(attrs, dependencies, [{"name": "wide", "columns": attrs, "primary_key": attrs[:1]}])
        self.assertEqual(caught.exception.code, "table_attribute_limit")
        self.assertEqual(caught.exception.details["table"], "wide")
        project.assert_not_called()

    def test_case_within_limit_can_require_a_table_over_its_own_limit(self):
        attrs, _ = chain(MAX_CASE_ATTRIBUTES)
        fds = [(frozenset({left}), right) for left, right in zip(attrs[:15], attrs[15:])]
        with self.assertRaises(ModelLimitError) as caught:
            synthesize_3nf(attrs, fds)
        self.assertEqual(caught.exception.code, "table_attribute_limit")
        self.assertEqual(caught.exception.details["actual_attributes"], 15)
