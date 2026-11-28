"""Presupuesto de llamadas y salida para un diseño de Ollama."""

import os
from dataclasses import dataclass, field
from time import monotonic

from .base import LLMError

ROLES = ("analyst", "dictionary", "coder", "single")
DESIGN_DEADLINE = "ollama_design_time_limit"
DESIGN_CALLS = "ollama_design_call_limit"
DESIGN_TOKENS = "ollama_design_token_limit"


class OllamaBudgetError(LLMError):
    def __init__(self, message, code):
        super().__init__(message)
        self.code = code


def positive_option(key, default):
    value = int(os.getenv(key) or default)
    if value < 1:
        raise ValueError(f"{key} debe ser mayor que cero")
    return value


def enabled_option(key):
    value = os.getenv(key, "1")
    if value not in ("0", "1"):
        raise ValueError(f"{key} debe ser 0 o 1")
    return value == "1"


@dataclass
class DesignBudget:
    limits: dict
    started: float = field(default_factory=lambda: monotonic())
    calls: int = 0
    charged_tokens: int = 0
    unreported_attempts: int = 0

    def time_remaining(self):
        return self.limits["seconds"] - (monotonic() - self.started)

    def prepare(self, requested):
        remaining = self.time_remaining()
        if remaining <= 0:
            raise OllamaBudgetError("Ollama agotó el plazo global del diseño", DESIGN_DEADLINE)
        if self.calls >= self.limits["calls"]:
            raise OllamaBudgetError("Ollama agotó el límite de llamadas del diseño", DESIGN_CALLS)
        tokens = self.limits["output_tokens"] - self.charged_tokens
        if tokens <= 0:
            raise OllamaBudgetError("Ollama agotó el presupuesto de tokens de salida del diseño", DESIGN_TOKENS)
        return min(requested, tokens), remaining

    def charge(self, cap, reported):
        if type(reported) is int and reported >= 0:
            self.charged_tokens += reported
        else:
            self.unreported_attempts += 1
            self.charged_tokens += cap

    def snapshot(self):
        return {"calls": self.calls, "charged_output_tokens": self.charged_tokens,
                "attempts_without_token_report": self.unreported_attempts}
