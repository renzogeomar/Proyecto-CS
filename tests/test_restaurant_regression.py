import json
import os
import unittest
from pathlib import Path

import _bootstrap  # noqa: F401

from modelador.adapters.postgres import validate_postgres
from modelador.core import (
    ModelError,
    PrimaryKeyError,
    audit_model,
    parse_fds,
    synthesize_3nf,
)
from modelador.pipeline import design
from modelador.sql import compile_ddl

FIXTURE = Path(__file__).parent / "fixtures/restaurante_fastapi_v1.json"
DSN = os.getenv("TEST_QUOTA_DATABASE_URL")


class RestaurantRegressionTests(unittest.TestCase):
    def setUp(self):
        self.original = json.loads(FIXTURE.read_text(encoding="utf-8"))
        self.answer = self.original["agent_output"]
        self.attributes = self.answer["attributes"]
        self.dependencies = self.answer["functional_dependencies"]

    def test_audit_explains_why_order_id_is_not_a_primary_key(self):
        audit = audit_model(self.attributes, self.dependencies, self.answer["tables"])
        order = next(item for item in audit["tables"] if item["table"] == "ordenes")
        self.assertEqual(order["primary_key"], ["orden_id"])
        self.assertEqual(order["primary_key_closure"], ["estado_orden", "orden_hora_creacion", "orden_id"])
        self.assertEqual(order["primary_key_missing_attributes"], ["comensal_id", "mesa_id", "mesero_id", "platillo_id"])
        self.assertEqual(order["candidate_keys"], [["comensal_id", "mesa_id", "mesero_id", "orden_id", "platillo_id"]])
        self.assertEqual(order["violations"], [
            {"determinant": ["orden_id"], "dependent": "estado_orden"},
            {"determinant": ["orden_id"], "dependent": "orden_hora_creacion"},
        ])
        self.assertFalse(audit["valid_3nf"])
        self.assertFalse(audit["contains_candidate_key"])
        self.assertEqual((audit["missing_attributes"], audit["unpreserved_dependencies"]), ([], []))
        with self.assertRaisesRegex(PrimaryKeyError, "ordenes no determina comensal_id, mesa_id, mesero_id, platillo_id"):
            compile_ddl(self.answer["tables"], self.answer["dictionary"], audit=audit)

    def test_new_single_run_retains_original_output_and_rejects_sql(self):
        outer = self

        class RecordedClient:
            model = outer.original["model"]

            def ask(self, system, prompt, schema):
                outer.assertEqual(prompt, "Requisitos de negocio:\n\n" + outer.original["requirements"])
                return outer.answer, {}

        result = design(self.original["requirements"], RecordedClient(), mode="single")
        self.assertEqual(result["status"], "error")
        self.assertEqual(result["error_code"], "inconsistent_primary_key")
        self.assertNotIn("artifact", result)
        entry, = result["trace"]
        self.assertTrue(entry["generation_complete"])
        self.assertEqual(entry["output"], self.answer)
        self.assertFalse(entry["design_audit"]["valid_3nf"])

    def test_synthesis_can_use_original_dependencies_without_rewriting_them(self):
        fds = parse_fds(self.dependencies, self.attributes)
        tables = synthesize_3nf(self.attributes, fds)
        audit = audit_model(self.attributes, self.dependencies, tables)
        self.assertTrue(audit["valid_3nf"])
        self.assertTrue(audit["contains_candidate_key"])
        self.assertEqual(audit["unpreserved_dependencies"], [])
        self.assertIn('PRIMARY KEY ("orden_id")', compile_ddl(tables, self.answer["dictionary"], audit=audit)["ddl"])

    @unittest.skipUnless(DSN, "Configura TEST_QUOTA_DATABASE_URL")
    def test_postgres_accepted_the_historical_ddl_even_with_failed_3nf(self):
        validation = validate_postgres(self.original["historical_ddl"], DSN)
        self.assertEqual(validation["status"], "passed", validation)
        self.assertFalse(self.original["historical_audit"]["valid_3nf"])

    def test_rejects_nonminimal_primary_keys_and_audit_of_different_tables(self):
        attrs = ["a", "b", "c"]
        fds = [{"determinant": ["a"], "dependent": ["b", "c"]}]
        tables = [{"name": "r", "columns": attrs, "primary_key": ["a", "b"]}]
        dictionary = [{"name": name, "type": "TEXT", "nullable": False} for name in attrs]
        audit = audit_model(attrs, fds, tables)
        with self.assertRaisesRegex(PrimaryKeyError, "no es una clave candidata"):
            compile_ddl(tables, dictionary, audit=audit)
        with self.assertRaisesRegex(PrimaryKeyError, "no corresponde"):
            compile_ddl([{**tables[0], "columns": ["a", "b"], "primary_key": ["a"]}], dictionary, audit=audit)
        with self.assertRaisesRegex(PrimaryKeyError, "no coinciden"):
            compile_ddl([{**tables[0], "name": "other"}], dictionary, audit=audit)

    def test_invalid_dependency_shapes_and_names_have_explicit_errors(self):
        invalid = [None, [{"determinant": "id", "dependent": ["name"]}],
                   [{"determinant": ["id"], "dependent": [["name"]]}],
                   [{"determinant": ["id"], "dependent": ["outside"]}]]
        for raw in invalid:
            with self.subTest(dependencies=raw), self.assertRaises(ModelError):
                parse_fds(raw, ["id", "name"])
