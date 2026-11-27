import unittest

import _bootstrap  # noqa: F401

from modelador.presentation import present_design


class PresentationTests(unittest.TestCase):
    def test_failure_statuses_distinguish_json_schema_and_provider_errors(self):
        cases = (
            ("ollama_output_limit", "failed", "unverified"),
            ("ollama_json_invalid", "failed", "unverified"),
            ("ollama_timeout", "unverified", "unverified"),
            ("ollama_schema_mismatch", "passed", "failed"),
            ("schema_mismatch", "passed", "failed"),
            ("case_attribute_limit", "passed", "failed"),
            ("table_attribute_limit", "passed", "failed"),
            ("quota_exhausted", "unverified", "unverified"),
            ("transport_error", "unverified", "unverified"),
        )
        for code, json_status, structure in cases:
            with self.subTest(code=code):
                result = present_design({"status": "error", "mode": "multi", "error_code": code})
                self.assertEqual(result["checks"]["json"], json_status)
                self.assertEqual(result["checks"]["structure"], structure)
                self.assertEqual(result["checks"]["ddl"], "not_run")

    def test_ddl_can_pass_for_a_lossy_decomposition(self):
        result = present_design({"status": "ok", "postgres": {"status": "passed"}, "artifact": {"audit": {
            "tables": [{"valid": True, "primary_key_is_candidate": True}],
            "lossless_join": False, "missing_attributes": [], "unpreserved_dependencies": [],
        }}})
        checks = result["checks"]
        self.assertEqual(checks["ddl"], "passed")
        self.assertEqual(checks["normalization"], "passed")
        self.assertEqual(checks["dependencies"], "passed")
        self.assertEqual(checks["lossless_join"], "failed")

    def test_manual_edit_has_no_llm_json_and_legacy_join_is_unknown(self):
        result = present_design({"status": "ok", "source": "manual_edit", "artifact": {"audit": {
            "tables": [{"valid": True, "primary_key_is_candidate": True}],
            "missing_attributes": [], "unpreserved_dependencies": [], "contains_candidate_key": True,
        }}})
        self.assertEqual(result["checks"]["json"], "not_applicable")
        self.assertEqual(result["checks"]["lossless_join"], "unverified")
        self.assertIn("versión guardada", result["requirements_review"]["warnings"][0])
