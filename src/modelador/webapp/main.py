"""Rutas de la aplicación persistente."""

from contextlib import asynccontextmanager
from typing import Literal
from uuid import UUID, uuid4

import psycopg
from fastapi import FastAPI, HTTPException, Query, Response
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, Field

from ..core import ModelError, ModelLimitError
from ..presentation import present_design
from ..web import HTML
from .db import DesignStore
from .jobs import JobRunner, validate_artifact
from .versions import export_version, regenerate

TERMINAL = {"ok", "error", "cancelled"}


class DesignInput(BaseModel):
    requirements: str
    mode: Literal["single", "multi"] = "multi"


class DependencyInput(BaseModel):
    determinant: list[str] = Field(min_length=1, max_length=30)
    dependent: list[str] = Field(min_length=1, max_length=30)


class VersionInput(BaseModel):
    base_version: int = Field(ge=1)
    functional_dependencies: list[DependencyInput]


def create_app(client, database_url, validation_dsn=None, *, max_requirements_chars=6000):
    store = DesignStore(database_url)
    page = HTML.replace('data-storage="local"', 'data-storage="postgres"')

    @asynccontextmanager
    async def lifespan(app):
        owner_id = uuid4()
        store.migrate()
        with store.connect(autocommit=True) as owner:
            owner.execute("SELECT pg_advisory_lock(hashtextextended(%s, 0))", (str(owner_id),))
            store.recover_interrupted()
            app.state.jobs = JobRunner(store, owner_id, client, validation_dsn)
            try:
                yield
            finally:
                app.state.jobs.close()

    app = FastAPI(title="Modelador 3FN", lifespan=lifespan)

    @app.exception_handler(psycopg.Error)
    async def database_unavailable(_request, _exc):
        return JSONResponse(status_code=503, content={"detail": "Base de la aplicación no disponible"})

    def get_design(design_id, version=None):
        row = store.get(design_id, version)
        if row is None or (version is not None and row["version"] is None):
            raise HTTPException(404, "Diseño o versión no encontrados")
        return row

    def snapshot(design_id):
        result = get_design(design_id)
        status = result["status"]
        return {"id": design_id, "status": status, "cancel_requested": result["cancel_requested"],
                "events": app.state.jobs.events(design_id), "result": present_design(result) if status in TERMINAL else None}

    @app.get("/healthz")
    def health():
        store.ping()
        return {"status": "ok"}

    @app.get("/admin/usage")
    def usage():
        if getattr(client, "provider", None) != "openrouter":
            return {"enabled": False}
        return store.quota_usage({"calls": ("llamadas", client.max_calls_per_day),
                                  "designs": ("diseños", client.max_runs_per_day)})

    @app.get("/", response_class=HTMLResponse)
    def index():
        return page

    @app.get("/api/designs")
    def recent_designs():
        return store.list_recent()

    @app.post("/designs", status_code=202)
    @app.post("/api/design", status_code=202, include_in_schema=False)
    def submit(body: DesignInput, response: Response):
        requirements = body.requirements.strip()
        if not requirements or len(requirements) > max_requirements_chars:
            raise HTTPException(422, f"Los requisitos deben tener entre 1 y {max_requirements_chars} caracteres")
        design_id = app.state.jobs.submit(requirements, body.mode)
        response.headers["Location"] = f"/designs/{design_id}"
        return {"id": design_id, "job_id": design_id}

    @app.get("/designs/{design_id}", response_class=HTMLResponse)
    def design_page(design_id: UUID):
        get_design(design_id)
        return page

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
        return present_design(get_design(design_id, version))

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
        return present_design(get_design(design_id, version))

    @app.get("/designs/{design_id}/export/{kind}")
    def download(
        design_id: UUID, kind: Literal["ddl", "dictionary.csv", "dictionary.md", "json", "er"],
        version: int | None = Query(default=None, ge=1),
    ):
        row = get_design(design_id, version)
        if row["artifact"] is None:
            raise HTTPException(409, "El diseño todavía carece de un artefacto")
        content, media_type = export_version(row, kind)
        extension = {"ddl": "sql", "er": "mmd"}.get(kind, kind)
        name = f"{design_id}-v{row['version']}.{extension}"
        return Response(content, media_type=media_type, headers={"Content-Disposition": f'attachment; filename="{name}"'})

    return app
