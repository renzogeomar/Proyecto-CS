"""Catálogo local de perfiles autorizados para FastAPI."""

import os

from ..adapters.ollama import Ollama
from ..adapters.openrouter import OpenRouter
from ..core import MAX_CASE_ATTRIBUTES, MAX_TABLE_ATTRIBUTES


def profile_key(client):
    return getattr(client, "provider", "unknown"), client.model


def configured_clients(primary, *, database_url, timeout, ollama_url=None):
    clients = [primary]
    for provider, name in (("ollama", "WEB_OLLAMA_MODELS"), ("openrouter", "WEB_OPENROUTER_MODELS")):
        for model in (value.strip() for value in os.getenv(name, "").split(",")):
            if not model or (provider, model) in {profile_key(client) for client in clients}:
                continue
            if provider == "ollama":
                client = Ollama(model, ollama_url, timeout)
            else:
                client = OpenRouter.from_env(model, timeout)
                client.database_url = database_url
            clients.append(client)
    return clients


def public_profile(client, max_requirements_chars):
    provider, model = profile_key(client)
    ollama = getattr(client, "ollama_options", {})
    router = getattr(client, "openrouter_options", {})
    limits = client.limits() if isinstance(client, Ollama) else {}
    return {
        "provider": provider, "model": model,
        "limits": {
            "context_tokens": ollama.get("num_ctx"),
            "output_tokens": limits.get("agent_output_tokens", {}).get(
                "single", ollama.get("num_predict", router.get("max_output_tokens")),
            ),
            "retry_output_tokens": getattr(client, "retry_num_predict", None) if getattr(client, "json_retry_enabled", False) else None,
            "timeout_seconds": getattr(client, "timeout", None),
            "requirements_chars": min(max_requirements_chars, getattr(client, "max_requirements_chars", max_requirements_chars)),
            "case_attributes": MAX_CASE_ATTRIBUTES, "table_attributes": MAX_TABLE_ATTRIBUTES,
            "calls_per_run": limits.get("calls", getattr(client, "max_calls_per_run", None)),
            **({"agent_output_tokens": limits["agent_output_tokens"], "design_output_tokens": limits["output_tokens"],
                "design_seconds": limits["seconds"]} if limits else {}),
        },
    }
