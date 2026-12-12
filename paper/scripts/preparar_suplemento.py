"""Empaqueta únicamente evidencias declaradas, sin logs ni configuración privada."""

import ast
import hashlib
import json
import shutil

from consolidar_resultados import PAPER, ROOT, read, read_csv


def main():
    manifest = read(PAPER / "evidencias/sha256_archivos.json")
    destination = PAPER / "supplementary/evidencias"
    for relative, expected in manifest.items():
        source = ROOT / relative
        if not source.exists():
            source = destination / relative
        assert hashlib.sha256(source.read_bytes()).hexdigest() == expected
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.resolve() != source.resolve():
            shutil.copy2(source, target)
    for relative in ("experiments/cases/reference.json", "src/modelador/core.py"):
        source = ROOT / relative
        target = destination / relative
        if source.exists() and source.resolve() != target.resolve():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
    (destination / "runs/benchmark-definitivo/protocolo.json").write_text(
        (PAPER / "data/protocolo_publico.json").read_text()
    )
    excluded_hashes = {}
    for entry in read_csv(PAPER / "evidencias/exclusiones.csv"):
        state = ROOT / entry["evidence"]
        for source in (state, state.parent / "evidencia/experiment.json"):
            if source.exists():
                relative = source.relative_to(ROOT)
                target = destination / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                if source.resolve() != target.resolve():
                    shutil.copy2(source, target)
                excluded_hashes[str(relative)] = hashlib.sha256(
                    source.read_bytes()
                ).hexdigest()
    if excluded_hashes:
        (PAPER / "evidencias/sha256_exclusiones.json").write_text(
            json.dumps(excluded_hashes, indent=2) + "\n"
        )
    files = []
    for pattern in (
        "src/modelador/**/*.py",
        "tests/**/*.py",
        "scripts/*.py",
        "docs/**/*.md",
    ):
        for p in sorted(ROOT.glob(pattern)):
            s = p.read_text()
            symbols = []
            if p.suffix == ".py":
                symbols = [
                    {"name": n.name, "line": n.lineno}
                    for n in ast.walk(ast.parse(s))
                    if isinstance(
                        n, (ast.FunctionDef, ast.ClassDef, ast.AsyncFunctionDef)
                    )
                ]
            files.append(
                {
                    "path": str(p.relative_to(ROOT)),
                    "sha256": hashlib.sha256(p.read_bytes()).hexdigest(),
                    "lines": len(s.splitlines()),
                    "symbols": symbols,
                }
            )
    if files:
        (PAPER / "evidencias/mapa_codigo.json").write_text(
            json.dumps(files, indent=2, ensure_ascii=False) + "\n"
        )
    print(f"{len(manifest)} evidencias copiadas y cotejadas")


if __name__ == "__main__":
    main()
