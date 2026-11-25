"""Integración: PostgreSQL real, HTTP simulado, procesos Python independientes."""
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from uuid import uuid4

import _bootstrap  # noqa: F401

ROOT = Path(__file__).resolve().parents[1]
WORKER = r'''
import io, json, os, sys
from unittest.mock import patch
from urllib.error import HTTPError
from modelador.adapters.openrouter import OpenRouter
from modelador.pipeline import design

sys.stdin.readline()  # permite liberar dos procesos a la vez
client = OpenRouter.from_env()
attrs = ["student_id", "student_name"]
fds = [{"determinant": ["student_id"], "dependent": ["student_name"]}]
analysis = {"attributes": attrs, "functional_dependencies": fds,
            "entities": [{"name": "students", "attributes": attrs}], "assumptions": []}
single = {"attributes": attrs, "functional_dependencies": fds, "assumptions": [],
          "tables": [{"name": "students", "columns": attrs, "primary_key": ["student_id"]}],
          "dictionary": [{"name": a, "type": "TEXT", "nullable": False, "description": a} for a in attrs]}

def response(req, timeout):
    if os.environ.get("MOCK_HTTP_429") == "1":
        raise HTTPError("mock", 429, "rate limit", {}, None)
    payload = json.loads(req.data)
    fields = payload["response_format"]["json_schema"]["schema"]["properties"]
    answer = single if "tables" in fields else analysis
    return io.BytesIO(json.dumps({"choices": [{"message": {"content": json.dumps(answer)}}],
        "model": "example/model:free", "usage": {"prompt_tokens": 12, "completion_tokens": 4}}).encode())

with patch("modelador.adapters.openrouter.request.urlopen", side_effect=response) as http:
    with patch("modelador.adapters.openrouter.time.sleep"):
        result = design("Cada estudiante tiene identificador y nombre.", client, os.environ["TEST_MODE"])
print(json.dumps({"status": result["status"], "error": result.get("error"), "http_calls": http.call_count}))
'''


@unittest.skipUnless(os.getenv("TEST_QUOTA_DATABASE_URL"), "Configura TEST_QUOTA_DATABASE_URL")
class PostgresQuotaTests(unittest.TestCase):
    def setUp(self):
        import psycopg
        from psycopg import sql
        from psycopg.conninfo import make_conninfo

        self.psycopg = psycopg
        self.base = os.environ["TEST_QUOTA_DATABASE_URL"]
        self.schema = "quota_test_" + uuid4().hex
        with psycopg.connect(self.base) as db:
            db.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(self.schema)))
        self.addCleanup(self.drop_schema)
        self.dsn = make_conninfo(self.base, options="-csearch_path=" + self.schema)
        with psycopg.connect(self.dsn) as db:
            db.execute((ROOT / "migrations" / "002_usage_ledger.sql").read_text())

    def drop_schema(self):
        from psycopg import sql
        with self.psycopg.connect(self.base) as db:
            db.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(self.schema)))

    def snapshot(self):
        with self.psycopg.connect(self.dsn) as db:
            counts = dict(db.execute("SELECT kind, count FROM quota").fetchall())
            tokens = db.execute("SELECT input_tokens, output_tokens FROM usage_ledger").fetchall()
        return counts, tokens

    def workers(self, n=1, mode="single", runs=10, calls=40, per_run=12, retry=False):
        env = dict(os.environ, DATABASE_URL=self.dsn, PYTHONPATH=str(ROOT / "src"),
                   OPENROUTER_API_KEY="mock-not-a-real-key", OPENROUTER_MODEL="example/model:free",
                   MAX_RUNS_PER_DAY=str(runs), MAX_CALLS_PER_DAY=str(calls), MAX_CALLS_PER_RUN=str(per_run),
                   MAX_REQUIREMENTS_CHARS="6000", MAX_OUTPUT_TOKENS="2000", TEST_MODE=mode,
                   MOCK_HTTP_429="1" if retry else "0")
        processes = [subprocess.Popen([sys.executable, "-c", WORKER], env=env, stdin=subprocess.PIPE,
                     stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, cwd=ROOT) for _ in range(n)]
        try:
            for p in processes:
                p.stdin.write("go\n")
                p.stdin.flush()
            out = []
            for p in processes:
                stdout, stderr = p.communicate(timeout=30)
                self.assertEqual(p.returncode, 0, stderr)
                out.append(json.loads(stdout))
            return out
        finally:
            for p in processes:
                if p.poll() is None:
                    p.kill()
                    p.communicate()

    def test_restart(self):
        self.assertEqual(self.workers(runs=1)[0]["status"], "ok")
        before = self.snapshot()
        self.assertEqual(before, ({"diseños": 1, "llamadas": 1}, [(12, 4)]))
        restarted = self.workers(runs=1)[0]
        self.assertEqual(restarted["status"], "error")
        self.assertIn("límite diario de diseños", restarted["error"])
        self.assertEqual(restarted["http_calls"], 0)
        self.assertEqual(self.snapshot(), before)
        print("\nReinicio: contadores y tokens conservados", before)

    def test_concurrent_designs(self):
        results = self.workers(n=2, runs=1)
        self.assertEqual(sorted(r["status"] for r in results), ["error", "ok"])
        self.assertEqual(sum(r["http_calls"] for r in results), 1)
        self.assertIn("límite diario de diseños", next(r["error"] for r in results if r["status"] == "error"))
        self.assertEqual(self.snapshot()[0], {"diseños": 1, "llamadas": 1})
        print("\nConcurrencia de diseños:", results)

    def test_concurrent_daily_calls(self):
        results = self.workers(n=2, calls=1)
        self.assertEqual(sorted(r["status"] for r in results), ["error", "ok"])
        self.assertEqual(sum(r["http_calls"] for r in results), 1)
        self.assertIn("límite diario de llamadas", next(r["error"] for r in results if r["status"] == "error"))
        self.assertEqual(self.snapshot()[0], {"diseños": 2, "llamadas": 1})
        print("\nConcurrencia de llamadas:", results)

    def test_multi_limit(self):
        result = self.workers(mode="multi", per_run=1)[0]
        self.assertEqual(result["status"], "error")
        self.assertIn("límite de 1 llamadas por diseño", result["error"])
        self.assertEqual(result["http_calls"], 1)
        self.assertEqual(self.snapshot(), ({"diseños": 1, "llamadas": 1}, [(12, 4)]))
        print("\nLímite por diseño:", result)

    def test_retry_limit(self):
        result = self.workers(mode="multi", per_run=1, retry=True)[0]
        self.assertEqual(result["status"], "error")
        self.assertIn("límite de 1 llamadas por diseño", result["error"])
        self.assertEqual(result["http_calls"], 1)
        self.assertEqual(self.snapshot(), ({"diseños": 1, "llamadas": 1}, []))
        print("\nLímite con HTTP 429:", result)
