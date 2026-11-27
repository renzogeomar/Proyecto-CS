import json
import unittest
from pathlib import Path

import _bootstrap  # noqa: F401

from modelador.evaluation import score

ROOT = Path(__file__).resolve().parents[1]


class ExperimentalSuccessTests(unittest.TestCase):
    def test_stored_pedidos_regressions_are_classified_without_redefining_success(self):
        case = json.loads((ROOT / "experiments/cases/reference.json").read_text())[1]
        self.assertEqual(case["id"], "pedidos_tienda")
        fixtures = json.loads((ROOT / "tests/fixtures/pedidos_primera_serie.json").read_text())
        for fixture in fixtures:
            with self.subTest(source=fixture["source"]):
                result = {"status": "ok", "mode": fixture["mode"], "artifact": fixture["artifact"]}
                metrics = score(result, case["expected"], fixture["postgres"])
                self.assertEqual(metrics["success"], fixture["metrics"]["success"])
                self.assertTrue(metrics["generation_success"])
                self.assertEqual(metrics["structural_success"], fixture["mode"] == "multi")
                self.assertEqual(metrics["ddl_success"], fixture["mode"] == "single")
                self.assertFalse(metrics["integral_success"])
                if fixture["model"].startswith("deepseek") and fixture["mode"] == "single":
                    self.assertEqual(metrics["reference_missing_attributes"], ["customer_name"])
                    self.assertIn({"determinant": ["customer_id"], "dependent": "customer_name"},
                                  metrics["reference_unpreserved_dependencies"])

    def test_integral_success_requires_passed_ddl_even_after_all_other_checks(self):
        artifact = {"analysis": {"attributes": ["id", "name"],
                                 "functional_dependencies": [{"determinant": ["id"], "dependent": ["name"]}]},
                    "tables": [{"name": "thing", "columns": ["id", "name"], "primary_key": ["id"]}],
                    "audit": {"valid_3nf": True, "missing_attributes": [], "unpreserved_dependencies": [],
                              "contains_candidate_key": True}, "ddl": "DDL"}
        result = {"status": "ok", "mode": "single", "artifact": artifact}
        metrics = score(result, artifact["analysis"], {"status": "passed"})
        self.assertTrue(metrics["integral_success"])
        self.assertFalse(score(result, artifact["analysis"], {"status": "unavailable"})["integral_success"])
        rejected = {"status": "error", "mode": "single", "trace": [{"generation_complete": True}]}
        metrics = score(rejected, artifact["analysis"])
        self.assertTrue(metrics["generation_success"])
        self.assertFalse(metrics["structural_success"])
        self.assertFalse(metrics["ddl_success"])
        self.assertFalse(metrics["integral_success"])
