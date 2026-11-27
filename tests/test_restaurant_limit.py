"""Reproducción del límite del restaurante y comprobaciones de un alcance acotado."""

import json
import os
import unittest
from pathlib import Path
from uuid import uuid4

import _bootstrap  # noqa: F401

from modelador.adapters.postgres import validate_postgres
from modelador.core import audit_model, require_coverage
from modelador.pipeline import design
from modelador.sql import compile_ddl

FIXTURE = Path(__file__).parent / "fixtures/restaurante_ollama_limite.json"
DSN = os.getenv("TEST_QUOTA_DATABASE_URL")


def read_evidence():
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


class RecordedAnalyst:
    provider = "ollama"
    model = "qwen3.5:4b"
    progress = None

    def __init__(self, evidence):
        self.evidence = evidence
        self.ollama_options = evidence["run_options"]["ollama_options"]
        self.calls = []

    def ask(self, system, prompt, schema=None):
        self.calls.append(prompt)
        return self.evidence["first_analysis"], self.evidence["historical_attempts"][0]["usage"]


def scoped_restaurant():
    """Supuestos explícitos de un caso sintético para verificar el compilador."""
    relations = {
        "ordenes": ("orden_id", "orden_estado"),
        "platillos": ("platillo_id", "platillo_nombre"),
        "cocineros": ("cocinero_id", "cocinero_nombre"),
        "detalles": ("detalle_id", "orden_id", "platillo_id", "cocinero_id", "cantidad"),
        "pagos": ("pago_id", "orden_id", "importe"),
    }
    attributes = sorted({column for columns in relations.values() for column in columns})
    dependencies = [{"determinant": [columns[0]], "dependent": list(columns[1:])} for columns in relations.values()]
    tables = [{"name": name, "columns": list(columns), "primary_key": [columns[0]]} for name, columns in relations.items()]
    dictionary = [{"name": attr, "type": "TEXT", "nullable": attr == "cocinero_id", "description": attr}
                  for attr in attributes]
    audit = audit_model(attributes, dependencies, tables)
    return audit, compile_ddl(tables, dictionary, audit=audit)


class RestaurantLimitTests(unittest.TestCase):
    def test_recorded_multi_response_stops_after_one_analyst_call(self):
        evidence = read_evidence()
        self.assertEqual(evidence["mode"], "multi")
        attempts = evidence["historical_attempts"]
        self.assertEqual([a["attributes"] for a in attempts], [37, 39, 39])
        self.assertEqual([a["usage"]["done_reason"] for a in attempts], ["stop"] * 3)
        self.assertEqual([a["usage"]["output_tokens"] for a in attempts], [1791, 1752, 1752])
        client = RecordedAnalyst(evidence)
        result = design(evidence["requirements"], client, mode=evidence["mode"])
        self.assertEqual(len(client.calls), 1)
        self.assertEqual(result["status"], "error")
        self.assertEqual(result["error_code"], "case_attribute_limit")
        self.assertEqual(result["error_details"], {"scope": "case", "actual_attributes": 37, "max_attributes": 30})
        self.assertNotIn("artifact", result)
        analyst, auditor = result["trace"]
        self.assertEqual((analyst["agent"], auditor["agent"]), ("analyst", "auditor"))
        self.assertEqual(analyst["output"], evidence["first_analysis"])
        self.assertEqual(analyst["usage"], attempts[0]["usage"])
        self.assertEqual(analyst["ollama_options"], client.ollama_options)
        self.assertEqual(analyst["status"], "rejected")
        self.assertFalse(auditor["will_retry"])
        self.assertEqual(auditor["error_details"], result["error_details"])

    def test_wide_synthesized_table_also_stops_without_retry(self):
        evidence = read_evidence()
        attributes = [f"a{index:02d}" for index in range(15)]
        evidence["first_analysis"] = {
            "attributes": attributes,
            "functional_dependencies": [{"determinant": attributes[:1], "dependent": attributes[1:]}],
            "entities": [], "assumptions": [], "relationships": [],
        }
        client = RecordedAnalyst(evidence)
        result = design("Dominio con una tabla ancha", client)
        self.assertEqual((result["error_code"], len(client.calls)), ("table_attribute_limit", 1))
        self.assertEqual(result["trace"][-1]["error_details"]["actual_attributes"], 15)
        self.assertFalse(result["trace"][-1]["will_retry"])

    def test_scoped_tables_pass_local_checks_and_show_the_global_key_gap(self):
        audit, compiled = scoped_restaurant()
        self.assertTrue(audit["valid_3nf"])
        require_coverage(audit)
        self.assertFalse(audit["contains_candidate_key"])
        self.assertFalse(audit["lossless_join"])
        self.assertTrue(all(item["primary_key_is_candidate"] for item in audit["tables"]))
        actual = {(fk["source_table"], fk["target_table"], tuple(fk["columns"])) for fk in compiled["foreign_keys"]}
        self.assertEqual(actual, {("detalles", "ordenes", ("orden_id",)), ("detalles", "platillos", ("platillo_id",)),
                                  ("detalles", "cocineros", ("cocinero_id",)), ("pagos", "ordenes", ("orden_id",))})

    @unittest.skipUnless(DSN, "Configura TEST_QUOTA_DATABASE_URL")
    def test_postgres_applies_scoped_ddl_and_enforces_the_payment_reference(self):
        _, compiled = scoped_restaurant()
        ddl = compiled["ddl"]
        statements = """
INSERT INTO "ordenes" VALUES ('orden_1', 'abierta');
INSERT INTO "platillos" VALUES ('platillo_1', 'entrada');
INSERT INTO "cocineros" VALUES ('cocinero_1', 'nombre');
INSERT INTO "detalles" VALUES ('detalle_1', 'orden_1', 'platillo_1', 'cocinero_1', '2');
INSERT INTO "detalles" VALUES ('detalle_2', 'orden_1', 'platillo_1', NULL, '1');
INSERT INTO "pagos" VALUES ('pago_1', 'orden_1', '10');
"""
        import psycopg
        from psycopg import sql

        passed = validate_postgres(ddl, DSN)
        self.assertEqual(passed["status"], "passed", passed)
        schema = sql.Identifier("test_restaurant_" + uuid4().hex[:12])
        with psycopg.connect(DSN) as db:
            try:
                db.execute(sql.SQL("CREATE SCHEMA {}").format(schema))
                db.execute(sql.SQL("SET LOCAL search_path TO {}").format(schema))
                db.execute(ddl)
                db.execute(statements)
                with self.assertRaises(psycopg.errors.ForeignKeyViolation) as caught:
                    db.execute('INSERT INTO "pagos" VALUES (%s, %s, %s)', ("pago_2", "ausente", "10"))
                self.assertEqual(caught.exception.diag.constraint_name, "pagos_orden_id_fkey")
            finally:
                db.rollback()
