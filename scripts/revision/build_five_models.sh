#!/usr/bin/env bash
set -euo pipefail

root="$(git rev-parse --show-toplevel)"
draft="$root/paper-cinco-modelos"
mkdir -p "$draft/output"
"$root/.venv/bin/python" "$root/scripts/revision/active_pilot.py" "$draft/generated"
"$root/.venv/bin/python" "$root/scripts/revision/campaign_report.py" "$draft/generated" \
    --report "$root/paper/RESPUESTA_REVISION_07.md"
cd "$draft"
work="$(mktemp -d output/latex.XXXXXXXX)"
trap 'rm -rf "$work"' EXIT
trap 'tail -n 40 "$work/compile.log" >&2' ERR
pdflatex -interaction=nonstopmode -halt-on-error -output-directory="$work" main.tex > "$work/compile.log"
bibtex "$work/main" >> "$work/compile.log"
pdflatex -interaction=nonstopmode -halt-on-error -output-directory="$work" main.tex >> "$work/compile.log"
pdflatex -interaction=nonstopmode -halt-on-error -output-directory="$work" main.tex >> "$work/compile.log"
if rg -n 'undefined references|Citation .* undefined|Reference .* undefined' "$work/main.log"; then
    exit 1
fi
mv "$work/main.pdf" output/articulo-ieee-cinco-modelos.pdf
"$root/.venv/bin/python" - "$work" "$root/paper/RESPUESTA_REVISION_07.md" <<'PY'
import os
import sys
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

work, report = map(Path, sys.argv[1:])
archive = work / "fuentes.zip"
with ZipFile(archive, "w", ZIP_DEFLATED) as bundle:
    for name in ("main.tex", "IEEEtran.cls", "IEEEtran.bst", "references.bib"):
        bundle.write(name)
    for folder, pattern in (("sections", "*.tex"), ("generated", "*"), ("figures", "*.pdf")):
        for path in sorted(Path(folder).glob(pattern)):
            bundle.write(path)
    bundle.write(report, report.name)
    bundle.write("output/articulo-ieee-cinco-modelos.pdf")
os.replace(archive, "output/fuentes-cinco-modelos.zip")
PY
