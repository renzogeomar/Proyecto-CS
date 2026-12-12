"""Empaqueta entrega reducida pública y fichas privadas por separado, con SHA-256."""

import argparse
import hashlib
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from pilot_ollama import ROOT, atomic_json

DOCS = [f"docs/revision-articulo/{name}.md" for name in (
    "INFORME_CIERRE_PILOTO_COMPLEMENTARIO_V2", "PROTOCOLO_REFERENCIAS_SIN_ESPECIALISTAS_V2",
    "GUIA_REVISION_SEIS_CASOS_V2", "GUIA_VALIDACION_SQL_COMPLEMENTARIA_V2", "MATRIZ_OBSERVACIONES")]
CODE = [f"scripts/revision_v2/{name}.py" for name in (
    "close_complementary_v2", "extract_complementary_ddl_v2", "draft_references_v2",
    "freeze_references_v2", "estimate_phase06_v2", "package_phase06_v2", "campaign_v2",
    "pilot_ollama", "pilot_scoring", "orchestrate")]
PUBLIC = DOCS + CODE + [
    "src/modelador/evaluation_v2.py", "tests/test_phase06_v2.py",
    "runs/revision-v2/piloto-complementario-analisis-v2/resumen.json",
    "runs/revision-v2/piloto-complementario-analisis-v2/registros.csv",
    "runs/revision-v2/piloto-complementario-analisis-v2/estimacion.json",
    "runs/revision-v2/estimacion-fase06-v1.json",
    "runs/revision-v2/piloto-complementario-ddl-v1/manifest.json",
    "runs/revision-v2/campana-calidad-candidata-fase06-v5.json",
]
PRIVATE = ROOT / "runs/revision-v2/referencias-candidatas-privadas-v1"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def package(output):
    output = output.resolve()
    if output.exists() or not output.is_relative_to((ROOT / "runs/revision-v2").resolve()):
        raise ValueError("Salida nueva bajo runs/revision-v2 obligatoria")
    if any("fichas_privadas" in name or "referencias-candidatas" in name for name in PUBLIC):
        raise ValueError("Datos privados no pueden entrar en ZIP público")
    output.mkdir(parents=True)
    public_files = {name: (ROOT / name).read_bytes() for name in PUBLIC}
    private_files = {f.name: f.read_bytes() for f in sorted(PRIVATE.iterdir()) if f.is_file()}
    if len([x for x in private_files if x.endswith(".json") and x != "manifest.json" and x != "decision-template.json"]) != 6:
        raise ValueError("Paquete privado no contiene exactamente seis referencias")
    result = {}
    for label, files in (("revision-fase06-reducido", public_files), ("revision-fase06-privado", private_files)):
        archive = output / f"{label}.zip"
        with ZipFile(archive, "x", compression=ZIP_DEFLATED) as zip_file:
            for name, content in sorted(files.items()):
                zip_file.writestr(name, content)
        result[label] = {"zip": archive.name, "zip_sha256": sha(archive.read_bytes()),
                         "files": {name: sha(content) for name, content in sorted(files.items())}}
    atomic_json(output / "manifest-sha256.json", result)
    return {key: {"zip": value["zip"], "sha256": value["zip_sha256"], "files": len(value["files"])}
            for key, value in result.items()}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(package(args.output)))
