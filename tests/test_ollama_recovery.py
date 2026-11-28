import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import _bootstrap  # noqa: F401

from modelador.adapters.ollama import Ollama, OllamaError
from modelador.evaluation import run_benchmark
from modelador.pipeline import design
from modelador.presentation import present_design

FIXTURE = Path(__file__).parent / "fixtures/restaurante_ollama_truncado.json"
SCHEMA = {"type": "object", "properties": {"answer": {"type": "integer"}},
          "required": ["answer"], "additionalProperties": False}
ANSWER = {
    "attributes": ["entry_id", "label"],
    "functional_dependencies": [{"determinant": ["entry_id"], "dependent": ["label"]}],
    "tables": [{"name": "entries", "columns": ["entry_id", "label"], "primary_key": ["entry_id"]}],
    "dictionary": [{"name": name, "type": "TEXT", "nullable": False, "description": name} for name in ("entry_id", "label")],
    "assumptions": [],
}
WORKER = """
import json, sys
payload = json.loads(sys.stdin.readline())["payload"]
first, second = json.loads(sys.argv[1])
user = payload["messages"][-1]["content"]
if "Usa JSON compacto" in user:
    assert second is not None
    assert not first["content"] or first["content"] not in user, "el fragmento fallido no debe reenviarse"
    selected = second
else:
    selected = first
if selected.get("cap") is not None:
    assert payload["options"].get("num_predict") == selected["cap"]
if "server_error" in selected:
    print(json.dumps({"event": "error", "detail": selected["server_error"], "http_status": 400}))
else:
    print(json.dumps({"event": "chunk", "content": selected["content"], "thinking": selected.get("thinking", "")}))
    print(json.dumps({"event": "done", "usage": selected["usage"]}))
"""


def response(content, *, finish="stop", prompt=12, output=8, cap=None):
    return {"content": content, "usage": {"done_reason": finish, "eval_count": output, "prompt_eval_count": prompt,
                                          "total_duration": 10000000}, "cap": cap}


def client_for(first, second=None, *, env=None):
    with patch.dict(os.environ, env or {}, clear=True):
        return Ollama(timeout=2, worker_command=[sys.executable, "-c", WORKER, json.dumps([first, second])])


class OllamaRecoveryTests(unittest.TestCase):
    def test_classifies_syntax_eof_budget_context_and_strict_schema(self):
        cases = [
            (response('{"answer": x}'), "ollama_json_invalid"),
            (response('{"answer": '), "ollama_json_incomplete"),
            (response('{"answer": ', finish="length"), "ollama_length_limit"),
            (response('{"answer": ', finish="context_length"), "ollama_context_limit"),
            ({"server_error": "HTTP 400: the input length exceeds the context length"}, "ollama_context_limit"),
            (response('{"answer":NaN}'), "ollama_json_invalid"),
            (response('{"answer":1,"answer":2}'), "ollama_json_invalid"),
            (response('{"answer":1,"extra":2}'), "ollama_schema_mismatch"),
            (response('{"answer":"1"}'), "ollama_schema_mismatch"),
            (response('{}'), "ollama_schema_mismatch"),
            (response(''), "ollama_content_empty"),
        ]
        for event, code in cases:
            with self.subTest(code=code, event=event), self.assertRaises(OllamaError) as caught:
                client_for(event).ask("system", "user", SCHEMA)
            error = caught.exception
            self.assertEqual(error.code, code)
            self.assertEqual(error.partial, event.get("content", ""))

    def test_complex_restaurant_replays_exact_end_and_preserves_evidence(self):
        evidence = json.loads(FIXTURE.read_text(encoding="utf-8"))
        json_text, usage = evidence["partial_response"], evidence["usage"]
        with self.assertRaises(json.JSONDecodeError) as parser:
            json.loads(json_text)
        self.assertEqual((parser.exception.pos, len(json_text)), (4766, 4766))
        attributes, _ = json.JSONDecoder().raw_decode(json_text.split('"attributes":', 1)[1].lstrip())
        self.assertEqual(len(attributes), 39)
        env = {"OLLAMA_CONTEXT_LENGTH": "4096", "OLLAMA_NUM_PREDICT": "1536", "OLLAMA_JSON_RETRIES": "0"}
        client = client_for({"content": json_text, "usage": usage, "cap": 1536}, env=env)
        failed = design(evidence["requirements"], client, mode="single")
        self.assertEqual(failed["error_code"], "ollama_output_limit")
        attempt, = failed["trace"]
        self.assertEqual(attempt["partial_response"], json_text)
        self.assertEqual(attempt["usage"]["observed_prompt_and_output_tokens"], 2110)
        self.assertFalse(attempt["usage"]["observed_context_budget_reached"])
        self.assertEqual(attempt["usage"]["response_json_error"]["position"], 4766)
        self.assertEqual(attempt["usage"]["output_tokens"], 1536)
        self.assertNotIn("artifact", failed)
        recommendation, = present_design(failed)["requirements_review"]["warnings"]
        self.assertIn("multiagente", recommendation)
        self.assertIn("30 atributos", recommendation)

    def test_recovery_uses_same_schema_once_after_malformed_json(self):
        bad = response('{"attributes": x}')
        good = response(json.dumps(ANSWER, ensure_ascii=False))
        events = []
        client = client_for(bad, good)
        result = design("Identificador y etiqueta", client, mode="single", progress=events.append)
        self.assertEqual(result["status"], "ok", result.get("error"))
        first, second = result["trace"]
        self.assertEqual((first["attempt"], second["attempt"]), (1, 2))
        self.assertTrue(first["retry_scheduled"])
        self.assertEqual((first["error_code"], second["retry_of"]), ("ollama_json_invalid", "ollama_json_invalid"))
        self.assertEqual(first["partial_response"], bad["content"])
        self.assertEqual(first["ollama_options"], second["ollama_options"])
        self.assertEqual(second["output"], ANSWER)
        self.assertTrue(all(attempt["seconds"] >= 0 for attempt in (first, second)))
        self.assertTrue(any(event["event"] == "retrying" for event in events))

    def test_retry_budget_is_capped_by_context_and_does_not_change_initial_request(self):
        for context, retry_budget in ((4096, 3394), (8192, 4096)):
            with self.subTest(context=context):
                bad = response('{"attributes": [', finish="length", prompt=574, output=1536, cap=1536)
                still_bad = response('{"attributes": x}', cap=retry_budget)
                client = client_for(bad, still_bad, env={
                    "OLLAMA_CONTEXT_LENGTH": str(context), "OLLAMA_NUM_PREDICT": "1536", "OLLAMA_RETRY_NUM_PREDICT": "4096",
                })
                result = design("Requisito", client, mode="single")
                self.assertEqual(result["error_code"], "ollama_json_invalid")
                first, second = result["trace"]
                self.assertEqual((first["error_code"], second["error_code"]), ("ollama_output_limit", "ollama_json_invalid"))
                self.assertEqual((first["ollama_options"]["num_predict"], second["ollama_options"]["num_predict"]),
                                 (1536, retry_budget))
                self.assertEqual(client.ollama_options["num_predict"], 1536)
                self.assertNotIn("artifact", result)

    def test_no_retry_for_explicit_or_unattributed_context_pressure(self):
        events = [
            (response('{"attributes": [', finish="context_length"), "ollama_context_limit"),
            (response('{"attributes": [', finish="length", prompt=4000, output=96), "ollama_length_limit"),
        ]
        for event, code in events:
            with self.subTest(code=code):
                client = client_for(event, env={"OLLAMA_CONTEXT_LENGTH": "4096"})
                result = design("Requisito", client, mode="single")
                self.assertEqual(result["error_code"], code)
                self.assertEqual(len(result["trace"]), 1)

    def test_cancellation_between_attempts_preserves_the_first_error(self):
        client = client_for(response('{"attributes": x}'), response(json.dumps(ANSWER)))
        cancelled = False

        def progress(event):
            nonlocal cancelled
            if event["event"] == "retrying":
                cancelled = True

        result = design("Requisito", client, mode="single", progress=progress, should_cancel=lambda: cancelled)
        self.assertEqual(result["status"], "cancelled")
        attempt, = result["trace"]
        self.assertEqual(attempt["error_code"], "ollama_json_invalid")
        self.assertEqual(attempt["partial_response"], '{"attributes": x}')

    def test_each_multi_agent_has_its_own_single_recovery(self):
        script = """
import json, sys
payload = json.loads(sys.stdin.readline())["payload"]
required = payload["format"]["required"]
columns = ("entry_id", "label")
if "Usa JSON compacto" not in payload["messages"][-1]["content"]:
    content = "{malformed"
elif "entities" in required:
    content = json.dumps({
        "attributes": columns,
        "functional_dependencies": [{"determinant": ["entry_id"], "dependent": ["label"]}],
        "entities": [], "relationships": [], "assumptions": [],
    })
elif "columns" in required:
    content = json.dumps({"columns": {
        name: {"type": "TEXT", "nullable": False, "description": name} for name in columns
    }})
else:
    content = json.dumps({"column_types": dict.fromkeys(columns, "TEXT"), "notes": []})
print(json.dumps({"event": "chunk", "content": content}))
print(json.dumps({"event": "done", "usage": {"done_reason": "stop", "eval_count": 8}}))
"""
        transparent_env = {"OLLAMA_JSON_RETRIES": "1"}
        with patch.dict(os.environ, transparent_env, clear=True):
            client = Ollama(timeout=2, worker_command=[sys.executable, "-c", script])
        result = design("Identificador y etiqueta", client, mode="multi")
        self.assertEqual(result["status"], "ok", result.get("error"))
        for role in ("analyst", "dictionary", "coder"):
            first, second = [attempt for attempt in result["trace"] if attempt["agent"] == role]
            self.assertEqual((first["attempt"], second["attempt"]), (1, 2))
            self.assertEqual(second["retry_of"], "ollama_json_invalid")

    def test_benchmark_uses_original_attempt_without_interactive_recovery(self):
        client = client_for(response('{"attributes": x}'), response(json.dumps(ANSWER)))
        case = {"id": "fixture", "requirements": "Identificador y etiqueta", "expected": ANSWER}
        with tempfile.TemporaryDirectory() as output:
            rows, directory = run_benchmark([case], output, client, modes=("single",))
            self.assertFalse(rows[0]["success"])
            record = json.loads((directory / "fixture_single.json").read_text(encoding="utf-8"))
        attempt, = record["run"]["trace"]
        self.assertEqual(attempt["error_code"], "ollama_json_invalid")
