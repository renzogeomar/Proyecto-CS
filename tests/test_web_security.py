"""Pruebas de autenticación y CSRF sin llamadas a proveedores."""

import os
import re
import unittest
from contextlib import asynccontextmanager
from unittest.mock import patch

import _bootstrap  # noqa: F401

from modelador.webapp.auth import SESSION_AGE, DemoAuth

ENV = {
    "APP_PASSWORD": "correcta-demo-pruebas",
    "SESSION_SECRET": "secreto-de-pruebas-que-supera-los-32-caracteres",
    "APP_ORIGIN": "https://demo.test",
    "APP_SECURE_COOKIES": "true",
}
ORIGIN = {"Origin": ENV["APP_ORIGIN"]}


class LocalProfile:
    provider = "ollama"
    model = "simulado"


def html_token(page, name="csrf"):
    if name == "csrf":
        return re.search(r'name="csrf" value="([^"]+)"', page.text)[1]
    return re.search(r'name="csrf-token" content="([^"]+)"', page.text)[1]


def sign_in(client, password=ENV["APP_PASSWORD"]):
    token = html_token(client.get("/login"))
    return client.post("/login", data={"password": password, "csrf": token}, headers=ORIGIN, follow_redirects=False)


class WebSecurityTests(unittest.TestCase):
    def setUp(self):
        from fastapi.testclient import TestClient

        from modelador.webapp.main import create_app

        with patch.dict(os.environ, ENV, clear=True):
            app = create_app(LocalProfile(), "postgresql:///app_simulada")

        @asynccontextmanager
        async def without_database(_app):
            yield

        app.router.lifespan_context = without_database
        self.client = self.enterContext(TestClient(app, base_url=ENV["APP_ORIGIN"]))

    def test_guests_cannot_reach_designs_exports_settings_or_quota(self):
        design = "8840661e-e6e1-453e-8ab6-9d363b3d54e1"
        for url in ("/", f"/designs/{design}", f"/designs/{design}/export/json", "/docs"):
            with self.subTest(url=url):
                response = self.client.get(url, follow_redirects=False)
                self.assertEqual(response.status_code, 303)
                self.assertEqual(response.headers["location"], "/login")
        for url in ("/api/designs", "/api/generation-options", f"/api/designs/{design}/status", "/admin/usage"):
            self.assertEqual(self.client.get(url).status_code, 401)
        for url in ("/designs", f"/designs/{design}/versions", f"/designs/{design}/cancel"):
            self.assertEqual(self.client.post(url, json={}).status_code, 401)
        with patch("modelador.webapp.db.DesignStore.ping") as ping:
            self.assertEqual(self.client.get("/healthz").json(), {"status": "ok"})
            ping.assert_called_once()

    def test_login_requires_origin_and_csrf_and_auth_cookie_has_safe_flags(self):
        form = self.client.get("/login")
        self.assertEqual(form.headers["referrer-policy"], "same-origin")
        token = html_token(form)
        self.assertEqual(self.client.post("/login", data={"password": ENV["APP_PASSWORD"], "csrf": token}).status_code, 403)
        self.assertEqual(sign_in(self.client, "incorrecta").status_code, 401)
        self.assertNotIn("__Host-modelador_session", self.client.cookies)
        response = sign_in(self.client)
        self.assertEqual(response.status_code, 303)
        session_header = next(header for header in response.headers.get_list("set-cookie") if header.startswith("__Host-modelador_session="))
        for flag in ("HttpOnly", "Secure", "SameSite=lax", "Path=/", "Max-Age=43200"):
            self.assertIn(flag, session_header)
        self.assertNotIn("Domain=", session_header)
        page = self.client.get("/")
        nonce = re.search(r'<script nonce="([^"]+)">', page.text)[1]
        self.assertIn(f"'nonce-{nonce}'", page.headers["content-security-policy"])
        self.assertEqual(page.headers["x-frame-options"], "DENY")
        self.assertEqual(page.headers["cache-control"], "no-store")
        self.assertEqual(page.headers["referrer-policy"], "no-referrer")
        self.assertNotIn(ENV["APP_PASSWORD"], page.text)
        self.assertNotIn(ENV["SESSION_SECRET"], page.text)

    def test_mutations_reject_missing_or_cross_origin_token_and_logout_clears_cookie(self):
        sign_in(self.client)
        csrf = html_token(self.client.get("/"), "session")
        for headers in ({}, ORIGIN, {"Origin": "https://wrong.test", "X-CSRF-Token": csrf},
                        ORIGIN | {"X-CSRF-Token": "incorrecto"}):
            self.assertEqual(self.client.post("/designs", json={}, headers=headers).status_code, 403)
        # El middleware permite la petición legítima y FastAPI valida su cuerpo.
        headers = ORIGIN | {"X-CSRF-Token": csrf}
        self.assertEqual(self.client.post("/designs", json={}, headers=headers).status_code, 422)
        self.assertEqual(self.client.post("/logout", headers=headers).json(), {"status": "ok"})
        self.assertEqual(self.client.get("/api/generation-options").status_code, 401)

    def test_expired_and_invalid_signed_cookies_do_not_grant_access(self):
        with patch("itsdangerous.timed.TimestampSigner.get_timestamp", return_value=100):
            sign_in(self.client)
        with patch("itsdangerous.timed.TimestampSigner.get_timestamp", return_value=101 + SESSION_AGE):
            self.assertEqual(self.client.get("/api/generation-options").status_code, 401)
        self.client.cookies.set("__Host-modelador_session", "firma-invalida")
        self.assertEqual(self.client.get("/api/generation-options").status_code, 401)

    def test_login_is_rate_limited_after_five_failures(self):
        for _ in range(5):
            self.assertEqual(sign_in(self.client, "incorrecta").status_code, 401)
        self.assertEqual(sign_in(self.client).status_code, 429)
        self.assertEqual(self.client.get("/admin/usage").status_code, 401)

    def test_rotating_password_or_secret_invalidates_existing_session(self):
        sign_in(self.client)
        token = self.client.cookies["__Host-modelador_session"]
        changes = {"APP_PASSWORD": "password-rotado", "SESSION_SECRET": "secreto-distinto-con-mas-de-32-caracteres"}
        for variable, value in changes.items():
            with self.subTest(variable=variable), patch.dict(os.environ, ENV | {variable: value}, clear=True):
                auth = DemoAuth.from_env(True)
                self.assertIsNone(auth._read(auth.sessions, token, SESSION_AGE))

    def test_production_rejects_missing_or_insecure_configuration(self):
        for overrides in ({"APP_PASSWORD": ""}, {"APP_ORIGIN": "http://demo.test"}, {"APP_SECURE_COOKIES": "false"}):
            with self.subTest(overrides=overrides), patch.dict(os.environ, ENV | overrides, clear=True):
                with self.assertRaises(ValueError):
                    DemoAuth.from_env(True)
        with patch.dict(os.environ, ENV | {"RENDER": "true"}, clear=True):
            from modelador.webapp.main import create_app

            with self.assertRaisesRegex(ValueError, "solo admite perfiles"):
                create_app(LocalProfile(), "postgresql:///app_simulada", "postgresql:///validacion_simulada")

    def test_container_entry_reads_port_and_timeout(self):
        from modelador.webapp.serve import run

        with patch.dict(os.environ, {"PORT": "9123", "LLM_TIMEOUT_SECONDS": "42"}, clear=True), patch(
            "modelador.webapp.serve.main", return_value=0
        ) as main:
            self.assertEqual(run(), 0)
        main.assert_called_once_with(["serve", "--host", "0.0.0.0", "--port", "9123", "--timeout", "42"])
