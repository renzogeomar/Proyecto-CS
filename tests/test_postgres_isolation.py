"""Pruebas de gramática y verificación adicional con dos roles aislados."""

import io
import json
import os
import time
import unittest
from unittest.mock import patch
from uuid import uuid4

import _bootstrap  # noqa: F401

from modelador.adapters.postgres import (
    MAX_DDL_BYTES,
    MAX_DDL_STATEMENTS,
    validate_postgres,
)

DDL = """
CREATE TABLE "order" ("id" BIGINT NOT NULL, PRIMARY KEY ("id"));
CREATE TABLE detail (id BIGINT NOT NULL, order_id BIGINT, PRIMARY KEY (id));
ALTER TABLE detail ADD FOREIGN KEY (order_id) REFERENCES "order" (id) ON DELETE RESTRICT;
CREATE INDEX ON detail (order_id);
"""
APP = os.getenv("TEST_ISOLATED_APP_URL")
VALIDATION = os.getenv("TEST_ISOLATED_VALIDATION_URL")


class DDLPolicyTests(unittest.TestCase):
    def test_full_batch_is_rejected_before_opening_a_connection(self):
        cases = (
            DDL + "DROP TABLE designs;",
            'CREATE TABLE x (id TEXT DEFAULT current_user);',
            "CREATE EXTENSION file_fdw;",
            "COPY detail FROM PROGRAM 'echo';",
            'CREATE TABLE public.x (id TEXT);',
            'CREATE TABLE x (id INTEGER); ALTER TABLE x ADD FOREIGN KEY (id) REFERENCES designs (id);',
            'CREATE TABLE x (id INTEGER); CREATE INDEX ON x (lower(id));',
            'CREATE TABLE x (id INTEGER); CREATE INDEX ON x (id) WHERE id > 0;',
            'CREATE TABLE x (id INTEGER); COMMIT;',
        )
        for statement in cases:
            with self.subTest(statement=statement), patch("psycopg.connect") as connect:
                self.assertEqual(validate_postgres(statement)["status"], "failed")
                connect.assert_not_called()

    def test_batch_bounds_reject_without_postgres(self):
        for text in (" " * (MAX_DDL_BYTES + 1), "CREATE TABLE r (id BIGINT);" * (MAX_DDL_STATEMENTS + 1)):
            with self.subTest(size=len(text)), patch("psycopg.connect") as connect:
                self.assertEqual(validate_postgres(text)["status"], "failed")
                connect.assert_not_called()


@unittest.skipUnless(APP and VALIDATION, "Configura las bases aisladas de pruebas de fase 4")
class PostgresIsolationTests(unittest.TestCase):
    def test_credentials_and_rollback_with_real_separate_databases(self):
        import psycopg

        from modelador.webapp.db import DesignStore
        from modelador.webapp.isolation import verify_database_isolation

        verify_database_isolation(APP, VALIDATION)
        store = DesignStore(APP)
        store.migrate()
        store.migrate()
        with store.connect() as db:
            self.assertEqual(db.execute("SELECT count(*) AS n FROM schema_migrations").fetchone()["n"], 3)
        with psycopg.connect(VALIDATION) as db:
            self.assertEqual(db.execute("SELECT current_user").fetchone()[0], "modelador_validator")
        result = validate_postgres(DDL, VALIDATION)
        self.assertEqual(result["status"], "passed", result)
        self.assertEqual(validate_postgres(DDL + "CREATE TABLE invalid (x TEXT, PRIMARY KEY (missing));", VALIDATION)["status"], "failed")
        with psycopg.connect(VALIDATION) as db:
            self.assertFalse(db.execute("SELECT 1 FROM pg_namespace WHERE nspname LIKE 'modelador_test_%'").fetchall())
        with self.assertRaises(psycopg.OperationalError):
            psycopg.connect(VALIDATION, dbname="modelador_app_test")
        with self.assertRaises(psycopg.OperationalError):
            psycopg.connect(APP, dbname="modelador_validation")

    def test_production_api_keeps_trace_private_and_preserves_design_after_restart(self):
        from fastapi.testclient import TestClient
        from test_web_security import ENV, ORIGIN, html_token, sign_in

        from modelador.webapp.db import DesignStore
        from modelador.webapp.main import create_app

        class TestRouter:
            provider = "openrouter"
            model = "example/test:free"
            database_url = APP
            max_calls_per_day = 40
            max_runs_per_day = 10

        with patch.dict(os.environ, ENV | {"APP_ENV": "production"}, clear=True):
            app, restarted = (create_app(TestRouter(), APP, VALIDATION) for _ in range(2))
        store = DesignStore(APP)
        with TestClient(app, base_url=ENV["APP_ORIGIN"]) as client:
            sign_in(client)
            self.assertEqual(client.get("/healthz").json(), {"status": "ok"})
            csrf = html_token(client.get("/"), "session")
            with patch.object(app.state.jobs, "submit") as submit:
                blocked = client.post("/designs", json={"requirements": "Caso", "mode": "single",
                                      "provider": "openrouter", "model": "example/no-autorizado:free"},
                                      headers=ORIGIN | {"X-CSRF-Token": csrf})
                self.assertEqual(blocked.status_code, 422)
                submit.assert_not_called()
            design = store.create(uuid4(), "Caso privado", "single", "openrouter", TestRouter.model)
            store.finish(design, {
                "status": "error", "error": "clave privada o DSN sensible", "error_code": "provider_timeout",
                "trace": [{"agent": "single", "status": "error", "partial_response": "texto crudo sensible",
                           "usage": {"http_status": 503, "output_tokens": 12, "authorization": "dato sensible"}}],
            })
            cookies = dict(client.cookies)
        with TestClient(restarted, base_url=ENV["APP_ORIGIN"], cookies=cookies) as client:
            response = client.get(f"/api/designs/{design}/status")
            self.assertEqual(response.status_code, 200)
            self.assertNotIn("sensible", response.text)
            self.assertEqual(response.json()["result"]["trace"][0]["usage"]["output_tokens"], 12)
            self.assertEqual(client.get("/api/designs").status_code, 200)
        self.assertEqual(store.get(design)["trace"][0]["partial_response"], "texto crudo sensible")

    def test_production_generation_exports_and_quota_survive_restart(self):
        from fastapi.testclient import TestClient
        from test_web_security import ENV, ORIGIN, html_token, sign_in

        from modelador.adapters.openrouter import OpenRouter
        from modelador.webapp.main import create_app

        model = "example/test:free"
        key = "clave-ficticia-solo-para-el-transporte-simulado"
        with patch.dict(os.environ, ENV | {"APP_ENV": "production"}, clear=True):
            app, restarted = (create_app(OpenRouter(model, key, database_url=APP, max_calls_per_day=1000), APP, VALIDATION)
                              for _ in range(2))
        answer = {
            "attributes": ["id", "label"],
            "functional_dependencies": [{"determinant": ["id"], "dependent": ["label"]}],
            "tables": [{"name": "entities", "columns": ["id", "label"], "primary_key": ["id"]}],
            "dictionary": [{"name": name, "type": "TEXT", "nullable": False, "description": name}
                           for name in ("id", "label")],
            "assumptions": [],
        }
        body = {
            "id": "gen-" + uuid4().hex, "choices": [{"message": {"content": json.dumps(answer)}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 20, "total_tokens": 30},
        }
        with TestClient(app, base_url=ENV["APP_ORIGIN"]) as browser, patch(
            "modelador.adapters.openrouter.request.urlopen", return_value=io.BytesIO(json.dumps(body).encode())
        ) as transport:
            self.assertEqual(sign_in(browser).status_code, 303)
            csrf = html_token(browser.get("/"), "session")
            balance = browser.get("/admin/usage").json()
            payload = {"requirements": "Caso aislado", "mode": "single"}
            self.assertEqual(browser.post("/designs", json=payload, headers=ORIGIN).status_code, 403)
            transport.assert_not_called()
            submitted = browser.post("/designs", json=payload, headers=ORIGIN | {"X-CSRF-Token": csrf})
            self.assertEqual(submitted.status_code, 202, submitted.text)
            design = submitted.json()["id"]
            for _ in range(100):
                result = browser.get(f"/api/designs/{design}/status").json()["result"]
                if result:
                    break
                time.sleep(0.02)
            self.assertIsNotNone(result)
            self.assertEqual(result["postgres"]["status"], "passed")
            self.assertEqual(result["checks"]["lossless_join"], "passed")
            self.assertNotIn("output", result["trace"][0])
            self.assertNotIn(key, json.dumps(result))
            transport.assert_called_once()
            after = browser.get("/admin/usage").json()
            self.assertEqual(after["calls"]["used"], balance["calls"]["used"] + 1)
            self.assertEqual(after["designs"]["used"], balance["designs"]["used"] + 1)
            self.assertEqual(after["tokens"]["output_tokens"], balance["tokens"]["output_tokens"] + 20)
            cookies = dict(browser.cookies)
        with TestClient(restarted, base_url=ENV["APP_ORIGIN"], cookies=cookies) as browser:
            self.assertEqual(browser.get("/admin/usage").json(), after)
            self.assertEqual(browser.get(f"/api/designs/{design}/versions").json()[0]["version"], 1)
            downloaded = browser.get(f"/designs/{design}/export/json?version=1")
            self.assertEqual(downloaded.json()["id"], design)
            self.assertNotIn("output", downloaded.json()["trace"][0])
            self.assertIn('CREATE TABLE "entities"', browser.get(f"/designs/{design}/export/ddl?version=1").text)
