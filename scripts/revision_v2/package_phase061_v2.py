"""Entrega V2.1: ZIP reducido y fichas RSchema privadas en ZIP independiente."""

import argparse
import hashlib
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from pilot_ollama import ROOT, atomic_json

PUBLIC = [
    "docs/revision-articulo/INFORME_CORRECCION_SEMANTICA_FASE061_V2.md",
    "docs/revision-articulo/GUIA_REVISION_SEMANTICA_SEIS_CASOS_V2.md",
    "docs/revision-articulo/MATRIZ_OBSERVACIONES.md",
    "src/modelador/evaluation_v2.py",
    "scripts/measure_ollama.py",
    "tests/test_phase061_v2.py",
    "runs/revision-v2/campana-calidad-candidata-fase061-v3.json",
    "runs/revision-v2/referencias-candidatas-semanticas-v4/manifest.json",
] + [f"scripts/revision_v2/{name}.py" for name in (
    "draft_references_semantic_v2", "recalculate_reference_v2", "evaluate_external_v2",
    "campaign_v2", "freeze_references_v2", "pilot_ollama", "pilot_scoring",
    "package_phase061_v2")]
PRIVATE = ROOT / "runs/revision-v2/referencias-candidatas-semanticas-v4"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def write(output):
    output = output.resolve()
    if output.exists() or not output.is_relative_to((ROOT / "runs/revision-v2").resolve()):
        raise ValueError("Destino nuevo bajo runs/revision-v2 obligatorio")
    if any("fichas_privadas" in name or name.endswith(".json") and
            "referencias-candidatas-semanticas-v4/" in name and not name.endswith("manifest.json")
           for name in PUBLIC):
        raise ValueError("Un dato privado entraría en el ZIP reducido")
    output.mkdir(parents=True)
    groups = {
        "fase061-reducido": {name: (ROOT / name).read_bytes() for name in PUBLIC},
        "fase061-privado": {path.name: path.read_bytes() for path in PRIVATE.iterdir() if path.is_file()},
    }
    if len([name for name in groups["fase061-privado"] if name.endswith(".json") and name not in
            ("manifest.json", "decision-template.json")]) != 6:
        raise ValueError("Paquete privado sin seis JSON candidatos")
    manifest = {}
    for label, files in groups.items():
        path = output / f"{label}.zip"
        with ZipFile(path, "x", compression=ZIP_DEFLATED) as archive:
            for name, data in sorted(files.items()):
                archive.writestr(name, data)
        manifest[label] = {"zip_sha256": sha(path.read_bytes()),
                           "files": {name: sha(data) for name, data in sorted(files.items())}}
    atomic_json(output / "manifest-sha256.json", manifest)
    return {label: {"files": len(item["files"]), "sha256": item["zip_sha256"]}
            for label, item in manifest.items()}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(write(args.output)))
