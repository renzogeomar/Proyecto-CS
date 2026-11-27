"""Ejecuta diseños fuera de la petición y conserva el progreso transitorio."""

import logging
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from threading import Event, Lock

from ..adapters.postgres import validate_postgres
from ..pipeline import design

LOG = logging.getLogger(__name__)


def validate_artifact(artifact, dsn):
    if dsn:
        return validate_postgres(artifact["ddl"], dsn)
    return {"status": "unavailable", "detail": "Configura VALIDATION_DATABASE_URL para validar el DDL"}


class JobRunner:
    def __init__(self, store, owner_id, validation_dsn):
        self.store = store
        self.owner_id = owner_id
        self.validation_dsn = validation_dsn
        self.executor = ThreadPoolExecutor(max_workers=2)
        self.lock = Lock()
        self.progress = {}
        self.stopping = Event()

    def submit(self, requirements, mode, client):
        provider = getattr(client, "provider", "unknown")
        design_id = self.store.create(self.owner_id, requirements, mode, provider, client.model)
        with self.lock:
            self.progress[design_id] = deque(maxlen=100)
        self.executor.submit(self._run, design_id, requirements, mode, client)
        return design_id

    def events(self, design_id):
        with self.lock:
            return list(self.progress.get(design_id, ()))

    def close(self):
        self.stopping.set()
        self.executor.shutdown(wait=True, cancel_futures=True)
        self.store.interrupt_queued(self.owner_id)

    def _run(self, design_id, requirements, mode, client):
        current_agent = None

        def on_progress(event):
            nonlocal current_agent
            if event["event"] == "started":
                current_agent = event["agent"]
            with self.lock:
                self.progress[design_id].append({**event, "agent": event.get("agent") or current_agent})

        try:
            try:
                if self.stopping.is_set() or not self.store.start(design_id):
                    return
                result = design(requirements, client, mode, progress=on_progress,
                                should_cancel=lambda: self.stopping.is_set() or self.store.is_cancelled(design_id))
                if self.stopping.is_set() and result["status"] == "cancelled" and not self.store.is_cancelled(design_id):
                    result.update(status="error", error_code="server_interrupted",
                                  error="El servidor inició el apagado antes de terminar el diseño")
                if result["status"] == "ok" and not self.store.is_cancelled(design_id):
                    result["postgres"] = validate_artifact(result["artifact"], self.validation_dsn)
            except Exception as exc:
                LOG.error("Error al ejecutar el diseño %s (%s)", design_id, type(exc).__name__)
                result = {"status": "error", "error": "No se pudo completar el diseño"}
            self.store.finish(design_id, result)
        except Exception as exc:
            LOG.error("Error al persistir el diseño %s (%s)", design_id, type(exc).__name__)
        finally:
            with self.lock:
                self.progress.pop(design_id, None)
