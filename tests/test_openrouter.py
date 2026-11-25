import io
import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

import _bootstrap  # noqa: F401

from modelador.adapters.openrouter import OpenRouter, OpenRouterError
from modelador.agents import (
    ANALYST_SCHEMA,
    SINGLE_SCHEMA,
    coder_schema,
    dictionary_schema,
)
from modelador.pipeline import design


class OpenRouterTests(unittest.TestCase):
    def test_schemas_use_strict_objects(self):
        def check(node):
            if isinstance(node, dict):
                if node.get("type") == "object":
                    self.assertIs(node.get("additionalProperties"), False)
                    self.assertEqual(set(node.get("properties", {})), set(node.get("required", [])))
                for value in node.values():
                    check(value)
            elif isinstance(node, list):
                for value in node:
                    check(value)
        for schema in (ANALYST_SCHEMA, SINGLE_SCHEMA, coder_schema(["student_id"]), dictionary_schema(["student_id"])):
            check(schema)

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = str(Path(self.temp.name) / "quota.db")
        self.client = OpenRouter("example/model:free", "secret", ledger_path=self.path)

    def test_paid_or_missing_configuration_is_rejected(self):
        for model, key in [("example/model", "secret"), ("example/model:free", "")]:
            with self.subTest(model=model), self.assertRaises(OpenRouterError):
                OpenRouter(model, key, ledger_path=self.path)

    def test_request_uses_schema_zero_prices_and_records_usage(self):
        body = {"choices": [{"message": {"content": '{"answer": 1}'}}],
                "model": "actual-model", "usage": {"prompt_tokens": 12, "completion_tokens": 4}}
        response = io.BytesIO(json.dumps(body).encode())
        with patch("modelador.adapters.openrouter.request.urlopen", return_value=response) as open_url:
            answer, usage = self.client.ask("system", "user", {"type": "object"})
        sent = json.loads(open_url.call_args.args[0].data)
        self.assertEqual(sent["provider"]["max_price"], {"prompt": 0, "completion": 0})
        self.assertTrue(sent["provider"]["require_parameters"])
        self.assertTrue(sent["response_format"]["json_schema"]["strict"])
        self.assertEqual(answer, {"answer": 1})
        self.assertEqual((usage["input_tokens"], usage["output_tokens"]), (12, 4))

    def test_transient_retries_count_towards_run_limit(self):
        self.client.max_calls_per_run = 2
        errors = [HTTPError("url", code, "error", {}, None) for code in (429, 500)]
        with patch("modelador.adapters.openrouter.request.urlopen", side_effect=errors), patch("modelador.adapters.openrouter.time.sleep"):
            with self.assertRaisesRegex(OpenRouterError, "límite de 2"):
                self.client.ask("system", "user")

    def test_daily_quota_survives_restarts_and_blocks_concurrent_calls(self):
        def reserve(_):
            client = OpenRouter("example/model:free", "secret", ledger_path=self.path, max_calls_per_day=2)
            try:
                client._reserve("llamadas", 2)
                return True
            except OpenRouterError:
                return False
        with ThreadPoolExecutor(max_workers=5) as pool:
            self.assertEqual(sum(pool.map(reserve, range(5))), 2)
        with self.assertRaisesRegex(OpenRouterError, "límite diario"):
            self.client._reserve("llamadas", 2)

    def test_run_limits_become_readable_design_error(self):
        self.client.max_requirements_chars = 4
        result = design("demasiado largo", self.client)
        self.assertEqual(result["status"], "error")
        self.assertIn("superan 4", result["error"])
        self.assertNotIn("secret", json.dumps(result))


if __name__ == "__main__":
    unittest.main()
