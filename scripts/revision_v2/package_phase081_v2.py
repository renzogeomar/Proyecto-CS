"""Entrega pública reducida de diagnóstico 08.1, sin respuestas ni referencias privadas."""

import argparse
import hashlib
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from pilot_ollama import ROOT, atomic_json

PUBLIC = [
    "docs/revision-articulo/INFORME_DIAGNOSTICO_PRIMER_PUESTO_FASE081_V2.md",
    "docs/revision-articulo/PROTOCOLO_EXPERIMENTAL_DEFINITIVO_V2.md",
    "scripts/revision_v2/campaign_v2.py",
    "scripts/revision_v2/pilot_ollama.py",
    "scripts/revision_v2/complementary_pilot_v2.py",
    "scripts/revision_v2/package_phase081_v2.py",
    "tests/test_phase081_v2.py",
    "runs/revision-v2/campana-calidad-candidata-fase081-v1.json",
    "runs/revision-v2/diagnostico-fase081-v1/evidence-manifest.json",
]


def digest(data):
    return hashlib.sha256(data).hexdigest()


def write(output):
    output = output.resolve()
    if output.exists() or not output.is_relative_to((ROOT / "runs/revision-v2").resolve()):
        raise ValueError("Destino nuevo bajo runs/revision-v2 obligatorio")
    if len(PUBLIC) != len(set(PUBLIC)) or any(
            part in name for name in PUBLIC for part in
            ("referencias-congeladas", "autorizacion", "campana-externa-real-v1", "annotation.jsonl")):
        raise ValueError("La lista pública incluye datos privados o duplicados")
    files = {name: (ROOT / name).read_bytes() for name in PUBLIC}
    output.mkdir(parents=True)
    archive = output / "fase081-reducido.zip"
    with ZipFile(archive, "x", compression=ZIP_DEFLATED) as zip_file:
        for name, data in sorted(files.items()):
            zip_file.writestr(name, data)
    manifest = {"zip_sha256": digest(archive.read_bytes()),
                "files": {name: digest(data) for name, data in sorted(files.items())}}
    with ZipFile(archive) as zip_file:
        if set(zip_file.namelist()) != set(files) or any(
                digest(zip_file.read(name)) != manifest["files"][name] for name in files):
            raise ValueError("ZIP distinto de sus fuentes")
    atomic_json(output / "manifest-sha256.json", manifest)
    return {"zip": str(archive), "files": len(files), "sha256": manifest["zip_sha256"]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(write(args.output)))
