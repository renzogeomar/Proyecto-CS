"""Pruebas de la aplicación persistente con PostgreSQL y un LLM simulado."""

import os
import time
import unittest
from threading import Event
from uuid import uuid4

import _bootstrap  # noqa: F401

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
            return {**ANALYSIS, "entities": [{"name": "students", "attributes": ATTRIBUTES}]}, {}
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

        with self.client_for(FakeClient()) as restarted:
            self.assertEqual(restarted.get(f"/designs/{design_id}").status_code, 200)
            self.assertEqual(restarted.get("/api/designs").json()[0]["id"], design_id)
            self.assertEqual(self.wait_for_result(restarted, design_id), result)
            legacy = restarted.get(f"/api/jobs/{design_id}").json()
            self.assertEqual(legacy["status"], "finished")
            self.assertEqual(legacy["result"]["version"], 1)
            self.assertEqual(restarted.post(f"/designs/{design_id}/cancel").status_code, 409)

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
