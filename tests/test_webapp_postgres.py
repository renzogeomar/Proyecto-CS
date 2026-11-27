"""Pruebas de la aplicación persistente con PostgreSQL y un LLM simulado."""

import json
import os
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from threading import Event
from uuid import UUID, uuid4

import _bootstrap  # noqa: F401
from test_ollama_recovery import client_for, response

from modelador.adapters.base import LLMError

ATTRIBUTES = ["student_id", "student_name"]
ANALYSIS = {
    "attributes": ATTRIBUTES,
    "functional_dependencies": [{"determinant": ["student_id"], "dependent": ["student_name"]}],
    "assumptions": [],
}


class FakeClient:
    model = "simulado"
    provider = "mock"
    progress = None

    def ask(self, system, user, schema=None):
        if "entities" in schema["properties"]:
            return {**ANALYSIS, "relationships": [], "entities": [{"name": "students", "attributes": ATTRIBUTES}]}, {}
        return {
            **ANALYSIS,
            "tables": [{"name": "students", "columns": ATTRIBUTES, "primary_key": ["student_id"]}],
            "dictionary": [
                {"name": attr, "type": "TEXT", "nullable": False, "description": attr} for attr in ATTRIBUTES
            ],
        }, {}


@unittest.skipUnless(os.getenv("TEST_QUOTA_DATABASE_URL"), "Configura TEST_QUOTA_DATABASE_URL")
class WebAppTests(unittest.TestCase):
    def setUp(self):
        import psycopg
        from fastapi.testclient import TestClient
        from psycopg import sql
        from psycopg.conninfo import make_conninfo

        from modelador.webapp.db import DesignStore
        from modelador.webapp.main import create_app

        base = os.environ["TEST_QUOTA_DATABASE_URL"]
        schema = "web_test_" + uuid4().hex
        with psycopg.connect(base) as db:
            db.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))

        def drop_schema():
            with psycopg.connect(base) as db:
                db.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))

        self.addCleanup(drop_schema)
        self.dsn = make_conninfo(base, options="-csearch_path=" + schema)
        self.store = DesignStore(self.dsn)
        self.client_for = lambda client: TestClient(create_app(client, self.dsn))

    def wait_for_result(self, client, design_id):
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            response = client.get(f"/api/designs/{design_id}/status")
            self.assertEqual(response.status_code, 200)
            if response.json()["result"] is not None:
                return response.json()["result"]
            time.sleep(0.02)
        self.fail("El diseño no alcanzó un estado terminal")

    def test_persists_design_and_version_across_app_instances(self):
        with self.client_for(FakeClient()) as app:
            self.assertEqual(app.get("/healthz").status_code, 200)
            self.assertIn('data-storage="postgres"', app.get("/").text)
            start = app.post("/api/design", json={"requirements": "Identificador y nombre del estudiante", "mode": "single"})
            self.assertEqual(start.status_code, 202)
            design_id = start.json()["job_id"]
            self.assertEqual(start.headers["location"], f"/designs/{design_id}")
            result = self.wait_for_result(app, design_id)
            self.assertEqual((result["status"], result["version"], result["source"]), ("ok", 1, "llm"))
            self.assertIn("CREATE TABLE", result["artifact"]["ddl"])
            self.assertEqual(result["trace"][0]["agent"], "single")
            self.assertEqual(result["postgres"]["status"], "unavailable")
            self.assertEqual(result["checks"], {"generation": "completed", "ddl": "unavailable", "normalization": "passed"})

        with self.client_for(FakeClient()) as restarted:
            self.assertEqual(restarted.get(f"/designs/{design_id}").status_code, 200)
            self.assertEqual(restarted.get("/api/designs").json()[0]["id"], design_id)
            self.assertEqual(self.wait_for_result(restarted, design_id), result)
            legacy = restarted.get(f"/api/jobs/{design_id}").json()
            self.assertEqual(legacy["status"], "finished")
            self.assertEqual(legacy["result"]["version"], 1)
            self.assertEqual(restarted.post(f"/designs/{design_id}/cancel").status_code, 409)

    def test_restaurant_historical_view_and_new_run_report_distinct_checks(self):
        path = Path(__file__).parent / "fixtures/restaurante_fastapi_v1.json"
        evidence = json.loads(path.read_text(encoding="utf-8"))
        answer = evidence["agent_output"]
        artifact = {key: answer[key] for key in ("tables", "dictionary")}
        artifact.update({
            "analysis": {key: answer[key] for key in ("attributes", "assumptions", "functional_dependencies")},
            "audit": evidence["historical_audit"], "ddl": evidence["historical_ddl"],
        })

        class RecordedClient(FakeClient):
            def ask(self, system, user, schema=None):
                return answer, {}

        with self.client_for(RecordedClient()) as app:
            historical_id = self.store.create(uuid4(), evidence["requirements"], "single", "ollama", evidence["model"])
            self.store.finish(historical_id, {"status": "ok", "seconds": evidence["seconds"], "artifact": artifact,
                                              "postgres": evidence["postgres"], "trace": [{"output": answer}]})
            before = self.store.get(historical_id)
            historical = app.get(f"/api/designs/{historical_id}/versions/1").json()
            self.assertEqual(historical["checks"], {"generation": "completed", "ddl": "passed", "normalization": "failed"})
            self.assertIn("cardinalidades", historical["requirements_review"]["warnings"][0])
            self.assertEqual(historical["requirements_review"]["assumptions"], answer["assumptions"])
            self.assertEqual(app.get(f"/designs/{historical_id}/export/ddl?version=1").text, evidence["historical_ddl"])
            self.assertEqual(self.store.get(historical_id), before)
            page = app.get(f"/designs/{historical_id}").text
            self.assertIn("<summary>Aclarar requisitos</summary>", page)
            self.assertIn("DDL en PostgreSQL", page)
            response = app.post("/designs", json={"requirements": evidence["requirements"], "mode": "single"})
            new_id = response.json()["id"]
            rejected = self.wait_for_result(app, new_id)
            self.assertEqual(rejected["error_code"], "inconsistent_primary_key")
            self.assertEqual(rejected["checks"], {"generation": "completed", "ddl": "not_run", "normalization": "failed"})
            self.assertEqual(rejected["trace"][0]["output"], answer)
            self.assertIsNone(rejected["version"])

    def test_manual_version_returns_typed_limit_and_preserves_existing_version(self):
        with self.client_for(FakeClient()) as app:
            start = app.post("/designs", json={"requirements": "Estudiantes", "mode": "single"})
            design_id = start.json()["id"]
            initial = self.wait_for_result(app, design_id)
            attrs_added = [f"attr_{index}" for index in range(29)]
            payload = {"base_version": 1, "functional_dependencies": [
                {"determinant": ["student_id"], "dependent": ["student_name", *attrs_added]},
            ]}
            response = app.post(f"/designs/{design_id}/versions", json=payload)
            self.assertEqual(response.status_code, 422)
            error = response.json()
            self.assertEqual(error["error_code"], "case_attribute_limit")
            self.assertEqual(error["error_details"]["actual_attributes"], 31)
            self.assertEqual(app.get(f"/api/designs/{design_id}/versions/1").json(), initial)

    def test_ollama_retry_attempts_survive_a_fastapi_restart(self):
        client = client_for(response('{"attributes": [', finish="length", cap=64, output=64),
                            response('{"attributes": w}', cap=128),
                            env={"OLLAMA_NUM_PREDICT": "64", "OLLAMA_RETRY_NUM_PREDICT": "128"})
        with self.client_for(client) as app:
            start = app.post("/designs", json={"requirements": "Caso para verificar intentos", "mode": "single"})
            design_id = start.json()["id"]
            failed = self.wait_for_result(app, design_id)
            self.assertEqual(failed["error_code"], "ollama_json_invalid")
            first, second = failed["trace"]
            self.assertEqual((first["attempt"], second["attempt"]), (1, 2))
            self.assertEqual(first["usage"]["done_reason"], "length")
            self.assertEqual(second["retry_of"], "ollama_output_limit")
            self.assertEqual((first["ollama_options"]["num_predict"], second["ollama_options"]["num_predict"]), (64, 128))
            self.assertEqual(failed["run_options"]["ollama_options"]["num_predict"], 64)
            self.assertEqual(failed["checks"]["ddl"], "not_run")
        with self.client_for(FakeClient()) as restarted:
            self.assertEqual(self.wait_for_result(restarted, design_id), failed)

    def test_openrouter_usage_reports_daily_balances_and_lifetime_tokens(self):
        class RouterClient(FakeClient):
            provider = "openrouter"
            max_calls_per_day = 40
            max_runs_per_day = 10

            def ask(self, system, user, schema=None):
                raise AssertionError("Consultar cuota no llama al modelo")

        with self.client_for(FakeClient()) as app:
            self.assertEqual(app.get("/admin/usage").json(), {"enabled": False})
        with self.client_for(RouterClient()) as app:
            now = datetime.now(timezone.utc)
            with self.store.connect() as db:
                db.execute("INSERT INTO quota VALUES (%s, 'llamadas', 7), (%s, 'diseños', 2), (%s, 'llamadas', 35)",
                           (now.date(), now.date(), (now - timedelta(days=1)).date()))
                db.execute("""INSERT INTO usage_ledger (ts, model, input_tokens, output_tokens, reasoning_tokens)
                    VALUES (%s, 'simulado', 50, 100, 80), (%s, 'simulado', 25, 150, NULL)""",
                           (now, now - timedelta(days=1)))
            response = app.get("/admin/usage")
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json(), {
                "enabled": True, "utc_day": now.date().isoformat(),
                "calls": {"used": 7, "limit": 40, "remaining": 33},
                "designs": {"used": 2, "limit": 10, "remaining": 8},
                "tokens": {"input_tokens": 75, "output_tokens": 250, "reasoning_tokens": 80},
            })
            self.assertIn('id="quota-panel"', app.get("/").text)

    def test_recovers_orphans_without_marking_another_active_worker(self):
        entered, release = Event(), Event()

        class SlowClient(FakeClient):
            def ask(self, system, user, schema=None):
                entered.set()
                if not release.wait(5):
                    raise LLMError("El cliente simulado agotó su plazo")
                return super().ask(system, user, schema)

        with self.client_for(SlowClient()) as first:
            try:
                orphan = self.store.create(uuid4(), "Diseño huérfano", "single", "mock", "simulado")
                start = first.post("/designs", json={"requirements": "Caso", "mode": "multi"})
                design_id = start.json()["id"]
                self.assertTrue(entered.wait(5))
                with self.client_for(FakeClient()) as second:
                    self.assertEqual(second.get(f"/api/designs/{design_id}/status").json()["status"], "running")
                    interrupted = self.wait_for_result(second, orphan)
                    self.assertEqual(interrupted["status"], "error")
                    self.assertIn("reinició", interrupted["error"])
                    self.assertEqual(second.post(f"/designs/{design_id}/cancel").status_code, 202)
                    release.set()
                    stopped = self.wait_for_result(second, design_id)
                    self.assertEqual(stopped["status"], "cancelled")
                    self.assertEqual([entry["agent"] for entry in stopped["trace"]], ["analyst"])
                    self.assertIsNone(stopped["version"])
            finally:
                release.set()

    def test_rejects_invalid_input_and_persists_provider_failure(self):
        class ExhaustedClient(FakeClient):
            def start_run(self, requirements):
                raise LLMError("Se alcanzó el límite diario de diseños")

        with self.client_for(ExhaustedClient()) as app:
            self.assertEqual(app.post("/designs", json={"requirements": "   "}).status_code, 422)
            self.assertEqual(app.post("/designs", json={"requirements": "x" * 6001}).status_code, 422)
            self.assertEqual(app.post("/designs", json={"requirements": "x", "mode": "otro"}).status_code, 422)
            self.assertEqual(app.get(f"/designs/{uuid4()}").status_code, 404)
            design_id = app.post("/designs", json={"requirements": "Caso"}).json()["id"]
            result = self.wait_for_result(app, design_id)
            self.assertEqual(result["status"], "error")
            self.assertIn("límite diario", result["error"])
            self.assertIsNone(result["version"])

    def test_manual_version_exports_and_preserves_the_original(self):
        calls = []

        class CountingClient(FakeClient):
            def ask(self, *args, **kwargs):
                calls.append(True)
                return super().ask(*args, **kwargs)

        with self.client_for(CountingClient()) as app:
            design_id = app.post("/designs", json={"requirements": "Caso", "mode": "single"}).json()["id"]
            original = self.wait_for_result(app, design_id)
            payload = {"base_version": 1, "functional_dependencies": [
                {"determinant": ["student_id"], "dependent": ["student_name", "student_email"]},
            ]}
            path = f"/designs/{design_id}"
            edited = app.post(f"{path}/versions", json=payload)
            self.assertEqual(edited.status_code, 201, edited.text)
            second = edited.json()
            self.assertEqual((second["version"], second["source"]), (2, "manual_edit"))
            self.assertEqual(second["artifact"]["manual_edit"]["attributes_with_default_type"], ["student_email"])
            self.assertEqual(second["artifact"]["manual_edit"]["tables_changed"], ["students"])
            self.assertTrue(second["artifact"]["audit"]["valid_3nf"])
            self.assertEqual(app.post(f"{path}/versions", json=payload).status_code, 409)
            self.assertEqual(app.get(f"/api/designs/{design_id}/versions/1").json(), original)
            self.assertEqual(app.get(f"{path}/export/ddl?version=1").text, original["artifact"]["ddl"])
            mermaid = app.get(f"{path}/export/er?version=2")
            self.assertEqual(mermaid.status_code, 200)
            self.assertIn("-v2.mmd", mermaid.headers["content-disposition"])
            self.assertIn("erDiagram", mermaid.text)
            self.assertIn("student_email", mermaid.text)
            csv = app.get(f"{path}/export/dictionary.csv")
            self.assertIn("student_email,TEXT,Sí", csv.text)
            self.assertIn("-v2.dictionary.csv", csv.headers["content-disposition"])
            self.assertEqual(app.get(f"{path}/export/json?version=2").json()["artifact"], second["artifact"])
            self.assertEqual(app.get(f"{path}/export/ddl?version=99").status_code, 404)
            html = app.get(f"{path}?version=2").text
            self.assertIn('id="stored-version"', html)
            self.assertIn('id="save-version"', html)
            self.assertIn('id="version-changes"', html)
            self.assertIn("Copiar DDL", html)
            self.assertIn("Mermaid ER", html)
            self.assertEqual(calls, [True])
        with self.client_for(FakeClient()) as restarted:
            versions = restarted.get(f"/api/designs/{design_id}/versions").json()
            self.assertEqual([version["version"] for version in versions], [2, 1])
            self.assertEqual(self.wait_for_result(restarted, design_id), second)

    def test_concurrent_manual_versions_reject_a_stale_base(self):
        with self.client_for(FakeClient()) as app:
            design_id = app.post("/designs", json={"requirements": "Caso", "mode": "single"}).json()["id"]
            result = self.wait_for_result(app, design_id)
            design_uuid = UUID(design_id)

            def save(_worker):
                return self.store.add_version(design_uuid, 1, result["artifact"], result["postgres"])

            with ThreadPoolExecutor(max_workers=2) as pool:
                self.assertCountEqual(pool.map(save, range(2)), [2, None])
