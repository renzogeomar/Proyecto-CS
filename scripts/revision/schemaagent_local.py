"""Adaptación local de la revisión fijada de SchemaAgent."""
import argparse
import asyncio
import hashlib
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit

UPSTREAM = "5eda099db3d9b768e5b532b5abc9f8fe117be85f"


def single_replace(text, old, new):
    if text.count(old) != 1:
        raise RuntimeError(f"Cambió el punto de adaptación de SchemaAgent: {old}")
    return text.replace(old, new)


def specifications(source, root):
    tracked = subprocess.check_output(
        ["git", "-C", source, "status", "--porcelain", "--untracked-files=no"], text=True,
    )
    commit = subprocess.check_output(["git", "-C", source, "rev-parse", "HEAD"], text=True).strip()
    if commit != UPSTREAM or tracked:
        raise ValueError("SchemaAgent debe estar en la revisión upstream fijada y sin cambios locales")

    for name in ("context.py", "user_prompt_english.py", "util.py", "agent_chat.py"):
        content = (source / "agent" / name).read_text()
        if name == "util.py":
            content = single_replace(
                content, 'extract_answer_from_text("../output/agent_txt/agent_chat_deepseek.txt" , \'../output/test.txt\')', "",
            )
        if name == "agent_chat.py":
            content = single_replace(content, "model = mapping[args.model_name],", "model = args.model_name,")
            content = single_replace(content, 'base_url="https://www.dmxapi.com/v1/",', "base_url=args.base_url,")
            content = single_replace(content, 'api_key=os.getenv("OPENAI_API_KEY"),',
                                     'api_key="ollama-local", temperature=args.temperature, seed=args.seed, '
                                     'max_tokens=args.max_tokens, reasoning_effort="none", timeout=args.timeout, max_retries=0,')
            content = single_replace(content, '            if data[\'id\'] not in retry_ids:\n                continue\n', "")
            content = single_replace(content, "                except Exception as e:\n"
                                     "                    logger.error(\"Conversion failed\")\n"
                                     "                    logger.error(e)\n"
                                     "                    continue\n", "                except Exception:\n"
                                     "                    logger.exception(\"SchemaAgent interrumpido\")\n"
                                     "                    raise\n")
            content = single_replace(content, "            if i == args.retry_times - 1:", "            if not data_list:")
        (root / name).write_text(content)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--base-url", default="http://127.0.0.1:11435/v1")
    parser.add_argument("--model", required=True)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--temperature", type=float, default=0)
    parser.add_argument("--max-tokens", type=int, default=1536)
    parser.add_argument("--timeout", type=int, default=300)
    args = parser.parse_args()
    url = urlsplit(args.base_url)
    if url.scheme != "http" or url.hostname not in ("127.0.0.1", "::1", "localhost"):
        raise ValueError("Esta adaptación ejecuta SchemaAgent en un servidor Ollama local")
    requirement = sys.stdin.read()
    if not requirement.strip():
        raise ValueError("Proporciona un requisito por stdin")
    args.output.mkdir(parents=True, exist_ok=False)
    case_id = hashlib.sha256(requirement.encode()).hexdigest()[:24]
    with tempfile.TemporaryDirectory(prefix="schemaagent-") as tmp:
        root = Path(tmp)
        specifications(args.source, root)
        sys.path.insert(0, str(root))
        from agent_chat import main as upstream_main

        cases = root / "case.jsonl"
        cases.write_text(json.dumps({"id": case_id, "question": requirement}, ensure_ascii=False) + "\n")
        output = str(args.output.resolve())
        inputs = SimpleNamespace(**vars(args), model_name=args.model, test_file_path=str(cases), save_file_dir=output,
                                 start_pos=0, end_pos=1, retry_times=1)
        started = time.monotonic()
        try:
            path = Path(asyncio.run(upstream_main(inputs))).with_suffix(".jsonl")
            rows = [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []
            result = {"status": "ok" if rows else "no_schema", "rows": rows}
        finally:
            sys.path.remove(str(root))
        result.update(seconds=time.monotonic() - started, source_commit=UPSTREAM, model=args.model,
                      seed=args.seed, temperature=args.temperature, max_tokens=args.max_tokens)
        (args.output / "resultado.json").write_text(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
