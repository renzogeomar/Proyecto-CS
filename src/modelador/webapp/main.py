"""Rutas de la aplicación persistente."""

from contextlib import asynccontextmanager
from typing import Literal
from uuid import UUID, uuid4

import psycopg
from fastapi import FastAPI, HTTPException, Response
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel

from ..web import HTML
from .db import DesignStore
from .jobs import JobRunner

TERMINAL = {"ok", "error", "cancelled"}


class DesignInput(BaseModel):
    requirements: str
    mode: Literal["single", "multi"] = "multi"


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

    def get_design(design_id):
        row = store.get(design_id)
        if row is None:
            raise HTTPException(404, "Diseño no encontrado")
        return row

    def snapshot(design_id):
        result = get_design(design_id)
        status = result["status"]
        return {"id": design_id, "status": status, "cancel_requested": result["cancel_requested"],
                "events": app.state.jobs.events(design_id), "result": result if status in TERMINAL else None}

    @app.get("/healthz")
    def health():
        store.ping()
        return {"status": "ok"}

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

    return app
