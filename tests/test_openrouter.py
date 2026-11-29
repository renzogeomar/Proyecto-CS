import io
import json
import os
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, redirect_stderr, redirect_stdout
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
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
from modelador.cli import main
from modelador.pipeline import design, probe_openrouter

PROBE_SCHEMA = {"type": "object", "properties": {"value": {"type": "integer"}},
                "required": ["value"], "additionalProperties": False}


def reply(content='{"value":1}', finish="stop", **overrides):
    data = {
        "id": "gen-example", "model": "example/actual:free", "provider": "Example Provider",
        "choices": [{"message": {"content": content}, "finish_reason": finish,
                     "native_finish_reason": "provider-reason"}],
        "usage": {"prompt_tokens": 12, "completion_tokens": 4, "total_tokens": 16,
                  "completion_tokens_details": {"reasoning_tokens": 2}},
    }
    return io.BytesIO(json.dumps({**data, **overrides}).encode())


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

    def usage_rows(self):
        with closing(sqlite3.connect(self.path)) as db:
            return db.execute(
                "SELECT generation_id, input_tokens, output_tokens, total_tokens, reasoning_tokens FROM usage_ledger"
            ).fetchall()

    def test_classifies_response_and_saves_usage_before_content_parsing(self):
        scenarios = [
            (None, "length", "content_empty"),
            ("   ", "stop", "content_empty"),
            ('{"value":', "length", "content_truncated"),
            ('{"value":"interrumpido', "stop", "content_truncated"),
            ('{"value": tru', "stop", "content_truncated"),
            ('{"value" = 3}', "stop", "content_invalid_json"),
            ('{"value": NaN}', "stop", "content_invalid_json"),
            ('{"value":"uno"}', "stop", "schema_mismatch"),
            ('{"value":1,"extra":true}', "stop", "schema_mismatch"),
        ]
        for index, (content, finish, code) in enumerate(scenarios):
            generation = f"gen-{index}"
            with (
                self.subTest(code=code, content=content),
                patch("modelador.adapters.openrouter.request.urlopen", return_value=reply(content, finish, id=generation)),
                self.assertRaises(OpenRouterError) as caught,
            ):
                self.client.ask("system", "user", PROBE_SCHEMA)
            exc = caught.exception
            self.assertEqual(exc.code, code)
            self.assertEqual(exc.usage["generation_id"], generation)
            self.assertEqual(exc.usage["finish_reason"], finish)
            self.assertEqual(exc.usage["native_finish_reason"], "provider-reason")
            self.assertEqual(exc.usage["response_model"], "example/actual:free")
            self.assertEqual(exc.usage["response_provider"], "Example Provider")
            self.assertEqual(exc.usage["reasoning_tokens"], 2)
            self.assertEqual(exc.partial, content or "")
        self.assertEqual(len(self.usage_rows()), len(scenarios))
        self.assertTrue(all(row[1:] == (12, 4, 16, 2) for row in self.usage_rows()))

    def test_http_decoding_is_distinct_from_missing_choices(self):
        for response, code in ((io.BytesIO(b"<html>"), "http_invalid_json"),
                               (io.BytesIO(b"[]"), "http_invalid_envelope"),
                               (reply(choices=[]), "missing_choices")):
            with (
                self.subTest(code=code),
                patch("modelador.adapters.openrouter.request.urlopen", return_value=response),
                self.assertRaises(OpenRouterError) as caught,
            ):
                self.client.ask("system", "user", PROBE_SCHEMA)
            self.assertEqual(caught.exception.code, code)
        self.assertEqual(self.usage_rows(), [("gen-example", 12, 4, 16, 2)])

    def test_refusal_and_echoed_credentials_are_redacted_in_the_trace(self):
        responses = [
            reply(choices=[{"message": {"refusal": "secret", "content": "Bearer secret sk-or-v1-other"}}]),
            reply('{"value":"secret"}'),
        ]
        with patch("modelador.adapters.openrouter.request.urlopen", side_effect=responses) as send:
            refused = design("Un requisito", self.client, mode="single")
            echoed = design("Un requisito", self.client, mode="single")
        self.assertEqual(send.call_count, 2)
        self.assertEqual(refused["error_code"], "provider_refusal")
        self.assertEqual(echoed["error_code"], "sensitive_content")
        self.assertIn("[oculto]", refused["trace"][0]["partial_response"])
        combined = json.dumps([refused, echoed])
        self.assertNotIn("secret", combined)
        self.assertNotIn("sk-or-v1-other", combined)
        self.assertEqual(self.usage_rows(), [("gen-example", 12, 4, 16, 2)])

    def test_embedded_provider_error_precedes_missing_choices(self):
        response = reply(choices=[], error={"code": 503, "message": "Upstream secret", "metadata": {"provider_name": "X"}})
        with patch("modelador.adapters.openrouter.request.urlopen", return_value=response) as send:
            result = design("Un requisito", self.client, mode="single")
        self.assertEqual(send.call_count, 1)
        self.assertEqual(result["error_code"], "provider_refusal")
        self.assertEqual(result["trace"][0]["usage"]["provider_error_code"], 503)
        self.assertNotIn("secret", json.dumps(result))
        self.assertEqual(len(self.usage_rows()), 1)

    def test_retry_after_preserves_attempts_and_deduplicates_generation(self):
        payload = {"id": "gen-example", "usage": {"prompt_tokens": 12},
                   "error": {"code": 429, "message": "Limit", "metadata": {"limit_source": "provider"}}}
        failure = HTTPError("url", 429, "rate limit", {"Retry-After": "3"},
                            io.BytesIO(json.dumps(payload).encode()))
        with (
            patch("modelador.adapters.openrouter.request.urlopen", side_effect=[failure, reply()]) as send,
            patch("modelador.adapters.openrouter.time.sleep") as sleep,
        ):
            _, usage = self.client.ask("system", "user", PROBE_SCHEMA)
        sleep.assert_called_once_with(3)
        self.assertEqual(send.call_count, 2)
        first, second = usage["http_attempts"]
        self.assertEqual((first["error_code"], first["limit_source"], first["retry_wait_seconds"]),
                         ("http_rate_limited", "provider", 3))
        self.assertEqual(second["http_status"], 200)
        self.assertEqual(self.usage_rows(), [("gen-example", 12, 4, 16, 2)])
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute("SELECT count FROM quota WHERE kind = 'llamadas'").fetchone(), (2,))

    def test_excess_retry_after_does_not_retry_early(self):
        date = format_datetime(datetime.now(timezone.utc) + timedelta(minutes=10), usegmt=True)
        failure = HTTPError("url", 429, "rate limit", {"Retry-After": date}, None)
        with (
            patch("modelador.adapters.openrouter.request.urlopen", side_effect=failure) as send,
            patch("modelador.adapters.openrouter.time.sleep") as sleep,
            self.assertRaises(OpenRouterError) as caught,
        ):
            self.client.ask("system", "user", PROBE_SCHEMA)
        send.assert_called_once()
        sleep.assert_not_called()
        self.assertGreater(caught.exception.usage["retry_after_seconds"], 60)
        self.assertEqual(caught.exception.usage["http_attempts"][0]["retry_skipped"], "wait_limit")

    def test_transport_timeout_has_specific_code_and_does_not_expose_details(self):
        with patch("modelador.adapters.openrouter.request.urlopen", side_effect=TimeoutError("private url")) as send:
            result = design("Un requisito", self.client, mode="single")
        send.assert_called_once()
        self.assertEqual(result["error_code"], "provider_timeout")
        self.assertNotIn("private url", json.dumps(result))

    def test_non_transient_http_error_is_not_retried(self):
        failure = HTTPError("url", 401, "unauthorized", {}, None)
        with patch("modelador.adapters.openrouter.request.urlopen", side_effect=failure) as send:
            result = design("Un requisito", self.client, mode="single")
        send.assert_called_once()
        self.assertEqual(result["error_code"], "http_error")
        self.assertEqual(result["trace"][0]["usage"]["http_status"], 401)

    def test_rate_limit_retries_are_bounded_and_each_attempt_is_reserved(self):
        def rate_limit(*_args, **_kwargs):
            raise HTTPError("url", 429, "rate limit", {}, None)

        with (
            patch("modelador.adapters.openrouter.request.urlopen", side_effect=rate_limit) as send,
            patch("modelador.adapters.openrouter.time.sleep") as sleep,
            self.assertRaises(OpenRouterError) as caught,
        ):
            self.client.ask("system", "user", PROBE_SCHEMA)
        self.assertEqual(send.call_count, 3)
        self.assertEqual([call.args[0] for call in sleep.call_args_list], [1, 2])
        self.assertEqual(caught.exception.code, "http_rate_limited")
        self.assertEqual([attempt["http_status"] for attempt in caught.exception.usage["http_attempts"]], [429] * 3)
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute("SELECT count FROM quota WHERE kind = 'llamadas'").fetchone(), (3,))

    def test_old_sqlite_ledger_is_upgraded_without_losing_rows(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("CREATE TABLE usage_ledger (ts TEXT, model TEXT, input_tokens INTEGER, output_tokens INTEGER)")
            db.execute("INSERT INTO usage_ledger VALUES ('fecha', 'modelo', 5, 6)")
        with patch("modelador.adapters.openrouter.request.urlopen", return_value=reply()):
            self.client.ask("system", "user", PROBE_SCHEMA)
        self.assertEqual(self.usage_rows(), [(None, 5, 6, None, None), ("gen-example", 12, 4, 16, 2)])

    def test_structural_limit_spends_only_the_first_reserved_call(self):
        attributes = [f"attr_{index}" for index in range(31)]
        answer = {"attributes": attributes, "functional_dependencies": [
            {"determinant": attributes[:1], "dependent": attributes[1:]},
        ], "entities": [], "relationships": [], "assumptions": []}
        with patch("modelador.adapters.openrouter.request.urlopen", return_value=reply(json.dumps(answer))) as send:
            result = design("Caso amplio", self.client, mode="multi")
        send.assert_called_once()
        self.assertEqual(result["error_code"], "case_attribute_limit")
        self.assertEqual(len(self.usage_rows()), 1)
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(dict(db.execute("SELECT kind, count FROM quota")), {"diseños": 1, "llamadas": 1})

    def test_multi_keeps_schema_rejections_in_trace(self):
        with patch("modelador.adapters.openrouter.request.urlopen", side_effect=lambda *_args, **_kwargs: reply()) as send:
            result = design("Un requisito", self.client, mode="multi")
        self.assertEqual(send.call_count, 3)
        self.assertEqual(result["error_code"], "schema_mismatch")
        self.assertEqual([item["status"] for item in result["trace"] if item["agent"] == "analyst"],
                         ["rejected", "rejected", "rejected"])

    def test_cli_probe_uses_one_http_attempt_and_reserves_only_calls(self):
        output, errors = io.StringIO(), io.StringIO()
        env = {"OPENROUTER_API_KEY": "secret", "OPENROUTER_MODEL": "example/model:free",
               "USAGE_LEDGER_PATH": self.path, "MAX_OUTPUT_TOKENS": "4096",
               "OPENROUTER_REASONING_EFFORT": "high"}
        failure = HTTPError("url", 429, "rate limit", {"Retry-After": "1"}, None)
        with (
            patch.dict(os.environ, env, clear=True),
            patch("modelador.adapters.openrouter.request.urlopen", side_effect=failure) as send,
            redirect_stdout(output), redirect_stderr(errors),
        ):
            code = main(["--provider", "openrouter", "probe", "--output", self.temp.name])
        self.assertEqual(code, 1)
        send.assert_called_once()
        request_payload = json.loads(send.call_args.args[0].data)
        self.assertEqual(request_payload["max_tokens"], 4096)
        self.assertEqual(request_payload["reasoning"], {"effort": "high"})
        self.assertTrue(request_payload["response_format"]["json_schema"]["strict"])
        result = json.loads(Path(json.loads(output.getvalue())["path"]).read_text(encoding="utf-8"))
        self.assertEqual(result["error_code"], "http_rate_limited")
        self.assertNotIn("secret", json.dumps(result))
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute("SELECT kind, count FROM quota").fetchall(), [("llamadas", 1)])

    def test_probe_accepts_exact_structured_reply(self):
        with patch("modelador.adapters.openrouter.request.urlopen", return_value=reply('{"status":"ok"}')) as send:
            result = probe_openrouter(self.client)
        send.assert_called_once()
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["output"], {"status": "ok"})
        self.assertEqual(result["trace"][0]["usage"]["generation_id"], "gen-example")


if __name__ == "__main__":
    unittest.main()
