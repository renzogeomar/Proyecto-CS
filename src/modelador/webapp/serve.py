"""Entrada de contenedor que usa el puerto y plazo configurados por el entorno."""

import os

from ..cli import main


def run():
    return main(["serve", "--host", "0.0.0.0", "--port", os.getenv("PORT", "10000"),
                 "--timeout", os.getenv("LLM_TIMEOUT_SECONDS", "120")])


if __name__ == "__main__":
    raise SystemExit(run())
