import json
import os
import unittest
from pathlib import Path

import _bootstrap  # noqa: F401

from modelador.adapters.postgres import validate_postgres
from modelador.agents import name_tables
from modelador.core import (
    ModelError,
    audit_model,
    parse_fds,
    require_coverage,
    synthesize_3nf,
)
from modelador.pipeline import design
from modelador.sql import compile_ddl, derive_foreign_keys

ROOT = Path(__file__).resolve().parents[1]
PEDIDOS = json.loads((ROOT / "tests/fixtures/pedidos_primera_serie.json").read_text())
CASES = json.loads((ROOT / "experiments/cases/reference.json").read_text())
DSN = os.getenv("TEST_QUOTA_DATABASE_URL")


def dictionary(attributes):
    return [{"name": name, "type": "TEXT", "nullable": True, "description": "texto libre"} for name in attributes]


def table(name, columns, primary_key):
    return {"name": name, "columns": columns.split(), "primary_key": primary_key.split()}


class RelationalDDLTests(unittest.TestCase):
    def test_quoted_order_in_all_four_recorded_failures(self):
        failures = [fixture for fixture in PEDIDOS if fixture["mode"] == "multi"]
        self.assertEqual(len(failures), 4)
        for fixture in failures:
            with self.subTest(source=fixture["source"]):
                artifact = fixture["artifact"]
                self.assertIn("CREATE TABLE order (", artifact["ddl"])
                self.assertEqual(fixture["postgres"]["status"], "failed")
                compiled = compile_ddl(artifact["tables"], artifact["dictionary"], artifact.get("coder"),
                                       audit=artifact["audit"])
                self.assertIn('CREATE TABLE "order" (', compiled["ddl"])
                self.assertIn('REFERENCES "order" ("order_id") ON DELETE RESTRICT', compiled["ddl"])

    @unittest.skipUnless(DSN, "Configura TEST_QUOTA_DATABASE_URL")
    def test_all_four_corrected_ddls_execute_in_postgres(self):
        for fixture in PEDIDOS:
            if fixture["mode"] != "multi":
                continue
            with self.subTest(source=fixture["source"]):
                artifact = fixture["artifact"]
                old = validate_postgres(artifact["ddl"], DSN)
                self.assertEqual(old["status"], "failed", old)
                self.assertIn('at or near "order"', old["detail"])
                ddl = compile_ddl(artifact["tables"], artifact["dictionary"], artifact.get("coder"),
                                  audit=artifact["audit"])["ddl"]
                repaired = validate_postgres(ddl, DSN)
                self.assertEqual(repaired["status"], "passed", repaired)

    def test_complete_primary_keys_only_and_expected_case_references(self):
        for case in CASES:
            with self.subTest(case=case["id"]):
                expected = case["expected"]
                attrs, dependencies = expected["attributes"], expected["functional_dependencies"]
                tables = synthesize_3nf(attrs, parse_fds(dependencies, attrs))
                fks = derive_foreign_keys(tables)
                keys = {item["name"]: sorted(item["primary_key"]) for item in tables}
                actual = [{"source_key": keys[fk["source_table"]], "target_key": sorted(fk["referenced_columns"])} for fk in fks]
                self.assertCountEqual(actual, expected["expected_foreign_keys"])
                self.assertTrue(all(fk["fk_origin"] == "complete_target_primary_key" for fk in fks))
        partial_and_identical = [table("parent", "a b", "a b"), table("peer", "a b", "b a"),
                                 table("child", "id a", "id")]
        self.assertEqual(derive_foreign_keys(partial_and_identical), [])

    def test_reserved_identifiers_unique_indexes_cycles_and_cardinality(self):
        tables = [table("order", "order user group", "order user"),
                  table("group", "user group order", "user group"),
                  table("keyword", "user", "user")]
        attributes = ["order", "user", "group"]
        audit = audit_model(attributes, [
            {"determinant": ["order", "user"], "dependent": ["group"]},
            {"determinant": ["user", "group"], "dependent": ["order"]},
            {"determinant": ["group", "order"], "dependent": ["user"]},
        ], tables)
        result = compile_ddl(tables, dictionary(["order", "user", "group"]), audit=audit,
                             relationships=[{"from_entity": "keyword", "to_entity": "order", "cardinality": "1:N"},
                                            {"from_entity": "group", "to_entity": "keyword", "cardinality": "1:N"}])
        ddl = result["ddl"]
        self.assertIn('UNIQUE ("group", "order")', ddl)
        self.assertIn('"group" TEXT NOT NULL', ddl)
        self.assertEqual(result["foreign_key_cycles"], [["group", "order"]])
        self.assertIn('CREATE INDEX ON "order" ("user", "group");', ddl)
        self.assertNotIn('CREATE INDEX ON "group" ("user");', ddl)
        self.assertEqual(len(result["ddl_warnings"]), 2)

    @unittest.skipUnless(DSN, "Configura TEST_QUOTA_DATABASE_URL")
    def test_candidate_keys_and_reserved_columns_execute_in_postgres(self):
        tables = [table("order", "order user group", "order"), table("user", "user", "user")]
        audit = audit_model(["order", "user", "group"], [
            {"determinant": ["order"], "dependent": ["user", "group"]},
            {"determinant": ["group"], "dependent": ["order"]},
        ], tables)
        result = compile_ddl(tables, dictionary(["order", "user", "group"]), audit=audit)
        postgres = validate_postgres(result["ddl"], DSN)
        self.assertEqual(postgres["status"], "passed", postgres)

    def test_rejects_unsafe_identifiers_types_and_invalid_primary_keys(self):
        attrs = dictionary(["id"])
        for identifier in ('t"; DROP TABLE x; --', "z" * 64):
            with self.subTest(identifier=identifier), self.assertRaisesRegex(ModelError, "Identificador"):
                compile_ddl([table(identifier, "id", "id")], attrs)
        with self.assertRaisesRegex(ModelError, "columna reservado"):
            compile_ddl([table("data", "ctid", "ctid")], dictionary(["ctid"]))
        for key in ("", "unknown", "id id"):
            with self.subTest(key=key), self.assertRaises(ModelError):
                compile_ddl([table("data", "id", key)], attrs)
        with self.assertRaisesRegex(ModelError, "Tipo de diccionario"):
            compile_ddl([table("data", "id", "id")], [{**attrs[0], "type": "TEXT); --"}])
        with self.assertRaisesRegex(ModelError, "Tipo propuesto"):
            compile_ddl([table("data", "id", "id")], attrs, {"column_types": {"id": "TEXT); --"}})
        self.assertNotIn("texto libre", compile_ddl([table("data", "id", "id")], attrs)["ddl"])

    def test_names_prefer_exact_then_overlap_avoid_collisions_and_mark_fallbacks(self):
        tables = [table("customer_data", "a b", "a"), table("other_data", "a c", "a"),
                  table("another_data", "d e", "d"), table("order", "f", "f")]
        entities = [{"name": "customer", "attributes": ["a", "c"]},
                    {"name": "order", "attributes": ["d", "e", "g"]},
                    {"name": "customer_data", "attributes": ["a", "b", "h"]}]
        result = name_tables(tables, entities)
        self.assertEqual(result, name_tables(tables, reversed(entities)))
        self.assertEqual([item["name"] for item in result], ["customer_data", "customer", "order", "order_2"])
        self.assertTrue(result[-1]["auto_named"])
        self.assertTrue(all("auto_named" not in t for t in result[:-1]))

    def test_incomplete_historical_designs_remain_distinct_from_ddl_failures(self):
        expected = next(case["expected"] for case in CASES if case["id"] == "pedidos_tienda")
        singles = [fixture for fixture in PEDIDOS if fixture["mode"] == "single"]
        self.assertEqual(len(singles), 4)
        for fixture in singles:
            with self.subTest(model=fixture["model"], thermal=fixture["thermal"]):
                artifact = fixture["artifact"]
                if fixture["model"].startswith("deepseek"):
                    with self.assertRaisesRegex(ModelError, "customer_name"):
                        require_coverage(artifact["audit"])
                    reference = audit_model(expected["attributes"], expected["functional_dependencies"], artifact["tables"])
                    self.assertEqual(reference["missing_attributes"], ["customer_name"])
                    self.assertIn({"determinant": ["customer_id"], "dependent": "customer_name"},
                                  reference["unpreserved_dependencies"])
                else:
                    self.assertFalse(artifact["audit"]["valid_3nf"])
                    self.assertTrue(fixture["metrics"]["success"])
                    self.assertEqual((fixture["metrics"]["fd_precision"], fixture["metrics"]["fd_recall"]), (0.8, 0.667))

    def test_rejects_missing_declared_attribute_and_unpreserved_declared_dependency(self):
        fixture = next(item for item in PEDIDOS if item["model"].startswith("deepseek") and item["mode"] == "single")
        artifact = fixture["artifact"]
        answer = {**artifact["analysis"], "tables": artifact["tables"], "dictionary": artifact["dictionary"]}

        class Client:
            model = "fixture"

            def ask(self, system, prompt, schema):
                return answer, {}

        result = design("requisitos de prueba", Client(), mode="single")
        self.assertEqual(result["status"], "error")
        self.assertIn("Atributos declarados ausentes: ['customer_name']", result["error"])
        self.assertIn("'determinant': ['customer_id'], 'dependent': 'customer_name'", result["error"])
        self.assertTrue(result["trace"][0]["generation_complete"])

        answer["attributes"] = [name for name in answer["attributes"] if name != "customer_name"]
        answer["functional_dependencies"] = [fd for fd in answer["functional_dependencies"] if "customer_name" not in fd["dependent"]]
        answer["dictionary"] = [column for column in answer["dictionary"] if column["name"] != "customer_name"]
        unknown_to_generator = design("requisitos de prueba", Client(), mode="single")
        self.assertEqual(unknown_to_generator["status"], "ok", unknown_to_generator.get("error"))
