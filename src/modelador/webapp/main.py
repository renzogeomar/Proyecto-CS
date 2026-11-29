"""Rutas de la aplicación persistente."""

from contextlib import asynccontextmanager
from datetime import datetime, time, timedelta, timezone
from typing import Literal
from uuid import UUID, uuid4

import psycopg
from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from ..core import ModelError, ModelLimitError
from ..presentation import present_design
from ..web import HTML
from .auth import DemoAuth, install_security, production_mode, secure_page
from .db import DesignStore
from .isolation import verify_database_isolation
from .jobs import JobRunner, validate_artifact
from .providers import profile_key, public_profile
from .public_results import public_event, public_result
from .versions import export_version, regenerate

TERMINAL = {"ok", "error", "cancelled"}


class DesignInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: str | None = Field(default=None, max_length=40)
    model: str | None = Field(default=None, max_length=160)
    requirements: str
    mode: Literal["single", "multi"] = "multi"


class DependencyInput(BaseModel):
    determinant: list[str] = Field(min_length=1, max_length=30)
    dependent: list[str] = Field(min_length=1, max_length=30)


class VersionInput(BaseModel):
    base_version: int = Field(ge=1)
    functional_dependencies: list[DependencyInput]


def create_app(client, database_url, validation_dsn=None, *, max_requirements_chars=6000, clients=None):
    if max_requirements_chars < 1:
        raise ValueError("MAX_REQUIREMENTS_CHARS debe ser mayor que cero")
    production = production_mode()
    auth = DemoAuth.from_env(production)
    default = profile_key(client)
    registry = {profile_key(profile): profile for profile in (clients or ())}
    registry[default] = client
    routers = [profile for (provider, _), profile in registry.items() if provider == "openrouter"]
    if routers and (len({(item.max_calls_per_day, item.max_runs_per_day) for item in routers}) != 1
                    or any(getattr(item, "database_url", database_url) != database_url for item in routers)):
        raise ValueError("Los perfiles OpenRouter de FastAPI deben compartir la base y los límites diarios")
    if production:
        if any(provider != "openrouter" for provider, _ in registry):
            raise ValueError("Producción solo admite perfiles autorizados de OpenRouter")
        if not database_url or not validation_dsn or database_url == validation_dsn:
            raise ValueError("Producción requiere DATABASE_URL y VALIDATION_DATABASE_URL separados")
    quota_profile = routers[0] if routers else None
    store = DesignStore(database_url)
    page = HTML.replace('data-storage="local"', 'data-storage="postgres"')

    @asynccontextmanager
    async def lifespan(app):
        owner_id = uuid4()
        if production:
            verify_database_isolation(database_url, validation_dsn)
        try:
            store.migrate()
        except psycopg.Error:
            raise RuntimeError("No se pudieron aplicar las migraciones de PostgreSQL.") from None
        try:
            with store.connect(autocommit=True) as owner:
                owner.execute("SELECT pg_advisory_lock(hashtextextended(%s, 0))", (str(owner_id),))
                store.recover_interrupted()
                app.state.jobs = JobRunner(store, owner_id, validation_dsn)
                try:
                    yield
                finally:
                    app.state.jobs.close()
        except psycopg.Error:
            raise RuntimeError("La aplicación perdió la disponibilidad de PostgreSQL.") from None

    app = FastAPI(title="Modelador 3FN", lifespan=lifespan, openapi_url=None if auth else "/openapi.json")
    install_security(app, auth)

    def visible(row):
        return public_result(row) if production else row

    @app.exception_handler(psycopg.Error)
    async def database_unavailable(_request, _exc):
        return JSONResponse(status_code=503, content={"detail": "Base de la aplicación no disponible"})

    @app.exception_handler(RequestValidationError)
    async def invalid_input(_request, _exc):
        return JSONResponse(status_code=422, content={"detail": "Revisa los campos de la solicitud.",
                                                      "error_code": "invalid_request"})

    def select_profile(provider, model):
        key = default if provider is None and model is None else (provider, model)
        if key not in registry:
            raise HTTPException(422, "Selecciona un proveedor y modelo autorizados por el servidor.")
        return registry[key]

    def get_design(design_id, version=None):
        row = store.get(design_id, version)
        if row is None or (version is not None and row["version"] is None):
            raise HTTPException(404, "Diseño o versión no encontrados")
        return row

    def snapshot(design_id):
        result = get_design(design_id)
        status = result["status"]
        events = app.state.jobs.events(design_id)
        return {"id": design_id, "status": status, "cancel_requested": result["cancel_requested"],
                "profile": {"provider": result["provider"], "model": result["model"]},
                "events": [public_event(event) for event in events] if production else events,
                "result": present_design(visible(result)) if status in TERMINAL else None}

    @app.get("/healthz")
    def health():
        store.ping()
        return {"status": "ok"}

    @app.get("/api/generation-options")
    def generation_options():
        return {"default": {"provider": default[0], "model": default[1]}, "modes": ["multi", "single"],
                "profiles": [public_profile(profile, max_requirements_chars) for profile in registry.values()]}

    @app.get("/admin/usage")
    def usage(provider: str | None = None, model: str | None = None):
        active_provider, active_model = profile_key(select_profile(provider, model))
        active = {"provider": active_provider, "model": active_model}
        if quota_profile is None:
            return {"enabled": False, "active": active}
        balances = store.quota_usage({"calls": ("llamadas", quota_profile.max_calls_per_day),
                                      "designs": ("diseños", quota_profile.max_runs_per_day)})
        renews_at = datetime.combine(balances["utc_day"] + timedelta(days=1), time.min, tzinfo=timezone.utc)
        return {**balances, "active": active, "timezone": "UTC", "renews_at": renews_at.isoformat(),
                "external_limits": "not_measured"}

    @app.get("/", response_class=HTMLResponse)
    def index(request: Request):
        return secure_page(page, request)

    @app.get("/api/designs")
    def recent_designs():
        return store.list_recent()

    @app.post("/designs", status_code=202)
    @app.post("/api/design", status_code=202, include_in_schema=False)
    def submit(body: DesignInput, response: Response):
        profile = select_profile(body.provider, body.model)
        requirements = body.requirements.strip()
        limit = min(max_requirements_chars, getattr(profile, "max_requirements_chars", max_requirements_chars))
        if not requirements or len(requirements) > limit:
            raise HTTPException(422, f"Los requisitos deben tener entre 1 y {limit} caracteres")
        design_id = app.state.jobs.submit(requirements, body.mode, profile)
        response.headers["Location"] = f"/designs/{design_id}"
        return {"id": design_id, "job_id": design_id}

    @app.get("/designs/{design_id}", response_class=HTMLResponse)
    def design_page(request: Request, design_id: UUID):
        get_design(design_id)
        return secure_page(page, request)

    @app.get("/api/designs/{design_id}/status")
    def design_status(design_id: UUID):
        return snapshot(design_id)

    @app.get("/api/jobs/{design_id}", include_in_schema=False)
    def legacy_status(design_id: UUID):
        current = snapshot(design_id)
        current["status"] = "finished" if current["status"] in TERMINAL else "running"
        return current

    @app.post("/designs/{design_id}/cancel", status_code=202)
    def cancel(design_id: UUID):
        row = store.request_cancel(design_id)
        if row is None:
            row = get_design(design_id)
            if row["status"] != "cancelled":
                raise HTTPException(409, "El diseño ya terminó")
        return {"id": design_id, "status": row["status"], "cancel_requested": True}

    @app.get("/api/designs/{design_id}/versions")
    def design_versions(design_id: UUID):
        get_design(design_id)
        return store.list_versions(design_id)

    @app.get("/api/designs/{design_id}/versions/{version}")
    def read_version(design_id: UUID, version: int):
        return present_design(visible(get_design(design_id, version)))

    @app.post("/designs/{design_id}/versions", status_code=201)
    def save_version(design_id: UUID, body: VersionInput):
        design_row = get_design(design_id)
        if design_row["status"] != "ok" or design_row["version"] != body.base_version:
            raise HTTPException(409, "Actualiza la versión base antes de guardar cambios")
        try:
            artifact = regenerate(design_row["artifact"], [fd.model_dump() for fd in body.functional_dependencies])
        except ModelLimitError as exc:
            return JSONResponse({"detail": str(exc), "error_code": exc.code, "error_details": exc.details}, status_code=422)
        except ModelError as exc:
            raise HTTPException(422, str(exc)) from exc
        validation = validate_artifact(artifact, validation_dsn)
        version = store.add_version(design_id, body.base_version, artifact, validation)
        if version is None:
            raise HTTPException(409, "Otra edición creó una versión más reciente")
        return present_design(visible(get_design(design_id, version)))

    @app.get("/designs/{design_id}/export/{kind}")
    def download(
        design_id: UUID, kind: Literal["ddl", "dictionary.csv", "dictionary.md", "json", "er"],
        version: int | None = Query(default=None, ge=1),
    ):
        row = get_design(design_id, version)
        if row["artifact"] is None:
            raise HTTPException(409, "El diseño todavía carece de un artefacto")
        content, media_type = export_version(visible(row), kind)
        extension = {"ddl": "sql", "er": "mmd"}.get(kind, kind)
        name = f"{design_id}-v{row['version']}.{extension}"
        return Response(content, media_type=media_type, headers={"Content-Disposition": f'attachment; filename="{name}"'})

    return app
