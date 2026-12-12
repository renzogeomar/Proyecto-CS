"""ZIP por lista de carpetas públicas y extensiones. Excluye cachés y entornos."""

import hashlib
import zipfile

from consolidar_resultados import PAPER


def main():
    destination = PAPER / "output/articulo_ieee_fuentes.zip"
    allowed = {
        ".tex",
        ".bib",
        ".cls",
        ".bst",
        ".md",
        ".csv",
        ".json",
        ".py",
        ".sql",
        ".dot",
        ".pdf",
        ".svg",
        ".png",
        ".txt",
    }
    folders = {
        "sections",
        "figures",
        "tables",
        "data",
        "generated",
        "scripts",
        "evidencias",
        "supplementary",
    }
    selected = []
    for p in sorted(PAPER.rglob("*")):
        if not p.is_file():
            continue
        relative = p.relative_to(PAPER)
        if any(
            part in {".venv", "__pycache__", ".git", "ediciones"}
            for part in relative.parts
        ):
            continue
        top = relative.parts[0]
        if p.suffix not in allowed and p.name != "Makefile":
            continue
        if top not in folders and len(relative.parts) > 1:
            continue
        selected.append(p)
    selected.extend(
        [PAPER / "output/articulo_ieee.pdf", PAPER / "output/verificacion.json"]
    )
    with zipfile.ZipFile(destination, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in selected:
            archive.write(path, path.relative_to(PAPER).as_posix())
    sha = hashlib.sha256(destination.read_bytes()).hexdigest()
    (PAPER / "output/articulo_ieee_fuentes.sha256").write_text(
        sha + "  articulo_ieee_fuentes.zip\n"
    )
    print(
        f"{len(selected)} archivos, {destination.stat().st_size} bytes, SHA-256 {sha}"
    )


if __name__ == "__main__":
    main()
