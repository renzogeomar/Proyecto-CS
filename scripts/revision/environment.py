"""Identifica el hardware y las versiones del lote en la máquina de ejecución."""
import argparse
import json
import os
import platform
import shutil
import subprocess
from datetime import datetime, timezone

from experimental import request_json

from modelador.adapters.ollama import Ollama


def read_command(*command, env=None):
    if shutil.which(command[0]) is None:
        return None
    process = subprocess.run(command, text=True, capture_output=True, env=env, timeout=10)
    if process.returncode:
        return None
    return process.stdout.strip()


def snapshot(url, dsn=None):
    client = Ollama(url=url)
    models = request_json(client, "/api/tags")["models"]
    return {
        "collected_at_utc": datetime.now(timezone.utc).isoformat(),
        "kernel": platform.release(),
        "gpu": read_command(
            "nvidia-smi", "--query-gpu=name,driver_version,memory.total", "--format=csv,noheader",
            env={**os.environ, "CARDWIRE_ALLOW": "1"},
        ),
        "cardwire": read_command("cardwire", "get"),
        "ollama": request_json(client, "/api/version")["version"],
        "models": [{"tag": model["name"], "digest": model["digest"],
                    "quantization": model["details"]["quantization_level"]} for model in models],
        "postgres": postgres_version(dsn) if dsn else None,
    }


def postgres_version(dsn):
    import psycopg
    with psycopg.connect(dsn) as connection:
        return connection.execute("SELECT version()").fetchone()[0]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:11435")
    parser.add_argument("--postgres", default=os.getenv("REVISION_PG_DSN"))
    args = parser.parse_args()
    print(json.dumps(snapshot(args.url, args.postgres), ensure_ascii=False, indent=2))
