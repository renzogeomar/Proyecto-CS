"""Identifica los insumos del benchmark aunque el árbol tenga cambios locales."""

import ast
import hashlib
import json
import subprocess
from pathlib import Path

from .adapters.ollama_structure import bounded_schema
from .agents import ANALYST_SCHEMA, SINGLE_SCHEMA, coder_schema, dictionary_schema
from .pipeline import COMPACT_JSON_RETRY, GROUNDED_ATTRIBUTES_RETRY

PACKAGE = Path(__file__).resolve().parent
PROMPT_FUNCTIONS = {"analyst", "dictionary_agent", "coder_agent", "single_agent"}


def _digest(value):
    return hashlib.sha256(value).hexdigest()


def benchmark_provenance(cases, *, cases_path=None):
    source_files = sorted([*PACKAGE.glob("*.py"), *(PACKAGE / "adapters").glob("*.py")])
    fingerprint = {path.relative_to(PACKAGE).as_posix(): _digest(path.read_bytes()) for path in source_files}
    agents = (PACKAGE / "agents.py").read_text(encoding="utf-8")
    prompts = [ast.get_source_segment(agents, node) for node in ast.parse(agents).body
               if isinstance(node, ast.FunctionDef) and node.name in PROMPT_FUNCTIONS]
    schema_sample = [ANALYST_SCHEMA, SINGLE_SCHEMA, dictionary_schema(["example_id"]), coder_schema(["example_id"])]
    prompt_inputs = json.dumps(
        [prompts, [COMPACT_JSON_RETRY, GROUNDED_ATTRIBUTES_RETRY], schema_sample, list(map(bounded_schema, schema_sample))],
        sort_keys=True, ensure_ascii=False,
    ).encode("utf-8")
    case_bytes = (Path(cases_path).read_bytes() if cases_path is not None else
                  json.dumps(cases, sort_keys=True, ensure_ascii=False).encode("utf-8"))
    try:
        commit = subprocess.run(
            ["git", "-C", str(PACKAGE), "rev-parse", "HEAD"], capture_output=True,
            text=True, check=True, timeout=2,
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        commit = None
    return {
        "git_commit": commit,
        "code_sha256": _digest(json.dumps(fingerprint, sort_keys=True).encode("utf-8")),
        "prompts_sha256": _digest(prompt_inputs),
        "cases_sha256": _digest(case_bytes),
    }
