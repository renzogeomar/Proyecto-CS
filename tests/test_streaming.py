import csv
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import BytesIO, StringIO
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError, URLError

import _bootstrap  # noqa: F401

from modelador.adapters.ollama import Ollama, OllamaError
from modelador.adapters.ollama_worker import main as worker_main
from modelador.agents import ANALYST_SCHEMA
from modelador.cli import main
from modelador.pipeline import design


class StreamingTests(unittest.TestCase):
    def test_streamed_json_and_options(self):
        script = """import json,sys,time
data=json.loads(sys.stdin.readline())
assert data['payload']['stream'] is True
assert data['endpoint'] == '/api/chat'
assert data['payload']['think'] is False
assert data['payload']['options']['num_ctx'] == 8192
assert data['payload']['format']['required']==['attributes','functional_dependencies','entities','relationships','assumptions']
print(json.dumps({'event':'headers'}),flush=True)
print(json.dumps({'event':'frame'}),flush=True)
print(json.dumps({'event':'chunk','thinking':'razón'}),flush=True)
print(json.dumps({'event':'chunk','content':'{"attributes":'}),flush=True)
print(json.dumps({'event':'chunk','content':'[],"functional_dependencies":[],"entities":[],"relationships":[],"assumptions":[]}'}),flush=True)
print(json.dumps({'event':'done','usage':{'eval_count':2,'load_duration':500000000,
    'prompt_eval_duration':125000000,'eval_duration':250000000,'done_reason':'stop'}}),flush=True)
"""
        events = []
        with patch.dict(os.environ, {}, clear=True):
            client = Ollama(timeout=2, progress=events.append, worker_command=[sys.executable, "-c", script])
        answer, usage = client.ask("system", "user", ANALYST_SCHEMA)
        self.assertEqual(answer, {key: [] for key in ANALYST_SCHEMA["required"]})
        self.assertEqual(usage["eval_count"], 2)
        self.assertEqual(usage["input_tokens"], 0)
        self.assertEqual(usage["output_tokens"], 2)
        self.assertEqual(usage["load_seconds"], 0.5)
        self.assertEqual(usage["prompt_eval_seconds"], 0.125)
        self.assertEqual(usage["generation_seconds"], 0.25)
        self.assertEqual(usage["done_reason"], "stop")
        self.assertEqual(usage["thinking_chars"], 5)
        self.assertEqual(usage["response_chars"], len(json.dumps(answer, separators=(",", ":"))))
        self.assertTrue(usage["thinking_with_think_disabled"])
        self.assertLessEqual(usage["headers_seconds"], usage["first_frame_seconds"])
        self.assertEqual(usage["first_chunk_seconds"], usage["first_thinking_seconds"])
        self.assertLessEqual(usage["first_thinking_seconds"], usage["first_response_seconds"])
        self.assertEqual((events[0]["thinking_chars"], events[0]["response_chars"]), (5, 0))
        self.assertEqual((events[1]["thinking_chars"], events[1]["response_chars"]), (5, len('{"attributes":')))

    def test_configured_generation_options_are_sent_and_recorded(self):
        script = """import json,sys
payload=json.loads(sys.stdin.readline())['payload']
assert payload['think'] is True
assert payload['options'] == {'num_ctx':4096,'temperature':0.25,'seed':7,'num_predict':512,'top_p':0.9}
print(json.dumps({'event':'error','detail':'prueba'}),flush=True)
"""
        with patch.dict(os.environ, {"OLLAMA_CONTEXT_LENGTH": "4096", "OLLAMA_TEMPERATURE": "0.25",
                                     "OLLAMA_SEED": "7", "OLLAMA_NUM_PREDICT": "512",
                                     "OLLAMA_TOP_P": "0.9", "OLLAMA_THINK": "true"}):
            client = Ollama(timeout=2, worker_command=[sys.executable, "-c", script])
        result = design("Un requisito", client, mode="single")
        self.assertIn("prueba", result["error"])
        self.assertEqual(result["ollama_options"], {
            "num_ctx": 4096, "temperature": 0.25, "seed": 7, "num_predict": 512,
            "top_p": 0.9, "think": True, "timeout_seconds": 2,
        })

    def test_deepseek_prefill_requests_same_schema_via_generate(self):
        worker = """import json,sys
data = json.loads(sys.stdin.readline())
payload = data['payload']
assert data['endpoint'] == '/api/generate'
assert payload['raw'] is True and payload['think'] is False
assert 'messages' not in payload
assert payload['prompt'] == '<｜User｜>system\\n\\nuser<｜Assistant｜><think>\\n\\n</think>\\n\\n'
assert payload['format']['required'] == ['attributes', 'functional_dependencies', 'entities', 'relationships', 'assumptions']
print(json.dumps({'event':'chunk','content':json.dumps({key:[] for key in payload['format']['required']})}),flush=True)
print(json.dumps({'event':'done','usage':{}}),flush=True)
"""
        with patch.dict(os.environ, {"OLLAMA_DEEPSEEK_PROFILE": "raw-prefill"}, clear=True):
            client = Ollama(model="deepseek-r1:8b", timeout=2, worker_command=[sys.executable, "-c", worker])
            with self.assertRaisesRegex(ValueError, "requiere deepseek-r1:8b"):
                Ollama(model="qwen3.5:4b")
        answer, _ = client.ask("system", "user", ANALYST_SCHEMA)
        self.assertEqual(answer, {key: [] for key in ANALYST_SCHEMA["required"]})
        self.assertEqual(client.ollama_options["deepseek_profile"], "raw-prefill")

    def test_deadline_preserves_partial_response(self):
        script = """import json,sys,time
sys.stdin.readline()
print(json.dumps({'event':'chunk','thinking':'paso previo'}),flush=True)
print(json.dumps({'event':'chunk','content':'{"unfinished":'}),flush=True)
time.sleep(5)
"""
        client = Ollama(timeout=0.3, worker_command=[sys.executable, "-c", script])
        with self.assertRaises(OllamaError) as caught:
            client.ask("system", "user")
        self.assertIn("límite", str(caught.exception))
        self.assertEqual(caught.exception.code, "ollama_timeout")
        self.assertEqual(caught.exception.partial, '{"unfinished":')
        self.assertEqual(caught.exception.partial_thinking, "paso previo")
        self.assertEqual(caught.exception.usage["thinking_chars"], 11)
        self.assertNotIn("eval_duration", caught.exception.usage)

    def test_invalid_final_json_keeps_partial_text_and_done_metrics(self):
        script = """import json,sys
sys.stdin.readline()
print(json.dumps({'event':'chunk','thinking':'razón','content':'{"unfinished":'}),flush=True)
print(json.dumps({'event':'done','usage':{'done_reason':'length','eval_count':5}}),flush=True)
"""
        client = Ollama(timeout=2, worker_command=[sys.executable, "-c", script])
        result = design("Un requisito", client, mode="single")
        self.assertEqual(result["status"], "error")
        entry = result["trace"][0]
        self.assertIn("JSON válido", entry["error"])
        self.assertEqual(entry["partial_response"], '{"unfinished":')
        self.assertEqual(entry["partial_thinking"], "razón")
        self.assertEqual(entry["usage"]["done_reason"], "length")
        self.assertEqual(entry["usage"]["output_tokens"], 5)

    def test_reasoning_only_completion_reports_the_server_finish_reason(self):
        script = """import json,sys
sys.stdin.readline()
print(json.dumps({'event':'chunk','thinking':'paso previo'}),flush=True)
print(json.dumps({'event':'done','usage':{'done_reason':'length','eval_count':5}}),flush=True)
"""
        client = Ollama(timeout=2, worker_command=[sys.executable, "-c", script])
        result = design("Un requisito", client, mode="single")
        entry = result["trace"][0]
        self.assertEqual(result["status"], "error")
        self.assertIn("sin respuesta JSON (motivo: length)", entry["error"])
        self.assertEqual(entry["partial_thinking"], "paso previo")
        self.assertNotIn("partial_response", entry)
        self.assertEqual(entry["usage"]["output_tokens"], 5)

    def test_worker_forwards_both_channels_and_final_telemetry(self):
        frames = [
            {"message": {"thinking": "paso", "content": ""}, "done": False},
            {"message": {"content": "{}"}, "done": True, "done_reason": "stop", "eval_count": 4},
        ]
        body = BytesIO("".join(json.dumps(frame) + "\n" for frame in frames).encode())
        config = StringIO(json.dumps({"url": "http://ollama", "timeout": 2, "payload": {}}))
        output = StringIO()
        with patch("sys.stdin", config), patch("modelador.adapters.ollama_worker.request.urlopen", return_value=body), redirect_stdout(output):
            self.assertEqual(worker_main(), 0)
        events = [json.loads(line) for line in output.getvalue().splitlines()]
        self.assertEqual(events, [
            {"event": "headers"}, {"event": "frame"},
            {"event": "chunk", "thinking": "paso", "content": ""},
            {"event": "chunk", "thinking": "", "content": "{}"},
            {"event": "done", "usage": {"done_reason": "stop", "eval_count": 4}},
        ])

    def test_worker_preserves_http_error_body(self):
        body = BytesIO(b'{"error":"model requires more system memory"}')
        failure = HTTPError("http://ollama/api/chat", 500, "Server Error", {}, body)
        config = StringIO(json.dumps({"url": "http://ollama", "timeout": 2, "payload": {}}))
        output = StringIO()
        with patch("sys.stdin", config), patch("modelador.adapters.ollama_worker.request.urlopen", side_effect=failure), redirect_stdout(output):
            self.assertEqual(worker_main(), 1)
        self.assertEqual(json.loads(output.getvalue()), {
            "event": "error", "detail": "HTTP 500: model requires more system memory", "http_status": 500,
        })

    def test_worker_timeout_keeps_its_code_instead_of_a_json_error(self):
        config = StringIO(json.dumps({"url": "http://ollama", "timeout": 2, "payload": {}}))
        output = StringIO()
        with (
            patch("sys.stdin", config),
            patch("modelador.adapters.ollama_worker.request.urlopen", side_effect=URLError(TimeoutError("timed out"))),
            redirect_stdout(output),
        ):
            self.assertEqual(worker_main(), 1)
        event = json.loads(output.getvalue())
        self.assertEqual(event["error_code"], "ollama_timeout")
        script = f"import sys; sys.stdin.readline(); print({output.getvalue().strip()!r})"
        client = Ollama(timeout=2, worker_command=[sys.executable, "-c", script])
        result = design("Un requisito", client, mode="single")
        self.assertEqual(result["error_code"], "ollama_timeout")
        self.assertEqual(len(result["trace"]), 1)

    def test_generate_worker_keeps_thinking_and_response_separate(self):
        frame = {"thinking": "previo", "response": "{}", "done": True, "done_reason": "stop"}
        body = BytesIO(json.dumps(frame).encode() + b"\n")
        config = StringIO(json.dumps({
            "url": "http://ollama", "endpoint": "/api/generate", "timeout": 2, "payload": {},
        }))
        output = StringIO()
        with (
            patch("sys.stdin", config),
            patch("modelador.adapters.ollama_worker.request.urlopen", return_value=body) as send,
            redirect_stdout(output),
        ):
            self.assertEqual(worker_main(), 0)
        self.assertEqual(send.call_args.args[0].full_url, "http://ollama/api/generate")
        events = [json.loads(line) for line in output.getvalue().splitlines()]
        self.assertEqual(events[2], {"event": "chunk", "thinking": "previo", "content": "{}"})

    def test_benchmark_diagnoses_one_case_and_mode(self):
        worker = """import json,sys
sys.stdin.readline()
print(json.dumps({'event':'chunk','thinking':'razón'}),flush=True)
print(json.dumps({'event':'error','detail':'cancelado por Ollama'}),flush=True)
"""
        client = Ollama(timeout=2, worker_command=[sys.executable, "-c", worker])
        reference = Path(__file__).resolve().parents[1] / "experiments" / "cases" / "reference.json"
        output, errors = StringIO(), StringIO()
        with tempfile.TemporaryDirectory() as directory:
            with patch("modelador.cli.Ollama", return_value=client), redirect_stdout(output), redirect_stderr(errors):
                code = main(["benchmark", str(reference), "--case", "matricula_universitaria",
                             "--mode", "single", "--output", directory])
            self.assertEqual(code, 0)
            info = json.loads(output.getvalue())
            self.assertEqual((info["cases"], info["runs"]), (1, 1))
            summary = Path(info["summary"])
            with summary.open(encoding="utf-8", newline="") as handle:
                row, = list(csv.DictReader(handle))
            self.assertEqual((row["case_id"], row["mode"], row["thinking_chars"]),
                             ("matricula_universitaria", "single", "5"))
            self.assertIn("cancelado por Ollama", row["error"])
            self.assertEqual(row["load_seconds"], "")
            self.assertIn("razonamiento: 5 caracteres · respuesta: 0 caracteres", errors.getvalue())

    def test_pipeline_passes_each_agent_schema_to_worker(self):
        script = """import json,sys
data=json.loads(sys.stdin.readline())
required=set(data['payload']['format']['required'])
if 'entities' in required:
    answer={'attributes':['student_id','student_name'],'functional_dependencies':[{'determinant':['student_id'],'dependent':['student_name']}],'entities':[],'relationships':[],'assumptions':[]}
elif 'columns' in required:
    assert set(data['payload']['format']['properties']['columns']['required'])=={'student_id','student_name'}
    assert data['payload']['format']['properties']['columns']['additionalProperties'] is False
    answer={'columns':{name:{'type':'TEXT','nullable':False,'description':name} for name in ('student_id','student_name')}}
elif 'column_types' in required:
    assert set(data['payload']['format']['properties']['column_types']['required'])=={'student_id','student_name'}
    assert data['payload']['format']['properties']['column_types']['additionalProperties'] is False
    answer={'column_types':{'student_id':'TEXT','student_name':'TEXT'},'notes':[]}
else:
    raise SystemExit(2)
print(json.dumps({'event':'chunk','content':json.dumps(answer)}),flush=True)
print(json.dumps({'event':'done','usage':{'eval_count':1}}),flush=True)
"""
        client = Ollama(timeout=2, worker_command=[sys.executable, "-c", script])
        result = design("student_id determina student_name", client)
        self.assertEqual(result["status"], "ok", result.get("error"))
        self.assertEqual([item["agent"] for item in result["trace"]], ["analyst", "dictionary", "coder"])

    def test_cancelled_design_has_no_traceback_and_keeps_trace(self):
        class InterruptingClient:
            model = "fake"

            def ask(self, system, user, schema=None):
                raise KeyboardInterrupt()

        result = design("Un requisito", InterruptingClient())
        self.assertEqual(result["status"], "cancelled")
        self.assertEqual(result["trace"][0]["status"], "cancelled")
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "requirements.txt"
            source.write_text("Un requisito", encoding="utf-8")
            output = StringIO()
            errors = StringIO()
            with patch("modelador.cli.Ollama", return_value=InterruptingClient()), redirect_stdout(output), redirect_stderr(errors):
                code = main(["design", str(source), "--output", directory])
            self.assertEqual(code, 130)
            self.assertNotIn("Traceback", errors.getvalue())
            saved = next(Path(directory).glob("design_*.json"))
            self.assertEqual(json.loads(saved.read_text(encoding="utf-8"))["status"], "cancelled")


if __name__ == "__main__":
    unittest.main()
