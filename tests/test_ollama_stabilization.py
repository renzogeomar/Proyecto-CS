import json
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import _bootstrap  # noqa: F401
from test_ollama_recovery import ANSWER, client_for, response

from modelador.adapters.ollama import Ollama
from modelador.adapters.ollama_structure import AttributeStream
from modelador.agents import ANALYST_SCHEMA
from modelador.pipeline import design

FIXTURE = Path(__file__).parent / "fixtures" / "restaurante_ollama_repeticion.json"
REPLAY = """
import json, sys, time
payload = json.loads(sys.stdin.readline())["payload"]
text = json.loads(sys.argv[1])
schema = payload["format"]["properties"]["attributes"]
assert "uniqueItems" not in schema
assert schema.get("maxItems") == (64 if sys.argv[2] == "1" else None)
for idx in range(0, len(text), 17):
    print(json.dumps({"event": "chunk", "content": text[idx:idx+17]}), flush=True)
time.sleep(5)
"""


class OllamaStabilizationTests(unittest.TestCase):
    def replay(self, source, env=None):
        with patch.dict(os.environ, env or {}, clear=True):
            arguments = [sys.executable, "-c", REPLAY, json.dumps(source), str(int(os.getenv("OLLAMA_SEND_ARRAY_LIMITS", "1")))]
            return Ollama(timeout=2, worker_command=arguments)

    def test_historical_counts_and_early_termination_without_server_finish_metrics(self):
        record = json.loads(FIXTURE.read_text())
        self.assertEqual(record["id"], "0430f976-6ad1-422c-8582-663d5eaba6c9")
        for historical, counts, guard_counts, code in zip(
            record["attempts"], ((495, 8, 487), (336, 325, 11)), ((12, 8, 4), (65, 65, 0)),
            ("ollama_degenerate_output", "ollama_array_limit"), strict=True,
        ):
            with self.subTest(attempt=historical["attempt"]):
                source = historical["partial_response"]
                scanner = AttributeStream(1000)
                with patch("modelador.adapters.ollama_structure.REPEAT_THRESHOLD", 1000):
                    self.assertIsNone(scanner.feed(source))
                self.assertEqual(tuple(scanner.counts.values()), counts)
                self.assertEqual(historical["usage"]["done_reason"], "length")
                self.assertEqual(historical["usage"]["eval_count"], 4096)
                self.assertEqual(historical["usage"]["thinking_chars"], 0)
                result = design("Requisitos del restaurante", self.replay(source), mode="multi", recover_ollama_json=False)
                attempt, = result["trace"]
                self.assertEqual(result["error_code"], code)
                self.assertEqual(tuple(attempt["usage"]["attribute_stream"].values()), guard_counts)
                self.assertEqual(attempt["usage"]["stop_source"], "stream_guard")
                self.assertNotIn("done_reason", attempt["usage"])
                self.assertNotIn("eval_count", attempt["usage"])
                self.assertTrue(source.startswith(attempt["partial_response"]))
                self.assertLess(len(attempt["partial_response"]), len(source))
                self.assertEqual(result["ollama_budget_usage"]["charged_output_tokens"], 4096)
                self.assertEqual(result["ollama_budget_usage"]["attempts_without_token_report"], 1)

    def test_incremental_scan_ignores_nested_arrays_and_handles_escaped_names(self):
        scanner = AttributeStream(64)
        chunks = ('{"entities":[{"attributes":["z","z","z","z","z"]}], "attr', 'ibutes":["a',
                  '","\\u0061","a","a","a"]}')
        self.assertIsNone(scanner.feed(chunks[0]))
        self.assertIsNone(scanner.feed(chunks[1]))
        self.assertEqual(scanner.feed(chunks[2]), "ollama_degenerate_output")
        self.assertEqual(scanner.counts, {"items": 5, "unique": 1, "duplicates": 4})

    def test_strict_duplicates_and_array_limit_even_when_guard_and_provider_limits_are_off(self):
        env = {"OLLAMA_STREAM_GUARD": "0", "OLLAMA_SEND_ARRAY_LIMITS": "0", "OLLAMA_JSON_RETRIES": "0"}
        for attributes, code in ((["entry_id", "label", "label"], "attributes_duplicate"),
                                 ([f"field_{i}" for i in range(65)], "ollama_array_limit")):
            with self.subTest(code=code):
                output = {**ANSWER, "attributes": attributes}
                result = design("Identificador y etiqueta", client_for(response(json.dumps(output)), env=env), mode="single")
                self.assertEqual(result["error_code"], code)
                attempt, = result["trace"]
                self.assertEqual(json.loads(attempt["partial_response"]), output)
                self.assertEqual(attempt["usage"]["done_reason"], "stop")
                self.assertNotIn("artifact", result)

    def test_entity_cannot_introduce_attributes_outside_the_declared_universe(self):
        analysis = dict.fromkeys(ANALYST_SCHEMA["required"], []) | {
            "attributes": ANSWER["attributes"],
            "functional_dependencies": ANSWER["functional_dependencies"],
            "entities": [{"name": "entries", "attributes": ["entry_id", "emotiva"]}],
        }
        client = client_for(response(json.dumps(analysis)))
        result = design("Identificador y etiqueta", client, mode="multi", retries=0)
        self.assertEqual(result["error_code"], "attributes_outside_universe")
        self.assertEqual(result["trace"][0]["output"], analysis)
        self.assertFalse(result["trace"][-1]["will_retry"])

    def test_guard_recovery_requests_one_new_complete_answer(self):
        truncated = '{"attributes":["a","a","a","a","a",'
        script = """
import json, sys
payload = json.loads(sys.stdin.readline())["payload"]
user = payload["messages"][-1]["content"]
before, after = json.loads(sys.argv[1])
if "Usa JSON compacto" in user:
    assert "Incluye cada atributo una sola vez" in user and before not in user
    text = after
else:
    text = before
print(json.dumps({"event": "chunk", "content": text}))
print(json.dumps({"event": "done", "usage": {"eval_count": 8, "done_reason": "stop"}}))
"""
        for recovered in (True, False):
            with self.subTest(recovered=recovered), patch.dict(os.environ, {}, clear=True):
                second = json.dumps(ANSWER) if recovered else truncated
                client = Ollama(timeout=2, worker_command=[sys.executable, "-c", script, json.dumps([truncated, second])])
                result = design("Identificador y etiqueta", client, mode="single")
                first, retry = result["trace"]
                self.assertEqual(retry["retry_of"], "ollama_degenerate_output")
                self.assertTrue(first["retry_scheduled"])
                self.assertEqual((first["partial_response"], result["ollama_budget_usage"]["calls"]), (truncated, 2))
                self.assertEqual(result["status"], "ok" if recovered else "error")
                if recovered:
                    self.assertTrue(result["artifact"]["audit"]["valid_3nf"])

    def test_valid_json_at_the_exact_output_boundary_and_new_design_budget(self):
        env = {"OLLAMA_NUM_PREDICT": "64", "OLLAMA_MAX_DESIGN_CALLS": "1", "OLLAMA_MAX_DESIGN_OUTPUT_TOKENS": "64"}
        client = client_for(response(json.dumps(ANSWER), finish="length", output=64, cap=64), env=env)
        for _ in range(2):
            result = design("Identificador y etiqueta", client, mode="single")
            self.assertEqual(result["status"], "ok")
            self.assertEqual(result["ollama_budget_usage"], {
                "calls": 1, "charged_output_tokens": 64, "attempts_without_token_report": 0,
            })

    def test_global_call_and_token_limits_block_recovery_before_a_second_send(self):
        for env, code, cap in (
            ({"OLLAMA_MAX_DESIGN_CALLS": "1", "OLLAMA_SINGLE_NUM_PREDICT": "64"}, "ollama_design_call_limit", 64),
            ({"OLLAMA_MAX_DESIGN_OUTPUT_TOKENS": "32"}, "ollama_design_token_limit", 32),
        ):
            with self.subTest(code=code):
                client = client_for(response('{"attributes":', finish="length", output=cap, cap=cap), env=env)
                result = design("Identificador y etiqueta", client, mode="single")
                self.assertEqual(result["error_code"], code)
                first, skipped = result["trace"]
                self.assertEqual(first["error_code"], "ollama_output_limit")
                self.assertEqual(skipped["status"], "skipped")
                self.assertEqual(result["ollama_budget_usage"]["calls"], 1)

    def test_deadline_and_cancellation_preserve_received_fragments(self):
        script = """
import json, sys, time
sys.stdin.readline()
print(json.dumps({"event": "chunk", "content": '{"attributes":['}), flush=True)
time.sleep(5)
"""
        for cancel in (False, True):
            with self.subTest(cancel=cancel), patch.dict(os.environ, {"OLLAMA_MAX_DESIGN_SECONDS": "1"}, clear=True):
                client = Ollama(timeout=5, worker_command=[sys.executable, "-c", script])
                cancel_requested = False

                def progress(event):
                    nonlocal cancel_requested
                    if event["event"] == "waiting" and event["response_chars"]:
                        cancel_requested = cancel

                result = design("Identificador", client, mode="single", progress=progress,
                                should_cancel=lambda: cancel_requested)
                self.assertEqual(result["status"], "cancelled" if cancel else "error")
                attempt, = result["trace"]
                self.assertEqual(attempt["partial_response"], '{"attributes":[')
                if cancel:
                    self.assertEqual(attempt["usage"]["stop_source"], "client_cancelled")
                else:
                    self.assertEqual(result["error_code"], "ollama_design_time_limit")
                    self.assertEqual(attempt["usage"]["stop_source"], "design_deadline")
