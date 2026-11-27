"""Sesión firmada y protección de las rutas de la demostración."""

import hmac
import os
import secrets
from hashlib import sha256
from html import escape
from time import monotonic
from urllib.parse import parse_qs, urlsplit

from fastapi import Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from itsdangerous import BadData, URLSafeTimedSerializer

SESSION_AGE = 12 * 60 * 60
LOGIN_AGE = 10 * 60
LOGIN_LIMIT = 5
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}

LOGIN_PAGE = """<!doctype html>
<html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Acceso · Modelador 3FN</title><style nonce="{nonce}">
*{{box-sizing:border-box}}body{{margin:0;min-height:100vh;display:grid;place-items:center;background:#eff4f3;color:#172f37;font:16px system-ui}}
main{{width:min(94%,410px);padding:1.8rem;background:#fff;border:1px solid #d7e3e1;border-radius:14px}}
label{{display:block;font-weight:650}}input,button{{font:inherit;padding:.65rem;margin-top:.45rem;border-radius:8px;width:100%}}
input{{border:1px solid #aebfbe}}button{{border:0;background:#086d66;color:#fff;cursor:pointer;font-weight:650}}
[role=alert]{{color:#a22936}}
</style></head><body><main><h1>Modelador 3FN</h1>{message}
<form method="post" action="/login">
<input type="hidden" name="csrf" value="{csrf}">
<label for="password">Contraseña de la demostración</label>
<input type="password" id="password" name="password" autocomplete="current-password" required>
<button>Entrar</button></form></main></body></html>"""


def production_mode():
    mode = os.getenv("APP_ENV", "development")
    if mode not in ("development", "production"):
        raise ValueError("APP_ENV debe ser development o production")
    return mode == "production" or os.getenv("RENDER") == "true"


def _origin(value):
    parsed = urlsplit(value)
    if (parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username is not None
            or parsed.path not in ("", "/") or parsed.query or parsed.fragment):
        raise ValueError("APP_ORIGIN debe contener solo el origen público")
    return f"{parsed.scheme}://{parsed.netloc}"


class DemoAuth:
    def __init__(self, password, secret, origin, secure):
        self.origin = origin
        self.secure = secure
        self.session_cookie = "__Host-modelador_session" if secure else "modelador_session"
        self.login_cookie = "__Host-modelador_login" if secure else "modelador_login"
        self.password_key = secret.encode()
        self.password_digest = self._digest(password)
        # Una rotación de contraseña invalida sesiones aunque el secreto siga vigente.
        signer = {"digest_method": sha256}
        self.sessions = URLSafeTimedSerializer(self.password_digest, salt="modelador/session", signer_kwargs=signer)
        self.login_tokens = URLSafeTimedSerializer(self.password_digest, salt="modelador/login", signer_kwargs=signer)
        self.failures = {}

    @classmethod
    def from_env(cls, production):
        password, secret = os.getenv("APP_PASSWORD"), os.getenv("SESSION_SECRET")
        if not production and not (password or secret):
            return None
        if not password or len(password) < 12 or not secret or len(secret) < 32 or password == secret:
            raise ValueError("Configura APP_PASSWORD con al menos 12 caracteres y un SESSION_SECRET distinto de al menos 32")
        raw = os.getenv("APP_ORIGIN") or os.getenv("RENDER_EXTERNAL_URL")
        if production and not raw:
            raise ValueError("Falta APP_ORIGIN o RENDER_EXTERNAL_URL para producción")
        origin = _origin(raw) if raw else None
        secure = os.getenv("APP_SECURE_COOKIES", "true" if production or (origin and origin.startswith("https:")) else "false")
        if secure not in ("true", "false"):
            raise ValueError("APP_SECURE_COOKIES debe ser true o false")
        if production and (secure != "true" or not origin.startswith("https://")):
            raise ValueError("Producción requiere un origen HTTPS y cookies seguras")
        return cls(password, secret, origin, secure == "true")

    def _digest(self, password):
        return hmac.digest(self.password_key, password.encode(), "sha256")

    def _cookie(self, response, key, value, age):
        response.set_cookie(key, value, max_age=age, httponly=True, secure=self.secure, samesite="lax", path="/")

    def _delete(self, response, key):
        self._cookie(response, key, "", 0)

    @staticmethod
    def _read(serializer, token, max_age):
        try:
            return serializer.loads(token, max_age=max_age) if token else None
        except BadData:
            return None

    @staticmethod
    def matches(expected, supplied):
        return isinstance(expected, str) and isinstance(supplied, str) and hmac.compare_digest(expected.encode(), supplied.encode())

    def same_origin(self, request):
        return request.headers.get("origin") == (self.origin or f"{request.url.scheme}://{request.url.netloc}")

    def session(self, request):
        return self._read(self.sessions, request.cookies.get(self.session_cookie), SESSION_AGE)

    def login_page(self, request, message="", status=200):
        csrf = secrets.token_urlsafe(32)
        html = LOGIN_PAGE.format(nonce=request.state.nonce, csrf=csrf,
                                 message=f'<p role="alert">{escape(message)}</p>' if message else "")
        response = HTMLResponse(html, status_code=status)
        self._cookie(response, self.login_cookie, self.login_tokens.dumps(csrf), LOGIN_AGE)
        return response

    async def login(self, request):
        expected = self._read(self.login_tokens, request.cookies.get(self.login_cookie), LOGIN_AGE)
        if not expected or not self.same_origin(request):
            return self.login_page(request, "Vuelve a abrir el formulario para entrar.", 403)
        if request.headers.get("content-type", "").partition(";")[0] != "application/x-www-form-urlencoded":
            return self.login_page(request, "Formulario inválido.", 400)
        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > 4096:
                return self.login_page(request, "Formulario demasiado grande.", 413)
            body.extend(chunk)
        try:
            form = parse_qs(body.decode(), max_num_fields=2, keep_blank_values=True)
        except ValueError:
            return self.login_page(request, "Formulario inválido.", 400)
        if not self.matches(expected, form.get("csrf", [None])[-1]):
            return self.login_page(request, "Vuelve a abrir el formulario para entrar.", 403)

        now = monotonic()
        self.failures = {peer: record for peer, record in self.failures.items() if record[0] > now}
        peer = request.client.host if request.client else "unknown"
        expires, count = self.failures.get(peer, (now + LOGIN_AGE, 0))
        if count >= LOGIN_LIMIT or (peer not in self.failures and len(self.failures) >= 4096):
            response = self.login_page(request, "Demasiados intentos. Espera antes de volver a probar.", 429)
            response.headers["Retry-After"] = str(max(1, int(expires - now)))
            return response
        if not hmac.compare_digest(self.password_digest, self._digest(form.get("password", [""])[-1])):
            self.failures[peer] = (expires, count + 1)
            return self.login_page(request, "Contraseña incorrecta.", 401)
        self.failures.pop(peer, None)
        response = RedirectResponse("/", 303)
        self._cookie(response, self.session_cookie, self.sessions.dumps({"csrf": secrets.token_urlsafe(32)}), SESSION_AGE)
        self._delete(response, self.login_cookie)
        return response

    def logout(self):
        response = JSONResponse({"status": "ok"})
        self._delete(response, self.session_cookie)
        return response


def install_security(app, auth):
    @app.middleware("http")
    async def protect(request: Request, call_next):
        request.state.nonce = secrets.token_urlsafe(24)
        session = auth.session(request) if auth else None
        request.state.csrf = session.get("csrf", "") if isinstance(session, dict) else ""
        path = request.url.path
        if auth and path not in ("/healthz", "/login") and not request.state.csrf:
            if request.method in SAFE_METHODS and not path.startswith(("/api/", "/admin/")):
                response = RedirectResponse("/login", 303)
            else:
                response = JSONResponse({"detail": "Inicia sesión para continuar."}, status_code=401)
        elif (auth and path not in ("/healthz", "/login") and request.method not in SAFE_METHODS
              and (not auth.same_origin(request) or not auth.matches(request.state.csrf, request.headers.get("x-csrf-token")))):
            response = JSONResponse({"detail": "La comprobación CSRF falló. Recarga la página."}, status_code=403)
        else:
            response = await call_next(request)
        nonce = request.state.nonce
        response.headers.update({
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
            "X-Frame-Options": "DENY",
            # Chromium usa un Origin opaco para el POST de un formulario nativo
            # si su documento tiene la política no-referrer.
            "Referrer-Policy": "same-origin" if path == "/login" else "no-referrer",
            "Content-Security-Policy": "default-src 'none'; "
            f"script-src 'nonce-{nonce}'; style-src 'nonce-{nonce}'; "
            "connect-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'",
        })
        if not auth and path in ("/docs", "/redoc", "/docs/oauth2-redirect"):
            del response.headers["Content-Security-Policy"]
        if auth and auth.secure:
            response.headers["Strict-Transport-Security"] = "max-age=31536000"
        return response

    @app.get("/login", include_in_schema=False)
    async def login_form(request: Request):
        return auth.login_page(request) if auth and not request.state.csrf else RedirectResponse("/", 303)

    @app.post("/login", include_in_schema=False)
    async def login(request: Request):
        return await auth.login(request) if auth else RedirectResponse("/", 303)

    @app.post("/logout", include_in_schema=False)
    async def logout():
        return auth.logout() if auth else JSONResponse({"status": "ok"})


def secure_page(page, request):
    nonce = request.state.nonce
    html = page.replace("<style>", f'<style nonce="{nonce}">', 1).replace("<script>", f'<script nonce="{nonce}">', 1)
    csrf = request.state.csrf
    if csrf:
        html = html.replace("<head>", f'<head><meta name="csrf-token" content="{escape(csrf)}">', 1)
        html = html.replace('id="logout" class="secondary" hidden', 'id="logout" class="secondary"', 1)
    return HTMLResponse(html)
