"""Regresiones de la prueba de unión sin pérdida por dependencias funcionales."""

import unittest
from unittest.mock import patch

import _bootstrap  # noqa: F401

from modelador.core import audit_model, closure, parse_fds, synthesize_3nf


def tables(*shapes):
    return [{"name": f"rel_{index}", "columns": list(shape), "primary_key": list(key)}
            for index, (shape, key) in enumerate(shapes)]


def fd(left, right):
    return {"determinant": list(left), "dependent": list(right)}


class LosslessJoinTests(unittest.TestCase):
    def test_binary_lossless_matches_intersection_criterion(self):
        attributes = list("abc")
        plans = ((), (fd("a", "b"),), (fd("b", "a"),), (fd("b", "c"),), (fd("ab", "c"),))
        left, right = set("ab"), set("bc")
        for fds in plans:
            with self.subTest(fds=fds):
                expected = closure(left & right, parse_fds(list(fds), attributes))
                audit = audit_model(attributes, list(fds), tables(("ab", "ab"), ("bc", "bc")))
                self.assertEqual(audit["lossless_join"], left <= expected or right <= expected)

    def test_containing_a_key_is_insufficient_for_an_arbitrary_decomposition(self):
        audit = audit_model(list("abc"), [fd("a", "bc")], tables(("ab", "a"), ("bc", "bc")))
        self.assertTrue(audit["contains_candidate_key"])
        self.assertFalse(audit["lossless_join"])
        self.assertEqual(audit["lossless_join_reason"], "fixed_point")

    def test_three_relations_prove_lossless_across_multiple_passes(self):
        audit = audit_model(list("abcd"), [fd("c", "d"), fd("b", "c"), fd("a", "b")],
                            tables(("ab", "a"), ("bc", "b"), ("cd", "c")))
        self.assertTrue(audit["lossless_join"])
        self.assertTrue(audit["valid_3nf"])
        self.assertFalse(audit["missing_attributes"] or audit["unpreserved_dependencies"])

    def test_classical_synthesis_adds_the_missing_candidate_relation(self):
        attrs, fds = list("abcd"), [fd("a", "b"), fd("c", "d")]
        isolated = audit_model(attrs, fds, tables(("ab", "a"), ("cd", "c")))
        self.assertTrue(isolated["valid_3nf"])
        self.assertFalse(isolated["lossless_join"])
        self.assertFalse(isolated["unpreserved_dependencies"])
        result = synthesize_3nf(attrs, parse_fds(fds, attrs))
        self.assertIn({"a", "c"}, [set(relation["columns"]) for relation in result])
        audit = audit_model(attrs, fds, result)
        self.assertTrue(audit["contains_candidate_key"] and audit["lossless_join"] and audit["valid_3nf"])
        self.assertFalse(audit["missing_attributes"] or audit["unpreserved_dependencies"])

    def test_missing_coverage_and_bounded_work_are_unverified(self):
        fds = [fd("a", "bc")]
        missing = audit_model(list("abc"), fds, tables(("ab", "a")))
        self.assertIsNone(missing["lossless_join"])
        self.assertEqual(missing["lossless_join_reason"], "missing_attributes")
        with patch("modelador.core.MAX_CHASE_WORK", 1):
            limited = audit_model(list("abc"), fds, tables(("ab", "a"), ("ac", "a")))
        self.assertIsNone(limited["lossless_join"])
        self.assertEqual(limited["lossless_join_reason"], "work_limit")
