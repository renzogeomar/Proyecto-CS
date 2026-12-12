"""Empaqueta la entrega pública y las seis fichas privadas de fase 07 por separado."""

import argparse
import hashlib
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from pilot_ollama import ROOT, atomic_json

PUBLIC = [
    "docs/revision-articulo/INFORME_CIERRE_REFERENCIAS_FASE07_V2.md",
    "docs/revision-articulo/PROTOCOLO_EXPERIMENTAL_DEFINITIVO_V2.md",
    "docs/revision-articulo/GUIA_CONGELACION_REFERENCIAS_V2.md",
    "docs/revision-articulo/GUIA_EJECUCION_CAMPANA_V2.md",
    "docs/revision-articulo/PLAN_ANALISIS_ESTADISTICO_V2.md",
    "docs/revision-articulo/INFORME_PRUEBAS_FASE07_V2.md",
    "docs/revision-articulo/MATRIZ_OBSERVACIONES.md",
    "src/modelador/evaluation_v2.py",
    "tests/test_phase07_v2.py",
    "tests/test_phase061_v2.py",
    "runs/revision-v2/campana-calidad-candidata-fase07-v2.json",
] + [f"scripts/revision_v2/{name}.py" for name in (
    "prepare_references_phase07", "recalculate_reference_v2", "freeze_references_v2",
    "campaign_v2", "evaluate_external_v2", "blind_alignment_packet_v2",
    "export_campaign_v2", "package_phase07_v2")]

PRIVATE = ROOT / "runs/revision-v2/referencias-revisadas-fase07-v1"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def write(output):
    output = output.resolve()
    if output.exists() or not output.is_relative_to((ROOT / "runs/revision-v2").resolve()):
        raise ValueError("Destino nuevo bajo runs/revision-v2 obligatorio")
    if len(PUBLIC) != len(set(PUBLIC)) or any("referencias-revisadas" in name for name in PUBLIC):
        raise ValueError("Lista pública duplicada o contiene fichas privadas")
    public_files = {name: (ROOT / name).read_bytes() for name in PUBLIC}
    private_files = {path.name: path.read_bytes() for path in PRIVATE.iterdir() if path.is_file()}
    if (len([name for name in private_files if name.endswith(".json") and name not in
             ("manifest.json", "decisiones-investigador.json")]) != 6 or
            len([name for name in private_files if name.endswith(".md")]) != 6):
        raise ValueError("Paquete privado sin seis referencias JSON y fichas Markdown")
    if any(name.endswith("annotation.jsonl") or name.endswith("annotation_ddl.jsonl") for name in
           public_files | private_files):
        raise ValueError("Los datos RSchema originales no se redistribuyen")
    output.mkdir(parents=True)
    manifest = {}
    for label, files in (("fase07-reducido", public_files), ("fase07-privado", private_files)):
        zip_path = output / f"{label}.zip"
        with ZipFile(zip_path, "x", compression=ZIP_DEFLATED) as archive:
            for name, data in sorted(files.items()):
                archive.writestr(name, data)
        manifest[label] = {"zip_sha256": digest(zip_path.read_bytes()),
                           "files": {name: digest(data) for name, data in sorted(files.items())}}
        with ZipFile(zip_path) as archive:
            if set(archive.namelist()) != set(files) or any(
                    digest(archive.read(name)) != manifest[label]["files"][name] for name in files):
                raise ValueError(f"ZIP {label} no corresponde a los archivos de origen")
    atomic_json(output / "manifest-sha256.json", manifest)
    return {label: {"files": len(value["files"]), "sha256": value["zip_sha256"]}
            for label, value in manifest.items()}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(write(args.output)))
