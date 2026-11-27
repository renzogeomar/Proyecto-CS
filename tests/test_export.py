import json
import re
import unittest
from pathlib import Path

import _bootstrap  # noqa: F401

from modelador.core import audit_model, parse_fds, synthesize_3nf
from modelador.export import export_design, mermaid_er
from modelador.sql import compile_ddl


class ExportTests(unittest.TestCase):
    def test_enrollment_er_matches_mermaid_subset_and_fk_metadata(self):
        root = Path(__file__).resolve().parents[1]
        expected = json.loads((root / "experiments/cases/reference.json").read_text())[0]["expected"]
        attributes = expected["attributes"]
        dependencies = expected["functional_dependencies"]
        tables = synthesize_3nf(attributes, parse_fds(dependencies, attributes))
        dictionary = [{"name": attr, "type": "TEXT", "nullable": False, "description": attr} for attr in attributes]
        audit = audit_model(attributes, dependencies, tables)
        sql = compile_ddl(tables, dictionary, audit=audit)
        artifact = {"tables": tables, "dictionary": dictionary, "audit": audit, **sql}
        mermaid = mermaid_er(artifact)
        lines = iter(mermaid.splitlines())
        self.assertEqual(next(lines), "erDiagram")
        entities = {}
        for table in tables:
            match = re.fullmatch(r'    (entity_\d+)\["([a-z0-9_]+)"\] \{', next(lines))
            self.assertIsNotNone(match)
            entity, name = match.groups()
            self.assertEqual(name, table["name"])
            entities[entity] = table
            for column in table["columns"]:
                match = re.fullmatch(r"        TEXT (\w+)(?: ((?:PK|FK)(?:, FK)?))?", next(lines))
                self.assertIsNotNone(match)
                self.assertEqual(match[1], column)
                self.assertEqual("PK" in (match[2] or ""), column in table["primary_key"])
                self.assertEqual("FK" in (match[2] or ""), any(
                    fk["source_table"] == name and column in fk["columns"] for fk in sql["foreign_keys"]
                ))
            self.assertEqual(next(lines), "    }")
        observed = []
        for line in lines:
            match = re.fullmatch(r'    (entity_\d+) \|\|(?:--|\.\.)o\{ (entity_\d+) : "([a-z0-9_, ]+)"', line)
            self.assertIsNotNone(match)
            target, source, columns = match.groups()
            observed.append((entities[source]["name"], entities[target]["name"], columns))
        self.assertCountEqual(observed, [(fk["source_table"], fk["target_table"], ", ".join(fk["columns"]))
                                         for fk in sql["foreign_keys"]])
        self.assertEqual(mermaid_er({key: value for key, value in artifact.items() if key != "foreign_keys"}), mermaid)
        result = {"artifact": artifact}
        self.assertEqual(export_design(result, "er"), (mermaid, "text/plain"))
        self.assertEqual(export_design(result, "ddl")[0], artifact["ddl"])
        self.assertEqual(json.loads(export_design(result, "json")[0]), result)
        self.assertIn("student_id", export_design(result, "dictionary.csv")[0])
        self.assertIn("| student_id |", export_design(result, "dictionary.md")[0])
